"""REST API routes for CASEWEAVE v2 Approach 3: Justification, Disambiguation, Feedback Gateway, Self-Correction & Learning."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from ..core.errors import NotFoundError, ValidationError
from ..database import get_db
from ..intelligence.approach3.common import ensure_baseline_policy, get_active_policy
from ..intelligence.approach3.disambiguation_engine import (
    clarify_or_confirm_context,
    serialize_context_session,
    serialize_feedback_entry,
    submit_feedback_with_disambiguation,
    switch_active_context_session,
)
from ..intelligence.approach3.justification_engine import evaluate_and_justify_selection, serialize_decision
from ..intelligence.approach3.learning_pipeline import (
    compare_policies_benchmark,
    promote_policy_version,
    review_feedback_entry,
    rollback_policy_version,
    serialize_benchmark_comparison,
    serialize_learning_record,
    serialize_policy_version,
    train_candidate_policy,
)
from ..intelligence.approach3.metrics_service import compute_learning_dashboard_metrics
from ..intelligence.approach3.self_correction_engine import (
    compute_complexity_budget,
    list_iterations_for_decision,
    run_self_correction_cycle,
)
from ..models import (
    Case,
    EvidenceSelectionDecision,
    FeedbackContextSession,
    FeedbackStatusEvent,
    InvestigatorFeedbackEntry,
    LearningPolicyVersion,
    PolicyBenchmarkComparison,
    ValidatedLearningRecord,
)
from ..schemas import (
    ContextSwitchRequest,
    EvidenceSelectionRequest,
    FeedbackClarifyRequest,
    FeedbackReviewRequest,
    FeedbackSubmitRequest,
    PolicyBenchmarkRequest,
    PolicyPromoteRequest,
    PolicyRollbackRequest,
    PolicyTrainRequest,
    SelfCorrectRequest,
)
from .routes import get_actor


router = APIRouter(prefix="/api", tags=["approach3-learning"])


# --- Module A & H: Evidence Justification & Confidence Calibration ---

@router.post("/cases/{case_id}/justification/select")
def select_and_justify_evidence(
    case_id: str,
    payload: EvidenceSelectionRequest,
    db: Session = Depends(get_db),
    actor: str = Depends(get_actor),
) -> dict[str, Any]:
    if not db.query(Case).filter(Case.case_id == case_id).first():
        raise NotFoundError(f"Case '{case_id}' not found.")

    out = evaluate_and_justify_selection(
        db,
        case_id,
        payload.query_or_task,
        task_type=payload.task_type,
        top_k=payload.top_k,
        actor=actor,
        persist=True,
    )
    budget = compute_complexity_budget(db, case_id)
    if payload.run_adaptive_correction:
        corr = run_self_correction_cycle(db, out["decision_id"], actor=actor)
        return {
            "decision": corr["decision"],
            "adaptive_budget": corr["adaptive_budget"],
            "iterations": corr["iterations"],
            "escalated_human_review": corr["escalated_human_review"],
            "stopped_reason": corr["stopped_reason"],
        }
    return {
        "decision": out,
        "adaptive_budget": budget,
        "iterations": list_iterations_for_decision(db, out["decision_id"], include_internal_signals=False),
        "escalated_human_review": False,
        "stopped_reason": "initial_pass",
    }


@router.get("/cases/{case_id}/justification/decisions")
def list_case_justification_decisions(
    case_id: str,
    limit: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
    _actor: str = Depends(get_actor),
) -> list[dict[str, Any]]:
    if not db.query(Case).filter(Case.case_id == case_id).first():
        raise NotFoundError(f"Case '{case_id}' not found.")
    rows = (
        db.query(EvidenceSelectionDecision)
        .filter(
            EvidenceSelectionDecision.case_id == case_id,
            EvidenceSelectionDecision.is_benchmark_run == False,  # noqa: E712
        )
        .order_by(EvidenceSelectionDecision.created_at.desc())
        .limit(limit)
        .all()
    )
    return [serialize_decision(r) for r in rows]


@router.get("/justification/decisions/{decision_id}")
def get_justification_decision(
    decision_id: str,
    include_internal: bool = Query(default=False),
    db: Session = Depends(get_db),
    _actor: str = Depends(get_actor),
) -> dict[str, Any]:
    dec = db.query(EvidenceSelectionDecision).filter(EvidenceSelectionDecision.decision_id == decision_id).first()
    if not dec:
        raise NotFoundError(f"Selection decision '{decision_id}' not found.")
    return {
        "decision": serialize_decision(dec),
        "iterations": list_iterations_for_decision(db, dec.decision_id, include_internal_signals=include_internal),
    }


# --- Modules B, C, D: Investigator Feedback, Validation Gateway & Progressive Case Disambiguation ---

@router.post("/learning/feedback")
def submit_feedback(
    payload: FeedbackSubmitRequest,
    db: Session = Depends(get_db),
    actor: str = Depends(get_actor),
) -> dict[str, Any]:
    return submit_feedback_with_disambiguation(
        db,
        feedback_text=payload.feedback_text,
        proposed_correction_text=payload.proposed_correction_text,
        feedback_category=payload.feedback_category,
        context_id=payload.context_id,
        decision_id=payload.decision_id,
        ui_case_id=payload.ui_case_id,
        explicit_case_id=payload.explicit_case_id,
        referenced_evidence=[r.model_dump() for r in payload.referenced_evidence],
        expected_selected_evidence_ids=payload.expected_selected_evidence_ids,
        start_new_context=payload.start_new_context,
        actor=actor,
    )


@router.post("/cases/{case_id}/feedback")
def submit_case_feedback(
    case_id: str,
    payload: FeedbackSubmitRequest,
    db: Session = Depends(get_db),
    actor: str = Depends(get_actor),
) -> dict[str, Any]:
    if not db.query(Case).filter(Case.case_id == case_id).first():
        raise NotFoundError(f"Case '{case_id}' not found.")
    if payload.explicit_case_id and payload.explicit_case_id.strip().upper() != case_id.upper():
        raise ValidationError(
            f"explicit_case_id '{payload.explicit_case_id}' does not match route case_id '{case_id}'. "
            "Use POST /api/learning/feedback for ambiguous or multi-case submissions."
        )
    if payload.ui_case_id and payload.ui_case_id.strip().upper() != case_id.upper():
        raise ValidationError(
            f"ui_case_id '{payload.ui_case_id}' does not match route case_id '{case_id}'. "
            "Use POST /api/learning/feedback for cross-case disambiguation."
        )
    if payload.decision_id:
        linked_dec = db.query(EvidenceSelectionDecision).filter(EvidenceSelectionDecision.decision_id == payload.decision_id).first()
        if not linked_dec or linked_dec.case_id.upper() != case_id.upper():
            raise NotFoundError(f"Selection decision '{payload.decision_id}' not found in case '{case_id}'.")
    return submit_feedback_with_disambiguation(
        db,
        feedback_text=payload.feedback_text,
        proposed_correction_text=payload.proposed_correction_text,
        feedback_category=payload.feedback_category,
        context_id=payload.context_id,
        decision_id=payload.decision_id,
        ui_case_id=case_id,
        explicit_case_id=case_id,
        referenced_evidence=[r.model_dump() for r in payload.referenced_evidence],
        expected_selected_evidence_ids=payload.expected_selected_evidence_ids,
        start_new_context=payload.start_new_context,
        actor=actor,
    )


@router.get("/learning/contexts")
def list_feedback_contexts(
    case_id: str | None = Query(default=None),
    include_deleted: bool = Query(default=False),
    limit: int = Query(default=25, ge=1, le=100),
    db: Session = Depends(get_db),
    _actor: str = Depends(get_actor),
) -> list[dict[str, Any]]:
    q = db.query(FeedbackContextSession).order_by(FeedbackContextSession.updated_at.desc())
    if not include_deleted:
        q = q.filter(FeedbackContextSession.case_deleted == False)  # noqa: E712
    if case_id:
        q = q.filter(
            (FeedbackContextSession.confirmed_case_id == case_id)
            | (FeedbackContextSession.ui_active_case_id == case_id)
        )
    rows = q.limit(limit).all()
    return [serialize_context_session(db, r) for r in rows]


@router.get("/learning/contexts/{context_id}")
def get_feedback_context(
    context_id: str,
    db: Session = Depends(get_db),
    _actor: str = Depends(get_actor),
) -> dict[str, Any]:
    sess = db.query(FeedbackContextSession).filter(FeedbackContextSession.context_id == context_id).first()
    if not sess:
        raise NotFoundError(f"Feedback context '{context_id}' not found.")
    return serialize_context_session(db, sess)


@router.post("/learning/contexts/switch")
def switch_feedback_context(
    payload: ContextSwitchRequest,
    db: Session = Depends(get_db),
    actor: str = Depends(get_actor),
) -> dict[str, Any]:
    return switch_active_context_session(
        db,
        new_case_id=payload.new_case_id,
        reason=payload.reason,
        actor=actor,
    )


@router.post("/learning/feedback/{feedback_id}/clarify")
def clarify_feedback_context(
    feedback_id: str,
    payload: FeedbackClarifyRequest,
    db: Session = Depends(get_db),
    actor: str = Depends(get_actor),
) -> dict[str, Any]:
    return clarify_or_confirm_context(
        db,
        feedback_id,
        action=payload.action,
        intended_case_id=payload.intended_case_id,
        multi_case_ids=payload.multi_case_ids,
        clarification_note=payload.clarification_note,
        actor=actor,
    )


@router.get("/learning/feedback")
def list_feedback_entries(
    case_id: str | None = Query(default=None),
    outcome: str | None = Query(default=None),
    status: str | None = Query(default=None),
    include_deleted: bool = Query(default=False),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
    _actor: str = Depends(get_actor),
) -> list[dict[str, Any]]:
    q = db.query(InvestigatorFeedbackEntry).order_by(InvestigatorFeedbackEntry.created_at.desc())
    if not include_deleted:
        q = q.filter(InvestigatorFeedbackEntry.case_deleted == False)  # noqa: E712
    if case_id:
        q = q.filter(
            (InvestigatorFeedbackEntry.associated_case_id == case_id)
            | (InvestigatorFeedbackEntry.ui_case_id == case_id)
        )
    if outcome:
        q = q.filter(InvestigatorFeedbackEntry.validation_outcome == outcome)
    if status:
        q = q.filter(InvestigatorFeedbackEntry.status == status)
    return [serialize_feedback_entry(r) for r in q.limit(limit).all()]


@router.post("/learning/feedback/{feedback_id}/review")
def review_feedback(
    feedback_id: str,
    payload: FeedbackReviewRequest,
    db: Session = Depends(get_db),
    actor: str = Depends(get_actor),
) -> dict[str, Any]:
    return review_feedback_entry(
        db,
        feedback_id,
        decision=payload.decision,
        notes=payload.notes,
        override_reason=payload.override_reason,
        associated_case_id=payload.associated_case_id,
        actor=actor,
    )


@router.get("/learning/feedback/{feedback_id}/history")
def get_feedback_lifecycle_history(
    feedback_id: str,
    db: Session = Depends(get_db),
    _actor: str = Depends(get_actor),
) -> list[dict[str, Any]]:
    import json as _json

    if not db.query(InvestigatorFeedbackEntry).filter(InvestigatorFeedbackEntry.feedback_id == feedback_id).first():
        raise NotFoundError(f"Feedback entry '{feedback_id}' not found.")
    rows = (
        db.query(FeedbackStatusEvent)
        .filter(FeedbackStatusEvent.feedback_id == feedback_id)
        .order_by(FeedbackStatusEvent.created_at.asc(), FeedbackStatusEvent.event_id.asc())
        .all()
    )
    return [
        {
            "event_id": r.event_id,
            "feedback_id": r.feedback_id,
            "from_status": r.from_status,
            "to_status": r.to_status,
            "validation_outcome": r.validation_outcome,
            "actor": r.actor,
            "reason": r.reason,
            "details": _json.loads(r.details_json or "{}"),
            "created_at": r.created_at.isoformat() if r.created_at else None,
        }
        for r in rows
    ]


# --- Modules E & F: Iterative Self-Correction ---

@router.post("/justification/decisions/{decision_id}/self-correct")
def execute_self_correction(
    decision_id: str,
    payload: SelfCorrectRequest,
    db: Session = Depends(get_db),
    actor: str = Depends(get_actor),
) -> dict[str, Any]:
    return run_self_correction_cycle(
        db,
        decision_id,
        feedback_id=payload.feedback_id,
        force_max_loops=payload.force_max_loops,
        actor=actor,
    )


@router.get("/justification/decisions/{decision_id}/iterations")
def get_correction_iterations(
    decision_id: str,
    include_internal: bool = Query(default=False),
    db: Session = Depends(get_db),
    _actor: str = Depends(get_actor),
) -> list[dict[str, Any]]:
    dec = db.query(EvidenceSelectionDecision).filter(EvidenceSelectionDecision.decision_id == decision_id).first()
    if not dec:
        raise NotFoundError(f"Selection decision '{decision_id}' not found.")
    return list_iterations_for_decision(db, decision_id, include_internal_signals=include_internal)


# --- Modules G, I, J, K: Learning Metrics, Memory, RL Policy Training, Benchmarking & Rollback ---

@router.get("/learning/metrics")
def get_learning_metrics(
    case_id: str | None = Query(default=None),
    db: Session = Depends(get_db),
    _actor: str = Depends(get_actor),
) -> dict[str, Any]:
    return compute_learning_dashboard_metrics(db, case_id=case_id)


@router.get("/learning/memory")
def list_learning_memory(
    case_id: str | None = Query(default=None),
    split: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=300),
    db: Session = Depends(get_db),
    _actor: str = Depends(get_actor),
) -> list[dict[str, Any]]:
    q = db.query(ValidatedLearningRecord).order_by(ValidatedLearningRecord.created_at.desc())
    if case_id:
        q = q.filter(ValidatedLearningRecord.source_case_id == case_id)
    if split:
        q = q.filter(ValidatedLearningRecord.dataset_split == split)
    return [serialize_learning_record(r) for r in q.limit(limit).all()]


@router.get("/learning/policies")
def list_learning_policies(
    db: Session = Depends(get_db),
    _actor: str = Depends(get_actor),
) -> dict[str, Any]:
    ensure_baseline_policy(db)
    active, _ = get_active_policy(db)
    policies = (
        db.query(LearningPolicyVersion)
        .order_by(LearningPolicyVersion.created_at.desc())
        .all()
    )
    comparisons = (
        db.query(PolicyBenchmarkComparison)
        .order_by(PolicyBenchmarkComparison.created_at.desc())
        .limit(20)
        .all()
    )
    return {
        "active_policy_version": active.policy_version,
        "policies": [serialize_policy_version(p) for p in policies],
        "comparisons": [serialize_benchmark_comparison(c) for c in comparisons],
    }


@router.post("/learning/policies/train")
def train_learning_policy(
    payload: PolicyTrainRequest,
    db: Session = Depends(get_db),
    actor: str = Depends(get_actor),
) -> dict[str, Any]:
    return train_candidate_policy(
        db,
        auto_promote_if_better=payload.auto_promote_if_better,
        notes=payload.notes,
        actor=actor,
    )


@router.post("/learning/policies/benchmark")
def benchmark_learning_policy(
    payload: PolicyBenchmarkRequest,
    db: Session = Depends(get_db),
    actor: str = Depends(get_actor),
) -> dict[str, Any]:
    return compare_policies_benchmark(
        db,
        baseline_policy_version=payload.baseline_policy_version,
        candidate_policy_version=payload.candidate_policy_version,
        heldout_case_ids=payload.heldout_case_ids or None,
        auto_promote_if_better=False,
        actor=actor,
    )


@router.post("/learning/policies/promote")
def promote_learning_policy(
    payload: PolicyPromoteRequest,
    db: Session = Depends(get_db),
    actor: str = Depends(get_actor),
) -> dict[str, Any]:
    return promote_policy_version(
        db,
        candidate_policy_version=payload.candidate_policy_version,
        reason=payload.reason,
        actor=actor,
    )


@router.post("/learning/policies/rollback")
def rollback_learning_policy(
    payload: PolicyRollbackRequest,
    db: Session = Depends(get_db),
    actor: str = Depends(get_actor),
) -> dict[str, Any]:
    return rollback_policy_version(
        db,
        target_policy_version=payload.target_policy_version,
        reason=payload.reason,
        actor=actor,
    )
