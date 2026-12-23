"""Intelligence Dashboard Metrics Service — all 10 measurable KPI groups from real persisted DB records."""

from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any

from sqlalchemy.orm import Session

from ...config import load_settings
from ...models import (
    AnomalyFinding,
    Case,
    EvidenceFile,
    EvidenceSelectionDecision,
    InvestigatorFeedbackEntry,
    InvestigatorReview,
    LearningPolicyVersion,
    PolicyBenchmarkComparison,
    ReasoningCorrectionIteration,
    ValidatedLearningRecord,
)
from .common import (
    PAIRWISE_SCORER_ALGORITHM_ID,
    PAIRWISE_SCORER_ALGORITHM_LABEL,
    get_active_policy,
    loads_json,
)
from .learning_pipeline import check_split_leakage


COMPLETED_STATUSES = ("completed", "abstained", "escalated_human_review")


def _safe_avg(values: list[float]) -> float | None:
    return round(sum(values) / len(values), 4) if values else None


def _policy_display_label(algorithm_name: str) -> str:
    if algorithm_name == PAIRWISE_SCORER_ALGORITHM_ID:
        return PAIRWISE_SCORER_ALGORITHM_LABEL
    if "baseline" in (algorithm_name or ""):
        return "Deterministic Baseline Scorer"
    return algorithm_name or "Unknown"


