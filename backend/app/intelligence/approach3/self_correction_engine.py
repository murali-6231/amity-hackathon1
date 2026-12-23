"""Modules E (Internal Reward & Self-Correction Signals) & F (Iterative Self-Correction & Adaptive Reasoning)."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from ...config import load_settings
from ...core.audit import record_audit
from ...core.errors import NotFoundError, ValidationError
from ...models import (
    AnomalyFinding,
    Case,
    ContradictionRecord,
    Entity,
    EvidenceFile,
    EvidenceGap,
    EvidenceSelectionDecision,
    FeedbackContextSession,
    InvestigationEvent,
    InvestigatorFeedbackEntry,
    ReasoningCorrectionIteration,
)
from .common import append_feedback_status_event, extract_structured_signals, get_active_policy, loads_json
from .justification_engine import calibrate_evidence_confidence, evaluate_and_justify_selection, serialize_decision


def compute_complexity_budget(db: Session, case_id: str) -> dict[str, Any]:
    """Module F Adaptive Reasoning: calibrate examination depth & loop limit to case complexity."""
    files = db.query(EvidenceFile).filter(EvidenceFile.case_id == case_id).all()
    contradictions = (
        db.query(ContradictionRecord)
        .filter(ContradictionRecord.case_id == case_id, ContradictionRecord.is_formatting_or_tz_only == False)  # noqa: E712
        .all()
    )
    gaps = db.query(EvidenceGap).filter(EvidenceGap.case_id == case_id, EvidenceGap.status == "open").all()
    events = db.query(InvestigationEvent).filter(InvestigationEvent.case_id == case_id).all()
    formats = {ef.detected_format for ef in files}
    unknown_tz = sum(1 for ev in events if ev.timezone_info == "UNKNOWN")

    reasons: list[str] = []
    depth = "standard"
    max_loops = 1
    if len(contradictions) >= 1:
        max_loops += 1
        reasons.append(f"{len(contradictions)} substantive contradiction(s) require deeper verification")
    if len(formats) >= 3 or len(files) >= 5:
        max_loops += 1
        reasons.append(f"multi-device / multi-format corpus ({len(files)} files across {len(formats)} formats)")
    if len([g for g in gaps if g.impact_level == "high"]) >= 1 or unknown_tz > 3:
        max_loops = min(4, max_loops + 1)
        reasons.append("open high-impact gaps or timezone ambiguity present")

    if max_loops >= 3:
        depth = "deep_multi_factor"
    elif max_loops == 2:
        depth = "corroboration_checked"

    return {
        "depth_profile": depth,
        "max_correction_loops": min(4, max_loops),
        "complexity_reasons": reasons or ["Straightforward corpus; minimal correction iterations expected"],
    }


def evaluate_selection_independently(
    db: Session,
    *,
    case_id: str,
    query_or_task: str,
    selected_cards: list[dict[str, Any]],
    rejected_cards: list[dict[str, Any]],
    confidence_assessment: dict[str, Any],
    feedback_entry: InvestigatorFeedbackEntry | None = None,
) -> dict[str, Any]:
    """
    Module E Independent Evaluator: uses deterministic DB evidence checks rather than the
    generating LLM to produce internal-only reward & correction signals.
    """
    files = db.query(EvidenceFile).filter(EvidenceFile.case_id == case_id).all()
    valid_evd_ids = {ef.evidence_id for ef in files}
    findings = db.query(AnomalyFinding).filter(AnomalyFinding.case_id == case_id).all()
    contradictions = (
        db.query(ContradictionRecord)
        .filter(ContradictionRecord.case_id == case_id, ContradictionRecord.is_formatting_or_tz_only == False)  # noqa: E712
        .all()
    )
    gaps = db.query(EvidenceGap).filter(EvidenceGap.case_id == case_id, EvidenceGap.status == "open").all()

    selected_ids = [c["evidence_id"] for c in selected_cards]
    selected_set = set(selected_ids)
    tokens = set()
    sig = extract_structured_signals(query_or_task)
    tokens.update(sig["tokens"])

    positive_signals: list[str] = []
    correction_signals: list[dict[str, str]] = []
    reward = 0.0

    # 1. Valid citations & existing evidence
    invalid_cited = [eid for eid in selected_ids if eid not in valid_evd_ids]
    if invalid_cited:
        correction_signals.append({"code": "invalid_source_citation", "detail": f"Invalid evidence ID(s): {', '.join(invalid_cited)}"})
        reward -= 0.45
    elif selected_ids:
        positive_signals.append("valid_evidence_citation")
        reward += 0.25

    # 2. Appropriate abstention vs unsupported guess
    abstained = bool(confidence_assessment.get("abstained"))
    if not files:
        if abstained:
            positive_signals.append("appropriate_abstention")
            reward += 0.5
        else:
            correction_signals.append({"code": "conclusion_exceeded_evidence", "detail": "Claimed support despite zero files in case."})
            reward -= 0.5
    elif abstained and any(r.get("relevance_score", 0.0) >= 0.45 for r in rejected_cards):
        correction_signals.append({"code": "relevant_evidence_overlooked", "detail": "Abstained despite high-relevance evidence candidates in case."})
        reward -= 0.35

    # 3. Check for overlooked high-relevance or conflict-linked evidence
    overlooked_ids: list[str] = []
    for rc in rejected_cards:
        eid = rc["evidence_id"]
        if rc.get("rejection_category") == "duplicated":
            continue
        fv = rc.get("feature_vector", {})
        rel = float(fv.get("tfidf_relevance", 0.0))
        ent_ov = float(fv.get("entity_overlap", 0.0))
        has_conflict = bool(rc.get("conflicts_with_other_sources"))
        # Relevant candidate omitted despite clear query match or active conflict tie-in
        if (rel >= 0.40 or (ent_ov >= 0.35 and rel >= 0.20) or (has_conflict and "conflict" in query_or_task.lower())) and rc.get("evidence_status") in {"Successfully analysed", "Partially analysed"}:
            overlooked_ids.append(eid)

    if overlooked_ids:
        correction_signals.append({
            "code": "relevant_evidence_overlooked",
            "detail": f"Candidate evidence item(s) {', '.join(overlooked_ids[:4])} show strong query/conflict relevance but were excluded.",
        })
        reward -= min(0.4, 0.15 * len(overlooked_ids))
    elif selected_ids:
        positive_signals.append("valid_evidence_selection")
        reward += 0.30

    # 4. Contradiction acknowledgement
    sel_conflict_refs: set[str] = set()
    for c in contradictions:
        a_refs = {str(r.get("evidence_id") or "") for r in loads_json(c.side_a_references_json, [])}
        b_refs = {str(r.get("evidence_id") or "") for r in loads_json(c.side_b_references_json, [])}
        if a_refs & selected_set:
            missing_side_b = [eid for eid in b_refs if eid in valid_evd_ids and eid not in selected_set]
            sel_conflict_refs.update(missing_side_b)
        if b_refs & selected_set:
            missing_side_a = [eid for eid in a_refs if eid in valid_evd_ids and eid not in selected_set]
            sel_conflict_refs.update(missing_side_a)
    if sel_conflict_refs:
        correction_signals.append({
            "code": "contradiction_ignored",
            "detail": f"Selected evidence conflicts with omitted record(s) {', '.join(sorted(sel_conflict_refs))}; both sides should be inspected.",
        })
        reward -= 0.25
    elif contradictions and selected_ids:
        positive_signals.append("contradiction_detection_acknowledged")
        reward += 0.15

    # 5. Feedback alignment & anti-sycophancy validation
    suggested_additions: list[str] = []
    if feedback_entry is not None:
        if feedback_entry.validation_outcome != "ACCEPTED":
            correction_signals.append({
                "code": "unvalidated_feedback_blocked",
                "detail": f"Feedback {feedback_entry.feedback_id} has validation outcome '{feedback_entry.validation_outcome}'; refusing unverified change.",
            })
        else:
            exp_ids = [eid for eid in loads_json(feedback_entry.expected_selected_evidence_ids_json, []) if eid in valid_evd_ids]
            ref_ids = [str(r.get("evidence_id") or "").upper() for r in loads_json(feedback_entry.referenced_evidence_json, []) if str(r.get("evidence_id") or "").upper() in valid_evd_ids]
            txt_ids = [eid for eid in extract_structured_signals(feedback_entry.feedback_text)["evidence_ids"] if eid in valid_evd_ids]
            fb_candidates = list(dict.fromkeys(exp_ids + ref_ids + txt_ids))
            missing_from_sel = [eid for eid in fb_candidates if eid not in selected_set]
            if missing_from_sel and feedback_entry.feedback_category in {"missed_evidence", "overlooked_proof", "selection_error", "reasoning_error", "report_correction"}:
                suggested_additions.extend(missing_from_sel)
                correction_signals.append({
                    "code": "validated_feedback_missed_evidence",
                    "detail": f"Validated feedback {feedback_entry.feedback_id} identified overlooked evidence: {', '.join(missing_from_sel)}.",
                })
                reward -= 0.20
            elif fb_candidates:
                positive_signals.append("validated_feedback_incorporated")
                reward += 0.25

    # 6. Gap & weakness awareness
    if gaps and confidence_assessment.get("stance") in {"partial_support", "conflicting_evidence", "further_investigation_required", "insufficient_evidence"}:
        positive_signals.append("evidence_gap_identified")
        reward += 0.15

    # 7. Irrelevant duplicate check
    irrel_selected = [
        c["evidence_id"] for c in selected_cards
        if float(c.get("feature_vector", {}).get("tfidf_relevance", 0.0)) < 0.05
        and float(c.get("feature_vector", {}).get("entity_overlap", 0.0)) < 0.12
        and not c.get("supporting_findings")
        and len(selected_cards) > 1
    ]
    if irrel_selected and suggested_additions:
        correction_signals.append({
            "code": "irrelevant_evidence_selected",
            "detail": f"Selected item(s) {', '.join(irrel_selected)} have minimal support relative to newly surfaced evidence.",
        })
        reward -= 0.10

    reconsider_candidates = list(dict.fromkeys(suggested_additions + overlooked_ids + sorted(sel_conflict_refs)))
    return {
        "passed": len(correction_signals) == 0,
        "internal_reward_signal": round(max(-1.0, min(1.0, reward)), 4),
        "positive_signals": list(dict.fromkeys(positive_signals)),
        "correction_signals": correction_signals,
        "reconsider_evidence_ids": reconsider_candidates,
        "drop_weak_ids": irrel_selected if suggested_additions else [],
        "open_findings_count": len(findings),
    }


def run_self_correction_cycle(
    db: Session,
    decision_id: str,
    *,
    feedback_id: str | None = None,
    force_max_loops: int | None = None,
    actor: str = "Lead Investigator (Local)",
) -> dict[str, Any]:
    """
    Execute genuine iterative self-correction for an EvidenceSelectionDecision.
    Tracks only real diagnostic correction iterations, prevents no-op loops,
    escalates cleanly if unresolved, and updates Module G learning memory only on validated results.
    """
    dec = db.query(EvidenceSelectionDecision).filter(EvidenceSelectionDecision.decision_id == decision_id).first()
    if not dec:
        raise NotFoundError(f"Selection decision '{decision_id}' not found.")

    fb_entry: InvestigatorFeedbackEntry | None = None
    ctx_session: FeedbackContextSession | None = None
    if feedback_id:
        fb_entry = db.query(InvestigatorFeedbackEntry).filter(InvestigatorFeedbackEntry.feedback_id == feedback_id).first()
        if not fb_entry:
            raise NotFoundError(f"Feedback entry '{feedback_id}' not found.")
        ctx_session = db.query(FeedbackContextSession).filter(FeedbackContextSession.context_id == fb_entry.context_id).first()
        if fb_entry.case_deleted or (ctx_session and ctx_session.case_deleted):
            raise ValidationError(
                f"Cannot apply self-correction from tombstoned feedback {feedback_id}: its source case was deleted."
            )
        # Safety gate: never run case-learning correction on unvalidated or unresolved cross-case feedback!
        allowed_ctx = {"CONFIRMED", "MULTI_CASE"}
        if fb_entry.validation_outcome != "ACCEPTED" or (ctx_session and ctx_session.context_state not in allowed_ctx):
            raise ValidationError(
                f"Cannot apply self-correction from feedback {feedback_id}: outcome={fb_entry.validation_outcome}, "
                f"context_state={ctx_session.context_state if ctx_session else 'unknown'}. Resolve clarification/validation first."
            )
        allowed_multi = set(loads_json(fb_entry.multi_case_ids_json, []))
        if ctx_session:
            allowed_multi.update(loads_json(ctx_session.explicit_multi_case_ids_json, []))
        if fb_entry.associated_case_id and fb_entry.associated_case_id != dec.case_id and dec.case_id not in allowed_multi:
            raise ValidationError(
                f"Cross-case guard blocked correction: feedback belongs to {fb_entry.associated_case_id}, not {dec.case_id}."
            )
        if not fb_entry.associated_case_id and allowed_multi and dec.case_id not in allowed_multi:
            raise ValidationError(
                f"Cross-case guard blocked correction: multi-case feedback excludes {dec.case_id}."
            )

    budget = compute_complexity_budget(db, dec.case_id)
    max_loops = force_max_loops or int(budget["max_correction_loops"])
    settings = load_settings()

    details = loads_json(dec.decision_details_json, {})
    confidence = loads_json(dec.confidence_assessment_json, {})
    orig_selected_ids = loads_json(dec.selected_evidence_ids_json, [])

    # Preserve initial pre-revision conclusion snapshot immutably (never overwrite once saved).
    if not loads_json(dec.initial_snapshot_json, {}):
        dec.initial_snapshot_json = json.dumps({
            "decision_id": dec.decision_id,
            "case_id": dec.case_id,
            "policy_version": dec.policy_version,
            "selected_evidence_ids": list(orig_selected_ids),
            "rejected_evidence_ids": loads_json(dec.rejected_evidence_ids_json, []),
            "total_rejected_count": int(details.get("total_rejected_count", len(details.get("rejected", [])))),
            "summary_explanation": details.get("summary_explanation", ""),
            "confidence_assessment": confidence,
            "captured_at": (dec.created_at.isoformat() if dec.created_at else datetime.now(timezone.utc).isoformat()),
        })

    executed_loops: list[dict[str, Any]] = []
    escalated = False
    stopped_reason = "validation_satisfied"

    current_selected_cards = details.get("selected", [])
    current_rejected_cards = details.get("rejected", [])
    current_conf = confidence
    current_summary = details.get("summary_explanation", "")
    current_selected_ids = list(orig_selected_ids)

    while True:
        ev_check = evaluate_selection_independently(
            db,
            case_id=dec.case_id,
            query_or_task=dec.query_or_task,
            selected_cards=current_selected_cards,
            rejected_cards=current_rejected_cards,
            confidence_assessment=current_conf,
            feedback_entry=fb_entry,
        )

        if ev_check["passed"]:
            stopped_reason = "validation_satisfied"
            break

        if dec.reasoning_loops >= max_loops:
            escalated = True
            stopped_reason = "max_loops_human_review_escalation"
            rec_esc = ReasoningCorrectionIteration(
                iteration_id=f"RITER-{uuid.uuid4().hex[:10].upper()}",
                decision_id=dec.decision_id,
                case_id=dec.case_id,
                task_type=dec.task_type,
                feedback_id=feedback_id,
                iteration_number=dec.iteration_count,
                workflow_stage="independently_validate",
                is_initial_pass=False,
                counts_as_correction_loop=False,
                trigger_reason="Reached maximum adaptive iteration limit with unresolved issues",
                identified_gap="; ".join(s["detail"] for s in ev_check["correction_signals"]),
                reconsidered_evidence_json=json.dumps(ev_check["reconsider_evidence_ids"]),
                what_changed="No automatic rewrite applied; escalated to investigator review",
                why_better_supported="Preserved epistemic integrity instead of forcing unsupported certainty.",
                selected_evidence_after_json=json.dumps(current_selected_ids),
                previous_conclusion_json=json.dumps({"selected_evidence_ids": current_selected_ids, "summary_explanation": current_summary, "confidence_assessment": current_conf}),
                revised_conclusion_json=json.dumps({"selected_evidence_ids": current_selected_ids, "summary_explanation": current_summary, "confidence_assessment": current_conf}),
                validation_passed=False,
                validation_checks_json=json.dumps({"signals": ev_check["correction_signals"]}),
                internal_reward_signal=ev_check["internal_reward_signal"],
                reward_breakdown_json=json.dumps(ev_check),
                escalated_human_review=True,
                stopped_reason="max_loops_human_review_escalation",
            )
            db.add(rec_esc)
            dec.completion_status = "escalated_human_review"
            break

        reconsider = ev_check["reconsider_evidence_ids"]
        drops = set(ev_check["drop_weak_ids"])
        proposed_ids = list(dict.fromkeys([eid for eid in current_selected_ids if eid not in drops] + reconsider))[:8]

        # Repetitive / No-Op Loop Prevention Rule (Module F + J)
        if set(proposed_ids) == set(current_selected_ids) and not ev_check["drop_weak_ids"]:
            escalated = True
            stopped_reason = "no_op_loop_prevented"
            noop_iter = ReasoningCorrectionIteration(
                iteration_id=f"RITER-{uuid.uuid4().hex[:10].upper()}",
                decision_id=dec.decision_id,
                case_id=dec.case_id,
                task_type=dec.task_type,
                feedback_id=feedback_id,
                iteration_number=dec.iteration_count,
                workflow_stage="re_examine",
                is_initial_pass=False,
                counts_as_correction_loop=False,
                trigger_reason="Repetitive re-examination prevented (no substantive evidence delta available)",
                identified_gap="; ".join(s["detail"] for s in ev_check["correction_signals"]),
                reconsidered_evidence_json=json.dumps(reconsider),
                what_changed="Detected identical candidate set; stopped without inflating correction count.",
                why_better_supported="Escalated unresolved conflict/gap to human review.",
                selected_evidence_after_json=json.dumps(current_selected_ids),
                previous_conclusion_json=json.dumps({"selected_evidence_ids": current_selected_ids, "summary_explanation": current_summary, "confidence_assessment": current_conf}),
                revised_conclusion_json=json.dumps({"selected_evidence_ids": current_selected_ids, "summary_explanation": current_summary, "confidence_assessment": current_conf}),
                validation_passed=False,
                validation_checks_json=json.dumps({"signals": ev_check["correction_signals"]}),
                internal_reward_signal=ev_check["internal_reward_signal"],
                reward_breakdown_json=json.dumps(ev_check),
                escalated_human_review=True,
                stopped_reason="no_op_loop_prevented",
            )
            db.add(noop_iter)
            dec.completion_status = "escalated_human_review"
            break

        # Perform genuine re-examination and re-scoring cleanly without persisting a duplicate Decision row
        re_exam = evaluate_and_justify_selection(
            db,
            dec.case_id,
            dec.query_or_task,
            task_type=dec.task_type,
            actor=actor,
            settings=settings,
            override_selected_ids=proposed_ids,
            persist=False,
        )
        new_selected_cards = re_exam["selected_evidence"]
        new_rejected_cards = re_exam["rejected_alternatives"]
        new_conf = re_exam["confidence_assessment"]

        post_check = evaluate_selection_independently(
            db,
            case_id=dec.case_id,
            query_or_task=dec.query_or_task,
            selected_cards=new_selected_cards,
            rejected_cards=new_rejected_cards,
            confidence_assessment=new_conf,
            feedback_entry=fb_entry,
        )

        added = [eid for eid in proposed_ids if eid not in current_selected_ids]
        removed = [eid for eid in current_selected_ids if eid not in proposed_ids]
        gap_txt = "; ".join(s["detail"] for s in ev_check["correction_signals"])
        what_changed = (
            f"Added {', '.join(added) if added else 'none'}; removed {', '.join(removed) if removed else 'none'}; "
            f"updated confidence stance to '{new_conf['stance']}' ({new_conf['confidence_score']:.0%})."
        )
        why_better = (
            f"Re-examined {', '.join(reconsider) or 'case evidence'} against validation checks; "
            + ("all independent checks satisfied." if post_check["passed"] else "remaining edge signal still monitored.")
        )

        prev_conclusion_snap = {
            "selected_evidence_ids": list(current_selected_ids),
            "summary_explanation": current_summary,
            "confidence_assessment": current_conf,
        }
        revised_conclusion_snap = {
            "selected_evidence_ids": list(proposed_ids),
            "summary_explanation": re_exam["summary_explanation"],
            "confidence_assessment": new_conf,
        }

        dec.reasoning_loops += 1
        dec.iteration_count += 1
        iter_rec = ReasoningCorrectionIteration(
            iteration_id=f"RITER-{uuid.uuid4().hex[:10].upper()}",
            decision_id=dec.decision_id,
            case_id=dec.case_id,
            task_type=dec.task_type,
            feedback_id=feedback_id,
            iteration_number=dec.iteration_count - 1,
            workflow_stage="revise" if not post_check["passed"] else "independently_validate",
            is_initial_pass=False,
            counts_as_correction_loop=True,
            trigger_reason=(f"Validated feedback {feedback_id}" if feedback_id else "Independent validator flagged reasoning gap"),
            identified_gap=gap_txt,
            reconsidered_evidence_json=json.dumps(reconsider),
            what_changed=what_changed,
            why_better_supported=why_better,
            selected_evidence_after_json=json.dumps(proposed_ids),
            previous_conclusion_json=json.dumps(prev_conclusion_snap),
            revised_conclusion_json=json.dumps(revised_conclusion_snap),
            validation_passed=post_check["passed"],
            validation_checks_json=json.dumps({"before_signals": ev_check["correction_signals"], "after_signals": post_check["correction_signals"]}),
            internal_reward_signal=post_check["internal_reward_signal"],
            reward_breakdown_json=json.dumps(post_check),
            escalated_human_review=False,
            stopped_reason="correction_applied" if not post_check["passed"] else "validation_satisfied",
        )
        db.add(iter_rec)
        executed_loops.append(serialize_iteration(iter_rec, include_internal_signals=True))

        current_selected_cards = new_selected_cards
        current_rejected_cards = new_rejected_cards
        current_conf = new_conf
        current_summary = re_exam["summary_explanation"]
        current_selected_ids = proposed_ids

        # Persist updated decision details while preserving initial_snapshot_json untouched
        dec.selected_evidence_ids_json = json.dumps(current_selected_ids)
        dec.rejected_evidence_ids_json = json.dumps([r["evidence_id"] for r in current_rejected_cards])
        dec.decision_details_json = json.dumps({
            "selected": current_selected_cards,
            "rejected": current_rejected_cards,
            "total_rejected_count": int(re_exam.get("total_rejected_count", len(current_rejected_cards))),
            "rejected_truncated": bool(re_exam.get("rejected_truncated", False)),
            "ai_citation_validation": re_exam.get("ai_citation_validation", {"cited_ids_valid": True, "rejected_references": [], "sanitized": False}),
            "epistemic_separation": re_exam["epistemic_separation"],
            "summary_explanation": re_exam["summary_explanation"],
        })
        dec.confidence_assessment_json = json.dumps(current_conf)
        dec.completion_status = "abstained" if current_conf["abstained"] else "completed"

        if post_check["passed"]:
            stopped_reason = "validation_satisfied"
            break

    # If feedback triggered genuine validated correction, record Module G Validated Learning Memory!
    learning_record_id = None
    if fb_entry is not None and fb_entry.validation_outcome == "ACCEPTED":
        from .learning_pipeline import ingest_validated_feedback_to_memory

        lrn = ingest_validated_feedback_to_memory(
            db,
            feedback_entry=fb_entry,
            decision=dec,
            original_selected_ids=orig_selected_ids,
            corrected_selected_ids=current_selected_ids,
        )
        if lrn:
            learning_record_id = lrn.learning_id
            old_fb_status = fb_entry.status
            fb_entry.status = "incorporated"
            fb_entry.decision_id = dec.decision_id
            if old_fb_status != "incorporated":
                append_feedback_status_event(
                    db,
                    feedback_id=fb_entry.feedback_id,
                    from_status=old_fb_status,
                    to_status="incorporated",
                    validation_outcome=fb_entry.validation_outcome,
                    actor=actor,
                    reason=f"Incorporated via self-correction on {dec.decision_id} into {lrn.learning_id}.",
                    details={"decision_id": dec.decision_id, "learning_record_id": lrn.learning_id},
                )

    record_audit(
        db,
        actor=actor,
        action="SELF_CORRECTION_EXECUTED",
        case_id=dec.case_id,
        details={
            "decision_id": dec.decision_id,
            "feedback_id": feedback_id,
            "correction_loops": dec.reasoning_loops,
            "escalated": escalated,
            "stopped_reason": stopped_reason,
            "learning_record_id": learning_record_id,
        },
    )
    db.commit()
    db.refresh(dec)
    return {
        "decision": serialize_decision(dec),
        "adaptive_budget": budget,
        "correction_loops_executed_now": len(executed_loops),
        "escalated_human_review": escalated,
        "stopped_reason": stopped_reason,
        "learning_record_id": learning_record_id,
        "iterations": list_iterations_for_decision(db, dec.decision_id, include_internal_signals=False),
    }


def record_report_generation_decision(
    db: Session,
    *,
    case_id: str,
    report_filename: str,
    validated: bool,
    actor: str = "Lead Investigator (Local)",
) -> str | None:
    """
    Record an actual report_generation task decision & pass/loop audit cleanly
    so Homepage Report Generation Average Loops reflect real generated reports.
    Never fails caller if DB logging has no evidence.
    """
    case_obj = db.query(Case).filter(Case.case_id == case_id).first()
    if not case_obj:
        return None
    active_policy, _ = get_active_policy(db)
    files = db.query(EvidenceFile).filter(EvidenceFile.case_id == case_id).all()
    contradictions = (
        db.query(ContradictionRecord)
        .filter(ContradictionRecord.case_id == case_id, ContradictionRecord.is_formatting_or_tz_only == False)  # noqa: E712
        .all()
    )
    findings = db.query(AnomalyFinding).filter(AnomalyFinding.case_id == case_id).all()

    gaps = db.query(EvidenceGap).filter(EvidenceGap.case_id == case_id).all()
    events = db.query(InvestigationEvent).filter(InvestigationEvent.case_id == case_id).all()
    events_by_evd: dict[str, list[InvestigationEvent]] = {}
    for ev in events:
        events_by_evd.setdefault(ev.source_evidence_id, []).append(ev)

    decision_id = f"ESEL-RPT-{uuid.uuid4().hex[:8].upper()}"
    sel_files = [ef for ef in files if ef.status in {"Successfully analysed", "Partially analysed"}][:10]
    sel_ids = [ef.evidence_id for ef in sel_files]
    report_sel_cards = [
        {
            "evidence_id": ef.evidence_id,
            "sha256_hash": ef.sha256_hash,
            "pre_hash_verified": ef.pre_hash_verified,
            "post_hash_verified": ef.post_hash_verified,
            "relevance_score": 0.75 if ef.status == "Successfully analysed" else 0.45,
            "exact_source_reference": f"[{ef.evidence_id} | report_source]",
            "corroborating_evidence": [],
            "evidence_status": ef.status,
            "relevant_events": [
                {"event_id": ev.event_id} for ev in events_by_evd.get(ef.evidence_id, [])[:5]
            ],
            "total_event_count": len(events_by_evd.get(ef.evidence_id, [])),
            "known_tz_event_count": sum(1 for ev in events_by_evd.get(ef.evidence_id, []) if not ev.is_missing_timestamp and ev.timezone_info != "UNKNOWN"),
        }
        for ef in sel_files
    ]
    report_conf = calibrate_evidence_confidence(
        case_files=files,
        selected_records=report_sel_cards,
        contradictions=contradictions,
        gaps=gaps,
        query_or_task=f"Validated report generation ({report_filename})",
    )
    loops = 0 if validated else 1
    summary_txt = f"Generated report {report_filename} grounded in {len(sel_ids)} analysed source file(s)."
    init_snap = {
        "decision_id": decision_id,
        "case_id": case_id,
        "policy_version": active_policy.policy_version,
        "selected_evidence_ids": sel_ids,
        "rejected_evidence_ids": [],
        "summary_explanation": summary_txt,
        "confidence_assessment": report_conf,
        "captured_at": datetime.now(timezone.utc).isoformat(),
    }

    rec = EvidenceSelectionDecision(
        decision_id=decision_id,
        case_id=case_id,
        task_type="report_generation",
        query_or_task=f"Validated report generation ({report_filename})",
        selected_evidence_ids_json=json.dumps(sel_ids),
        rejected_evidence_ids_json="[]",
        decision_details_json=json.dumps({
            "report_filename": report_filename,
            "findings_included": len(findings),
            "substantive_contradictions": len(contradictions),
            "selected": [],
            "rejected": [],
            "summary_explanation": summary_txt,
        }),
        initial_snapshot_json=json.dumps(init_snap),
        confidence_assessment_json=json.dumps(report_conf),
        policy_version=active_policy.policy_version,
        iteration_count=1 + loops,
        reasoning_loops=loops,
        completion_status="completed" if validated else "escalated_human_review",
        created_by=actor,
    )
    db.add(rec)
    db.flush()
    db.add(
        ReasoningCorrectionIteration(
            iteration_id=f"RITER-{uuid.uuid4().hex[:10].upper()}",
            decision_id=decision_id,
            case_id=case_id,
            task_type="report_generation",
            iteration_number=0,
            workflow_stage="independently_validate",
            is_initial_pass=True,
            counts_as_correction_loop=False,
            trigger_reason="Initial report grounding and validation pass",
            what_changed=f"Built structured report {report_filename}",
            why_better_supported="Separates confirmed investigator conclusions from machine-generated hypotheses",
            selected_evidence_after_json=json.dumps(sel_ids),
            previous_conclusion_json="{}",
            revised_conclusion_json=json.dumps(init_snap),
            validation_passed=validated,
            internal_reward_signal=report_conf["confidence_score"] if validated else -0.25,
            stopped_reason="report_validated" if validated else "report_validation_issue",
        )
    )
    db.commit()
    return decision_id


def serialize_iteration(rec: ReasoningCorrectionIteration, *, include_internal_signals: bool = False) -> dict[str, Any]:
    out = {
        "iteration_id": rec.iteration_id,
        "decision_id": rec.decision_id,
        "case_id": rec.case_id,
        "task_type": rec.task_type,
        "feedback_id": rec.feedback_id,
        "iteration_number": rec.iteration_number,
        "workflow_stage": rec.workflow_stage or "examine",
        "is_initial_pass": rec.is_initial_pass,
        "counts_as_correction_loop": rec.counts_as_correction_loop,
        "trigger_reason": rec.trigger_reason,
        "identified_gap": rec.identified_gap,
        "reconsidered_evidence": loads_json(rec.reconsidered_evidence_json, []),
        "what_changed": rec.what_changed,
        "why_better_supported": rec.why_better_supported,
        "selected_evidence_after": loads_json(rec.selected_evidence_after_json, []),
        "previous_conclusion": loads_json(rec.previous_conclusion_json, {}),
        "revised_conclusion": loads_json(rec.revised_conclusion_json, {}),
        "validation_passed": rec.validation_passed,
        "validation_checks": loads_json(rec.validation_checks_json, {}),
        "escalated_human_review": rec.escalated_human_review,
        "stopped_reason": rec.stopped_reason,
        "created_at": rec.created_at.isoformat() if rec.created_at else None,
    }
    if include_internal_signals:
        out["internal_reward_signal"] = rec.internal_reward_signal
        out["reward_breakdown"] = loads_json(rec.reward_breakdown_json, {})
    return out


def list_iterations_for_decision(
    db: Session,
    decision_id: str,
    *,
    include_internal_signals: bool = False,
) -> list[dict[str, Any]]:
    rows = (
        db.query(ReasoningCorrectionIteration)
        .filter(ReasoningCorrectionIteration.decision_id == decision_id)
        .order_by(ReasoningCorrectionIteration.iteration_number.asc(), ReasoningCorrectionIteration.created_at.asc())
        .all()
    )
    return [serialize_iteration(r, include_internal_signals=include_internal_signals) for r in rows]