def compute_learning_dashboard_metrics(db: Session, *, case_id: str | None = None) -> dict[str, Any]:
    """
    Calculate all 10 real CASEWEAVE Intelligence Dashboard metrics from persisted SQLite records.
    Strict guarantees:
    - Excludes initial pass & no-op retries when counting genuine reasoning correction loops.
    - Separates evidence_selection and report_generation tasks cleanly.
    - Excludes benchmark/synthetic eval runs from operational loop counts.
    - Never fabricates numbers: returns null / explicit unavailable states when data is absent.
    - Keeps every legacy top-level field intact for backward compatibility.
    """
    active_policy, _ = get_active_policy(db)
    settings = load_settings()

    # 1. Investigation cases
    case_q = db.query(Case)
    if case_id:
        case_q = case_q.filter(Case.case_id == case_id)
    cases_rows = case_q.all()
    cases_map = {c.case_id: c.title for c in cases_rows}
    cases_metrics = {
        "total": len(cases_rows),
        "active": sum(1 for c in cases_rows if c.status == "active"),
        "archived": sum(1 for c in cases_rows if c.status != "active"),
        "demo": sum(1 for c in cases_rows if c.is_demo),
        "real": sum(1 for c in cases_rows if not c.is_demo),
    }

    # 2. Evidence files & processing statuses
    ev_q = db.query(EvidenceFile)
    if case_id:
        ev_q = ev_q.filter(EvidenceFile.case_id == case_id)
    ev_rows = ev_q.all()
    ev_status_counts = dict(sorted(Counter(ef.status for ef in ev_rows).items()))
    ev_metrics = {
        "total": len(ev_rows),
        "by_status": ev_status_counts,
        "hash_verified_both": sum(1 for ef in ev_rows if ef.pre_hash_verified and ef.post_hash_verified),
        "hash_unverified": sum(1 for ef in ev_rows if not (ef.pre_hash_verified and ef.post_hash_verified)),
        "duplicates_flagged": sum(1 for ef in ev_rows if ef.is_duplicate_of),
        "total_bytes": sum(int(ef.file_size or 0) for ef in ev_rows),
    }

    # 3. Detected anomalies & reviewed findings
    anom_q = db.query(AnomalyFinding)
    rev_q = db.query(InvestigatorReview)
    if case_id:
        anom_q = anom_q.filter(AnomalyFinding.case_id == case_id)
        rev_q = rev_q.filter(InvestigatorReview.case_id == case_id)
    anom_rows = anom_q.all()
    rev_count = rev_q.count()
    anom_by_sev = dict(sorted(Counter(f.severity for f in anom_rows).items()))
    anom_by_status = dict(sorted(Counter(f.verification_status for f in anom_rows).items()))
    reviewed_anomalies = sum(
        1 for f in anom_rows
        if f.verification_status not in {"Requires verification", "unreviewed"} or f.reviewed_at is not None
    )
    anomalies_metrics = {
        "total": len(anom_rows),
        "reviewed": reviewed_anomalies,
        "pending_review": len(anom_rows) - reviewed_anomalies,
        "confirmed": sum(1 for f in anom_rows if f.verification_status == "Confirmed"),
        "rejected": sum(1 for f in anom_rows if f.verification_status == "Rejected"),
        "requires_further_exam": sum(1 for f in anom_rows if f.verification_status == "Requires further examination"),
        "by_severity": anom_by_sev,
        "by_status": anom_by_status,
        "investigator_reviews_total": rev_count,
    }

    # 4 & 5. Investigator feedback submissions & validation outcomes (exclude deleted-case tombstones from active totals)
    tombstoned_fb_q = db.query(InvestigatorFeedbackEntry).filter(InvestigatorFeedbackEntry.case_deleted == True)  # noqa: E712
    if case_id:
        tombstoned_fb_q = tombstoned_fb_q.filter(
            (InvestigatorFeedbackEntry.deleted_case_id == case_id)
            | (InvestigatorFeedbackEntry.associated_case_id == case_id)
            | (InvestigatorFeedbackEntry.ui_case_id == case_id)
        )
    tombstoned_fb_count = tombstoned_fb_q.count()

    fb_all_q = db.query(InvestigatorFeedbackEntry).filter(InvestigatorFeedbackEntry.case_deleted == False)  # noqa: E712
    if case_id:
        fb_all_q = fb_all_q.filter(
            (InvestigatorFeedbackEntry.associated_case_id == case_id)
            | (InvestigatorFeedbackEntry.ui_case_id == case_id)
        )
    fb_rows = fb_all_q.all()
    fb_by_status = dict(sorted(Counter(r.status for r in fb_rows).items()))
    fb_by_outcome = dict(sorted(Counter(r.validation_outcome for r in fb_rows).items()))
    feedback_metrics = {
        "total": len(fb_rows),
        "tombstoned_deleted_case_count": tombstoned_fb_count,
        "by_status": fb_by_status,
        "by_category": dict(sorted(Counter(r.feedback_category for r in fb_rows).items())),
        "multi_case_count": sum(1 for r in fb_rows if len(loads_json(r.multi_case_ids_json, [])) >= 2),
        "incorporated_count": sum(1 for r in fb_rows if r.status == "incorporated"),
        "override_count": sum(1 for r in fb_rows if bool(r.validation_override_reason)),
    }
    validation_outcome_metrics = {
        "total_evaluated": len(fb_rows),
        "accepted": fb_by_outcome.get("ACCEPTED", 0),
        "needs_clarification": fb_by_outcome.get("NEEDS_CLARIFICATION", 0),
        "rejected": fb_by_outcome.get("REJECTED", 0),
        "quarantined_for_review": fb_by_outcome.get("QUARANTINED_FOR_REVIEW", 0),
        "by_outcome": fb_by_outcome,
    }

    # 6, 7, 8. Evidence selection decisions, reasoning iterations, justification quality, confidence & abstention
    q = db.query(EvidenceSelectionDecision).filter(
        EvidenceSelectionDecision.is_benchmark_run == False,  # noqa: E712
        EvidenceSelectionDecision.completion_status.in_(COMPLETED_STATUSES),
    )
    if case_id:
        q = q.filter(EvidenceSelectionDecision.case_id == case_id)
    decisions = q.order_by(EvidenceSelectionDecision.created_at.asc()).all()

    decision_ids = [d.decision_id for d in decisions]
    genuine_loops_by_dec: dict[str, int] = defaultdict(int)
    noop_prevented_count = 0
    escalated_iter_count = 0
    if decision_ids:
        iter_rows = (
            db.query(ReasoningCorrectionIteration)
            .filter(ReasoningCorrectionIteration.decision_id.in_(decision_ids))
            .all()
        )
        for ir in iter_rows:
            if ir.counts_as_correction_loop:
                genuine_loops_by_dec[ir.decision_id] += 1
            if ir.stopped_reason == "no_op_loop_prevented":
                noop_prevented_count += 1
            if ir.escalated_human_review:
                escalated_iter_count += 1

    ev_sel_decs = [d for d in decisions if d.task_type == "evidence_selection"]
    rpt_gen_decs = [d for d in decisions if d.task_type == "report_generation"]

    total_tasks = len(decisions)
    total_loops = sum(genuine_loops_by_dec[d.decision_id] for d in decisions)
    ev_loops = sum(genuine_loops_by_dec[d.decision_id] for d in ev_sel_decs)
    rpt_loops = sum(genuine_loops_by_dec[d.decision_id] for d in rpt_gen_decs)

    overall_avg = round(total_loops / total_tasks, 3) if total_tasks > 0 else None
    ev_sel_avg = round(ev_loops / len(ev_sel_decs), 3) if ev_sel_decs else None
    rpt_gen_avg = round(rpt_loops / len(rpt_gen_decs), 3) if rpt_gen_decs else None

    # Justification quality & confidence stats strictly computed from persisted EvidenceSelectionDecision rows
    selected_counts: list[float] = []
    rejected_counts: list[float] = []
    cit_valid_hits = 0
    cit_total_checked = 0
    prov_ratios: list[float] = []
    epistemic_complete_hits = 0
    conf_scores: list[float] = []
    stance_counter: Counter[str] = Counter()
    abstained_count = 0
    revised_decision_count = 0

    for d in decisions:
        det = loads_json(d.decision_details_json, {})
        conf = loads_json(d.confidence_assessment_json, {})
        sel_ids = loads_json(d.selected_evidence_ids_json, [])
        rej_total = int(det.get("total_rejected_count", len(loads_json(d.rejected_evidence_ids_json, []))))
        selected_counts.append(float(len(sel_ids)))
        rejected_counts.append(float(rej_total))

        if d.reasoning_loops and d.reasoning_loops > 0:
            revised_decision_count += 1

        if d.task_type == "evidence_selection":
            cit_val = det.get("ai_citation_validation")
            if isinstance(cit_val, dict):
                cit_total_checked += 1
                if cit_val.get("cited_ids_valid", True):
                    cit_valid_hits += 1
            epi = det.get("epistemic_separation")
            if isinstance(epi, dict) and all(
                k in epi for k in ("directly_extracted_facts", "deterministic_analytical_findings", "ai_interpretations", "unverified_hypotheses")
            ):
                epistemic_complete_hits += 1

        factors = conf.get("factors") if isinstance(conf, dict) else None
        if isinstance(factors, dict) and isinstance(factors.get("provenance_completeness"), (int, float)):
            prov_ratios.append(float(factors["provenance_completeness"]))
        if isinstance(conf, dict) and isinstance(conf.get("confidence_score"), (int, float)):
            conf_scores.append(float(conf["confidence_score"]))
        if isinstance(conf, dict) and conf.get("stance"):
            stance_counter[str(conf["stance"])] += 1
        if d.completion_status == "abstained" or (isinstance(conf, dict) and conf.get("abstained")):
            abstained_count += 1

    justification_quality_metrics = {
        "available": len(ev_sel_decs) > 0,
        "decisions_total": total_tasks,
        "evidence_selection_decisions": len(ev_sel_decs),
        "avg_selected_evidence": _safe_avg(selected_counts),
        "avg_rejected_alternatives": _safe_avg(rejected_counts),
        "citation_validity_rate": round(cit_valid_hits / cit_total_checked, 4) if cit_total_checked > 0 else None,
        "provenance_completeness_avg": _safe_avg(prov_ratios),
        "epistemic_separation_coverage": round(epistemic_complete_hits / len(ev_sel_decs), 4) if ev_sel_decs else None,
        "revised_decisions_count": revised_decision_count,
    }

    confidence_abstention_metrics = {
        "available": len(conf_scores) > 0 or total_tasks > 0,
        "assessed_decisions": len(conf_scores),
        "avg_confidence": _safe_avg(conf_scores),
        "min_confidence": round(min(conf_scores), 4) if conf_scores else None,
        "max_confidence": round(max(conf_scores), 4) if conf_scores else None,
        "abstained_count": abstained_count,
        "abstention_rate": round(abstained_count / total_tasks, 4) if total_tasks > 0 else None,
        "stance_distribution": dict(sorted(stance_counter.items())),
    }

    # Case-wise breakdown
    by_case: dict[str, list[EvidenceSelectionDecision]] = defaultdict(list)
    for d in decisions:
        by_case[d.case_id].append(d)

    case_wise_averages: list[dict[str, Any]] = []
    for cid, c_decs in sorted(by_case.items()):
        c_ev = [d for d in c_decs if d.task_type == "evidence_selection"]
        c_rp = [d for d in c_decs if d.task_type == "report_generation"]
        c_loops = sum(genuine_loops_by_dec[d.decision_id] for d in c_decs)
        case_wise_averages.append(
            {
                "case_id": cid,
                "case_title": cases_map.get(cid, cid),
                "completed_tasks": len(c_decs),
                "evidence_selection_tasks": len(c_ev),
                "report_generation_tasks": len(c_rp),
                "avg_reasoning_loops": round(c_loops / len(c_decs), 3),
                "evidence_selection_avg_loops": round(sum(genuine_loops_by_dec[d.decision_id] for d in c_ev) / len(c_ev), 3) if c_ev else None,
                "report_generation_avg_loops": round(sum(genuine_loops_by_dec[d.decision_id] for d in c_rp) / len(c_rp), 3) if c_rp else None,
            }
        )

    # Trend over time (bucketed by YYYY-MM-DD so chronology is exact)
    by_day: dict[str, list[EvidenceSelectionDecision]] = defaultdict(list)
    for d in decisions:
        day = d.created_at.date().isoformat() if d.created_at else "unknown"
        by_day[day].append(d)

    trend_over_time: list[dict[str, Any]] = []
    for day in sorted(by_day.keys()):
        day_decs = by_day[day]
        day_ev = [d for d in day_decs if d.task_type == "evidence_selection"]
        day_rp = [d for d in day_decs if d.task_type == "report_generation"]
        day_loops = sum(genuine_loops_by_dec[d.decision_id] for d in day_decs)
        trend_over_time.append(
            {
                "date": day,
                "task_count": len(day_decs),
                "avg_loops": round(day_loops / len(day_decs), 3),
                "evidence_selection_avg": round(sum(genuine_loops_by_dec[d.decision_id] for d in day_ev) / len(day_ev), 3) if day_ev else None,
                "report_generation_avg": round(sum(genuine_loops_by_dec[d.decision_id] for d in day_rp) / len(day_rp), 3) if day_rp else None,
            }
        )

    # 9. Verified corrections incorporated & dataset splits
    lrn_q = db.query(ValidatedLearningRecord).filter(ValidatedLearningRecord.validation_result == "verified")
    if case_id:
        lrn_q = lrn_q.filter(ValidatedLearningRecord.source_case_id == case_id)
    lrn_rows = lrn_q.all()
    split_counts = dict(sorted(Counter(r.dataset_split for r in lrn_rows).items()))
    verified_learning_count = len(lrn_rows)
    accepted_feedback_count = fb_by_outcome.get("ACCEPTED", 0)
    policy_count = db.query(LearningPolicyVersion).count()
    leakage = check_split_leakage(db)

    # 10. Baseline vs improved reasoning performance (latest real persisted PolicyBenchmarkComparison)
    latest_comp = (
        db.query(PolicyBenchmarkComparison)
        .order_by(PolicyBenchmarkComparison.created_at.desc())
        .first()
    )
    if latest_comp is None:
        baseline_vs_improved: dict[str, Any] = {
            "available": False,
            "status": "no_benchmark_run_yet",
            "message": "No held-out policy benchmark comparison has been executed yet.",
            "comparison_id": None,
            "baseline_policy_version": active_policy.policy_version,
            "candidate_policy_version": None,
            "heldout_case_ids": [],
            "baseline_metrics": None,
            "candidate_metrics": None,
            "deltas": None,
            "ground_truth_status": None,
            "unmeasured_metrics": [],
            "regression_detected": None,
            "promotion_decision": None,
            "created_at": None,
        }
    else:
        cand_m = loads_json(latest_comp.candidate_metrics_json, {})
        base_m = loads_json(latest_comp.baseline_metrics_json, {})
        baseline_vs_improved = {
            "available": True,
            "status": latest_comp.promotion_decision,
            "message": latest_comp.summary,
            "comparison_id": latest_comp.comparison_id,
            "baseline_policy_version": latest_comp.baseline_policy_version,
            "candidate_policy_version": latest_comp.candidate_policy_version,
            "heldout_case_ids": loads_json(latest_comp.heldout_case_ids_json, []),
            "baseline_metrics": base_m,
            "candidate_metrics": cand_m,
            "deltas": loads_json(latest_comp.deltas_json, {}),
            "ground_truth_status": cand_m.get("ground_truth_status"),
            "unmeasured_metrics": cand_m.get("unmeasured_metrics", []),
            "regression_detected": bool(latest_comp.regression_detected),
            "promotion_decision": latest_comp.promotion_decision,
            "created_at": latest_comp.created_at.isoformat() if latest_comp.created_at else None,
        }

    return {
        "has_data": total_tasks > 0,
        "scope_case_id": case_id,
        "overall_avg_reasoning_loops": overall_avg,
        "evidence_selection_avg_loops": ev_sel_avg,
        "report_generation_avg_loops": rpt_gen_avg,
        "completed_tasks_total": total_tasks,
        "evidence_selection_tasks_completed": len(ev_sel_decs),
        "report_generation_tasks_completed": len(rpt_gen_decs),
        "total_genuine_correction_loops": total_loops,
        "escalated_human_review_count": sum(1 for d in decisions if d.completion_status == "escalated_human_review"),
        "escalated_iterations_count": escalated_iter_count,
        "no_op_prevented_count": noop_prevented_count,
        "case_wise_averages": case_wise_averages,
        "trend_over_time": trend_over_time,
        "validated_learning_progress": {
            "accepted_feedback_count": accepted_feedback_count,
            "incorporated_feedback_count": feedback_metrics["incorporated_count"],
            "verified_learning_records_count": verified_learning_count,
            "dataset_splits": {
                "train": split_counts.get("train", 0),
                "validation": split_counts.get("validation", 0),
                "held_out_test": split_counts.get("held_out_test", 0),
            },
            "split_leakage_detected": leakage["leakage_detected"],
            "active_policy_version": active_policy.policy_version,
            "active_algorithm": active_policy.algorithm_name,
            "active_algorithm_label": _policy_display_label(active_policy.algorithm_name),
            "genuine_rl_implemented": False,
            "policy_versions_count": policy_count,
            "cross_case_learning_enabled": bool(settings.cross_case_learning_enabled),
        },
        # Structured 10-metric Intelligence Dashboard sections (strictly real DB records, never fabricated)
        "dashboard_metrics": {
            "cases": cases_metrics,
            "evidence_and_processing": ev_metrics,
            "anomalies_and_reviews": anomalies_metrics,
            "feedback_submissions": feedback_metrics,
            "feedback_validation_outcomes": validation_outcome_metrics,
            "justification_quality": justification_quality_metrics,
            "reasoning_iterations": {
                "completed_tasks_total": total_tasks,
                "total_genuine_correction_loops": total_loops,
                "overall_avg_reasoning_loops": overall_avg,
                "evidence_selection_avg_loops": ev_sel_avg,
                "report_generation_avg_loops": rpt_gen_avg,
                "escalated_human_review_count": sum(1 for d in decisions if d.completion_status == "escalated_human_review"),
                "no_op_prevented_count": noop_prevented_count,
            },
            "confidence_and_abstention": confidence_abstention_metrics,
            "verified_corrections_incorporated": {
                "verified_learning_records_count": verified_learning_count,
                "incorporated_feedback_count": feedback_metrics["incorporated_count"],
                "dataset_splits": {
                    "train": split_counts.get("train", 0),
                    "validation": split_counts.get("validation", 0),
                    "held_out_test": split_counts.get("held_out_test", 0),
                },
                "split_leakage_detected": leakage["leakage_detected"],
            },
            "baseline_vs_improved": baseline_vs_improved,
        },
        "metric_methodology_note": (
            "All metrics are computed strictly from persisted SQLite records. Missing or unmeasured values are reported as null/unavailable rather than fabricated. "
            "Average reasoning loops measure genuine validation-triggered re-examinations per completed task "
            "(initial analysis pass and completion checks are excluded)."
        ),
    }
