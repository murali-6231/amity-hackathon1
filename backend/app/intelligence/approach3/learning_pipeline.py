"""Modules G (Learning Memory & Case Isolation), I (Offline Staged RL & Policy Updates), and K (10-Metric Benchmarking & Rollback)."""

from __future__ import annotations

import hashlib
import json
import re
import uuid
from datetime import datetime, timezone
from typing import Any

from sklearn.linear_model import LogisticRegression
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
    EvidenceSelectionDecision,
    FeedbackContextSession,
    InvestigatorFeedbackEntry,
    LearningPolicyVersion,
    PolicyBenchmarkComparison,
    ValidatedLearningRecord,
)
from .common import (
    BASELINE_FEATURE_ORDER,
    CASE_ID_RE,
    DEFAULT_POLICY_WEIGHTS,
    EMAIL_RE,
    EVD_ID_RE,
    IPV4_RE,
    PAIRWISE_SCORER_ALGORITHM_ID,
    PAIRWISE_SCORER_ALGORITHM_LABEL,
    PHONE_RE,
    PLATE_RE,
    append_feedback_status_event,
    ensure_baseline_policy,
    get_active_policy,
    loads_json,
)
from .feedback_gateway import validate_feedback_against_case
from .justification_engine import evaluate_and_justify_selection


def _abstract_learning_pattern(
    feedback_text: str,
    *,
    case_id: str,
    source_files: list[EvidenceFile],
    original_ids: list[str],
    corrected_ids: list[str],
    entities: list[Entity],
    task_type: str,
) -> dict[str, Any]:
    """Strip case-specific identifiers/PII into structural forensic reasoning patterns for safe cross-case transfer."""
    scrubbed = feedback_text or ""
    if case_id:
        scrubbed = re.sub(re.escape(case_id), "<CASE>", scrubbed, flags=re.I)
    scrubbed = CASE_ID_RE.sub("<CASE>", scrubbed)
    scrubbed = EVD_ID_RE.sub("<EVIDENCE>", scrubbed)
    for ef in source_files:
        if ef.original_filename and len(ef.original_filename) >= 4:
            scrubbed = re.sub(re.escape(ef.original_filename), "<EVIDENCE_FILE>", scrubbed, flags=re.I)
    scrubbed = EMAIL_RE.sub("<EMAIL>", scrubbed)
    scrubbed = IPV4_RE.sub("<IP_ADDR>", scrubbed)
    scrubbed = PLATE_RE.sub("<VEHICLE_PLATE>", scrubbed)
    scrubbed = PHONE_RE.sub("<PHONE>", scrubbed)
    # Scrub both display_label and normalized_value, longest-first, with word boundaries for alphanumeric tokens
    entity_terms: list[tuple[str, str]] = []
    for ent in entities:
        placeholder = f"<{ent.entity_type.upper()}>"
        for raw_val in (ent.display_label, ent.normalized_value):
            val = (raw_val or "").strip()
            if len(val) >= 4:
                entity_terms.append((val, placeholder))
    entity_terms.sort(key=lambda pair: len(pair[0]), reverse=True)
    for val, placeholder in entity_terms:
        esc = re.escape(val)
        pat = (rf"(?<!\w){esc}(?!\w)" if val[0].isalnum() and val[-1].isalnum() else esc)
        scrubbed = re.sub(pat, placeholder, scrubbed, flags=re.I)

    by_id = {ef.evidence_id: ef for ef in source_files}
    added_ids = [eid for eid in corrected_ids if eid not in original_ids]
    added_formats = sorted({by_id[eid].detected_format for eid in added_ids if eid in by_id})
    removed_ids = [eid for eid in original_ids if eid not in corrected_ids]
    removed_formats = sorted({by_id[eid].detected_format for eid in removed_ids if eid in by_id})

    return {
        "task_type": task_type,
        "scrubbed_rationale": scrubbed[:400],
        "added_evidence_formats": added_formats,
        "removed_evidence_formats": removed_formats,
        "selection_delta": len(added_ids) - len(removed_ids),
        "contains_direct_case_pii": False,
        "derived_from_case_id_redacted": hashlib.sha256(case_id.encode("utf-8")).hexdigest()[:12],
    }


def _assign_dataset_split(source_case_id: str, _learning_seed: str = "") -> str:
    """Deterministically isolate train vs validation vs held_out_test splits strictly by case_id (zero same-case leakage)."""
    canonical = (source_case_id or "UNKNOWN").strip().upper()
    bucket = int(hashlib.sha256(f"case_split_v2:{canonical}".encode("utf-8")).hexdigest()[:8], 16) % 100
    if bucket < 70:
        return "train"
    if bucket < 85:
        return "validation"
    return "held_out_test"


def check_split_leakage(db: Session) -> dict[str, Any]:
    """Detect any source_case_id appearing in more than one dataset split."""
    splits_by_case: dict[str, set[str]] = {}
    for rec in db.query(ValidatedLearningRecord).filter(ValidatedLearningRecord.validation_result == "verified").all():
        splits_by_case.setdefault(rec.source_case_id.upper(), set()).add(rec.dataset_split)
    overlapping = {cid: sorted(sp) for cid, sp in sorted(splits_by_case.items()) if len(sp) > 1}
    return {
        "leakage_detected": len(overlapping) > 0,
        "overlapping_cases": overlapping,
    }


def ingest_validated_feedback_to_memory(
    db: Session,
    *,
    feedback_entry: InvestigatorFeedbackEntry,
    decision: EvidenceSelectionDecision | None,
    original_selected_ids: list[str],
    corrected_selected_ids: list[str],
    dataset_split_override: str | None = None,
) -> ValidatedLearningRecord | None:
    """
    Create a traceably isolated Module G ValidatedLearningRecord ONLY when ALL four Module D
    learning restrictions are satisfied. Never ingests ambiguous/conflicting/unvalidated entries.
    """
    ctx = db.query(FeedbackContextSession).filter(FeedbackContextSession.context_id == feedback_entry.context_id).first()
    if feedback_entry.case_deleted or feedback_entry.validation_outcome != "ACCEPTED":
        return None
    if not ctx or ctx.case_deleted or ctx.context_state not in {"CONFIRMED", "MULTI_CASE"}:
        return None

    case_id = feedback_entry.associated_case_id or (decision.case_id if decision else None)
    if not case_id:
        return None
    case_obj = db.query(Case).filter(Case.case_id == case_id).first()
    if not case_obj or case_obj.status != "active":
        return None

    existing = db.query(ValidatedLearningRecord).filter(ValidatedLearningRecord.feedback_id == feedback_entry.feedback_id).first()
    if existing:
        return existing

    files = db.query(EvidenceFile).filter(EvidenceFile.case_id == case_id).all()
    entities = db.query(Entity).filter(Entity.case_id == case_id).all()
    settings = load_settings()

    details = loads_json(decision.decision_details_json, {}) if decision else {}
    selected_cards = {c["evidence_id"]: c for c in details.get("selected", []) if isinstance(c, dict) and c.get("evidence_id")}
    rejected_cards = {c["evidence_id"]: c for c in details.get("rejected", []) if isinstance(c, dict) and c.get("evidence_id")}
    all_cards = {**rejected_cards, **selected_cards}

    # Build average chosen vs rejected feature difference if available for ML preference updates
    chosen_vecs = [all_cards[eid]["feature_vector"] for eid in corrected_selected_ids if eid in all_cards and "feature_vector" in all_cards[eid]]
    rejected_pool = [eid for eid in all_cards if eid not in corrected_selected_ids]
    rejected_vecs = [all_cards[eid]["feature_vector"] for eid in rejected_pool if "feature_vector" in all_cards[eid]]

    delta_features: dict[str, float] = {}
    if chosen_vecs:
        for fn in BASELINE_FEATURE_ORDER:
            c_mean = sum(float(v.get(fn, 0.0)) for v in chosen_vecs) / len(chosen_vecs)
            r_mean = (sum(float(v.get(fn, 0.0)) for v in rejected_vecs) / len(rejected_vecs)) if rejected_vecs else 0.35
            delta_features[fn] = round(c_mean - r_mean, 4)

    task_type = decision.task_type if decision else "evidence_selection"
    abstract_pattern = _abstract_learning_pattern(
        feedback_entry.feedback_text,
        case_id=case_id,
        source_files=files,
        original_ids=original_selected_ids,
        corrected_ids=corrected_selected_ids,
        entities=entities,
        task_type=task_type,
    )
    active_policy, _ = get_active_policy(db)
    learning_id = f"LRN-{uuid.uuid4().hex[:10].upper()}"
    split = dataset_split_override or _assign_dataset_split(case_id, feedback_entry.feedback_id)
    prov_raw = f"{learning_id}|{case_id}|{feedback_entry.feedback_id}|{','.join(corrected_selected_ids)}"
    prov_hash = hashlib.sha256(prov_raw.encode("utf-8")).hexdigest()

    rec = ValidatedLearningRecord(
        learning_id=learning_id,
        source_case_id=case_id,
        feedback_id=feedback_entry.feedback_id,
        decision_id=decision.decision_id if decision else None,
        task_type=task_type,
        evidence_types_json=json.dumps(abstract_pattern["added_evidence_formats"]),
        original_selection_json=json.dumps(original_selected_ids),
        original_justification=details.get("summary_explanation", ""),
        investigator_feedback_summary=feedback_entry.feedback_text[:500],
        feedback_validation_result=feedback_entry.validation_outcome,
        corrected_selection_json=json.dumps(corrected_selected_ids),
        supporting_evidence_refs_json=feedback_entry.referenced_evidence_json,
        feature_vector_json=json.dumps(delta_features),
        abstracted_pattern_json=json.dumps(abstract_pattern),
        cross_case_transferable=bool(settings.cross_case_learning_enabled),
        validation_result="verified",
        dataset_split=split,
        policy_version=active_policy.policy_version,
        provenance_hash=prov_hash,
    )
    db.add(rec)
    db.flush()
    return rec


def review_feedback_entry(
    db: Session,
    feedback_id: str,
    *,
    decision: str,
    notes: str = "",
    override_reason: str = "",
    associated_case_id: str | None = None,
    actor: str = "Lead Investigator (Local)",
) -> dict[str, Any]:
    """Authorised human review action on quarantined/ambiguous/clarification feedback entries.
    Requires explicit justification whenever overriding REJECTED or QUARANTINED_FOR_REVIEW outcomes.
    """
    from .disambiguation_engine import serialize_feedback_entry

    entry = db.query(InvestigatorFeedbackEntry).filter(InvestigatorFeedbackEntry.feedback_id == feedback_id).first()
    if not entry:
        raise NotFoundError(f"Feedback entry '{feedback_id}' not found.")
    ctx = db.query(FeedbackContextSession).filter(FeedbackContextSession.context_id == entry.context_id).first()
    if entry.case_deleted or (ctx and ctx.case_deleted):
        raise ValidationError(
            f"Feedback entry '{feedback_id}' is tombstoned because its source case was deleted and cannot be reviewed or incorporated."
        )
    now = datetime.now(timezone.utc)
    old_status = entry.status
    old_outcome = entry.validation_outcome
    entry.reviewed_by = actor
    entry.reviewed_at = now
    if notes:
        entry.investigator_clarification = notes

    target_cid = associated_case_id or entry.associated_case_id or (ctx.confirmed_case_id if ctx else None)
    learning_id = None
    is_override = (
        decision in {"accept", "incorporate"}
        and old_outcome in {"REJECTED", "QUARANTINED_FOR_REVIEW"}
    )
    justification = (override_reason or notes or "").strip()

    if decision == "reject":
        entry.status = "rejected_unrelated"
        entry.validation_outcome = "REJECTED"
    elif decision == "quarantine":
        entry.status = "quarantined_for_review"
        entry.validation_outcome = "QUARANTINED_FOR_REVIEW"
    elif decision in {"accept", "incorporate"}:
        if is_override and len(justification) < 10:
            raise ValidationError(
                "Overriding a REJECTED or QUARANTINED_FOR_REVIEW entry requires an explicit justification "
                "(override_reason or notes, minimum 10 characters)."
            )
        if not target_cid:
            raise ValidationError("associated_case_id is required to accept or incorporate feedback.")
        c_obj = db.query(Case).filter(Case.case_id == target_cid).first()
        if not c_obj:
            raise NotFoundError(f"Case '{target_cid}' not found.")
        if c_obj.status != "active":
            raise ValidationError(f"Cannot incorporate closed/archived case '{target_cid}' directly into active training policy.")

        # Re-run gateway validation so evidence/contamination issues remain transparently documented
        gw_recheck = validate_feedback_against_case(
            db,
            feedback_text=entry.feedback_text,
            feedback_category=entry.feedback_category,
            target_case_id=target_cid,
            ui_case_id=target_cid,
            explicit_case_id=target_cid,
            referenced_evidence=loads_json(entry.referenced_evidence_json, []),
            expected_selected_evidence_ids=loads_json(entry.expected_selected_evidence_ids_json, []),
            context_state="CONFIRMED",
            context_conflict_detected=False,
        )
        # Never allow promoting unverified cross-case/nonexistent refs silently without explicit override record
        if not is_override and gw_recheck["outcome"] != "ACCEPTED":
            entry.validation_report_json = json.dumps(gw_recheck)
            entry.validation_outcome = gw_recheck["outcome"]
            entry.status = gw_recheck["status"]
            append_feedback_status_event(
                db,
                feedback_id=feedback_id,
                from_status=old_status,
                to_status=gw_recheck["status"],
                validation_outcome=gw_recheck["outcome"],
                actor=actor,
                reason="Re-validation blocked acceptance pending proof or explicit override justification.",
            )
            db.commit()
            raise ValidationError(
                f"Feedback failed validation gateway check (outcome={gw_recheck['outcome']}); "
                "resolve proof gaps or provide explicit override_reason."
            )

        entry.associated_case_id = target_cid
        if ctx:
            ctx.confirmed_case_id = target_cid
            ctx.context_state = "CONFIRMED"
        entry.context_decision = "CONFIRMED"
        entry.validation_outcome = "ACCEPTED"
        entry.status = "accepted"
        if is_override:
            entry.validation_override_reason = justification
            gw_recheck["override_applied"] = True
            gw_recheck["override_reason"] = justification
            gw_recheck["prior_outcome"] = old_outcome
        entry.validation_report_json = json.dumps(gw_recheck)

        if decision == "incorporate":
            dec = (
                db.query(EvidenceSelectionDecision).filter(EvidenceSelectionDecision.decision_id == entry.decision_id).first()
                if entry.decision_id
                else None
            )
            orig_ids = loads_json(dec.selected_evidence_ids_json, []) if dec else []
            corr_ids = loads_json(entry.expected_selected_evidence_ids_json, []) or [
                str(r.get("evidence_id") or "").upper() for r in loads_json(entry.referenced_evidence_json, []) if r.get("evidence_id")
            ]
            lrn = ingest_validated_feedback_to_memory(
                db,
                feedback_entry=entry,
                decision=dec,
                original_selected_ids=orig_ids,
                corrected_selected_ids=corr_ids or orig_ids,
            )
            if lrn:
                learning_id = lrn.learning_id
                entry.status = "incorporated"

    append_feedback_status_event(
        db,
        feedback_id=feedback_id,
        from_status=old_status,
        to_status=entry.status,
        validation_outcome=entry.validation_outcome,
        actor=actor,
        reason=justification or f"Human review decision: {decision}.",
        details={"is_override": is_override, "prior_outcome": old_outcome, "learning_record_id": learning_id},
    )
    record_audit(
        db,
        actor=actor,
        action="FEEDBACK_OVERRIDE_REVIEW" if is_override else "FEEDBACK_HUMAN_REVIEWED",
        case_id=entry.associated_case_id,
        details={
            "feedback_id": feedback_id,
            "decision": decision,
            "is_override": is_override,
            "prior_outcome": old_outcome,
            "learning_id": learning_id,
        },
    )
    db.commit()
    db.refresh(entry)
    return {"feedback": serialize_feedback_entry(entry), "learning_record_id": learning_id}


def train_candidate_policy(
    db: Session,
    *,
    auto_promote_if_better: bool = False,
    notes: str = "",
    actor: str = "Lead Investigator (Local)",
) -> dict[str, Any]:
    """
    Offline Pairwise Preference Linear Scorer Training Pipeline:
    Fits a regularized LogisticRegression linear scorer on pairwise preference feature deltas
    strictly from validated 'train' records and validates on disjoint held-out cases.
    NOT genuine reinforcement learning — Qwen 2.5 1.5B weights are never modified.
    """
    ensure_baseline_policy(db)
    active_policy, base_weights = get_active_policy(db)
    leakage = check_split_leakage(db)
    if leakage["leakage_detected"]:
        raise ValidationError(
            f"Train/validation/test leakage detected across cases: {leakage['overlapping_cases']}. "
            "Fix overlapping dataset_split assignments before training."
        )

    all_records = db.query(ValidatedLearningRecord).filter(ValidatedLearningRecord.validation_result == "verified").all()
    train_recs = [r for r in all_records if r.dataset_split == "train"]
    val_recs = [r for r in all_records if r.dataset_split == "validation"]
    test_recs = [r for r in all_records if r.dataset_split == "held_out_test"]

    # Build pairwise preference samples from feature deltas in train_recs strictly (x_pos = +delta, x_neg = -delta)
    X: list[list[float]] = []
    y: list[int] = []
    for rec in train_recs:
        delta = loads_json(rec.feature_vector_json, {})
        vec = [float(delta.get(fn, 0.0)) for fn in BASELINE_FEATURE_ORDER]
        if any(abs(v) > 1e-6 for v in vec):
            X.append(vec)
            y.append(1)
            X.append([-v for v in vec])
            y.append(0)

    if len(train_recs) < 2 or len(X) < 4:
        return {
            "trained": False,
            "status": "insufficient_verified_training_data",
            "algorithm_label": PAIRWISE_SCORER_ALGORITHM_LABEL,
            "genuine_rl_implemented": False,
            "qwen_weights_modified": False,
            "separate_local_policy": True,
            "train_record_count": len(train_recs),
            "validation_record_count": len(val_recs),
            "heldout_test_record_count": len(test_recs),
            "split_leakage": leakage,
            "requirement": (
                "Need at least 2 verified, context-resolved training records with paired evidence feature deltas "
                "in the 'train' split before fitting a new local Offline Pairwise Preference Linear Scorer."
            ),
            "active_policy": serialize_policy_version(active_policy),
        }

    # Fit regularized pairwise preference linear classifier offline (not RL)
    clf = LogisticRegression(max_iter=300, random_state=42)
    clf.fit(X, y)
    coefs = clf.coef_[0]

    updated_weights = dict(base_weights)
    for idx, fn in enumerate(BASELINE_FEATURE_ORDER):
        # Conservative step towards learned pairwise preference weight blended with stable heuristic prior
        learned_val = float(DEFAULT_POLICY_WEIGHTS[fn]) + 0.45 * float(coefs[idx])
        updated_weights[fn] = round(max(-0.25, min(3.8, learned_val)), 4)

    # Validation split pairwise ranking accuracy check (never uses held_out_test!)
    val_hits = 0
    val_total = 0
    for rec in val_recs:
        delta = loads_json(rec.feature_vector_json, {})
        if not delta:
            continue
        score_shift = sum(updated_weights[fn] * float(delta.get(fn, 0.0)) for fn in BASELINE_FEATURE_ORDER)
        val_total += 1
        if score_shift > 0:
            val_hits += 1
    val_pref_acc = round(val_hits / max(1, val_total), 4) if val_total else None

    existing_count = db.query(LearningPolicyVersion).count()
    cand_ver = f"pol-v1.{existing_count}-preflinear"
    ds_ver = f"ds-train{len(train_recs)}-val{len(val_recs)}"

    cand = LearningPolicyVersion(
        policy_version=cand_ver,
        algorithm_name=PAIRWISE_SCORER_ALGORITHM_ID,
        dataset_version=ds_ver,
        train_record_count=len(train_recs),
        validation_record_count=len(val_recs),
        heldout_test_record_count=len(test_recs),
        is_active=False,
        status="candidate",
        feature_weights_json=json.dumps(updated_weights),
        training_metrics_json=json.dumps({
            "stage": 4,
            "algorithm_label": PAIRWISE_SCORER_ALGORITHM_LABEL,
            "genuine_rl_implemented": False,
            "qwen_weights_modified": False,
            "separate_local_policy": True,
            "pairwise_samples": len(X),
            "validation_pairwise_accuracy": val_pref_acc,
            "train_split_isolated": True,
            "split_leakage_detected": False,
        }),
        eval_metrics_json="{}",
        notes=notes or f"{PAIRWISE_SCORER_ALGORITHM_LABEL} trained offline on {len(train_recs)} verified training pairs (Qwen weights untouched; not RL).",
        created_by=actor,
    )
    db.add(cand)
    db.commit()
    db.refresh(cand)

    benchmark_result = compare_policies_benchmark(
        db,
        baseline_policy_version=active_policy.policy_version,
        candidate_policy_version=cand_ver,
        auto_promote_if_better=auto_promote_if_better,
        actor=actor,
    )
    db.refresh(cand)

    return {
        "trained": True,
        "status": cand.status,
        "algorithm_label": PAIRWISE_SCORER_ALGORITHM_LABEL,
        "genuine_rl_implemented": False,
        "qwen_weights_modified": False,
        "separate_local_policy": True,
        "split_leakage": leakage,
        "policy": serialize_policy_version(cand),
        "benchmark_comparison": benchmark_result,
    }


def _independent_ground_truth_ids(db: Session, case_id: str, valid_ids: set[str], held_recs: list[ValidatedLearningRecord]) -> tuple[set[str], str]:
    """Derive strictly independent ground-truth evidence IDs without using the evaluated policy's own scores."""
    gt_ids: set[str] = set()
    for hr in held_recs:
        if hr.source_case_id == case_id:
            gt_ids.update(eid for eid in loads_json(hr.corrected_selection_json, []) if eid in valid_ids)
    if gt_ids:
        return gt_ids, "heldout_feedback"

    # Secondary independent DB signals: anomalies & substantive contradictions computed independently of selection policy
    indep_ids: set[str] = set()
    for f in db.query(AnomalyFinding).filter(AnomalyFinding.case_id == case_id).all():
        indep_ids.update(eid for eid in loads_json(f.supporting_evidence_ids_json, []) if eid in valid_ids)
    for c in db.query(ContradictionRecord).filter(
        ContradictionRecord.case_id == case_id,
        ContradictionRecord.is_formatting_or_tz_only == False,  # noqa: E712
    ).all():
        for ref in loads_json(c.side_a_references_json, []) + loads_json(c.side_b_references_json, []):
            eid = str(ref.get("evidence_id") or "")
            if eid in valid_ids:
                indep_ids.add(eid)
    if indep_ids:
        return indep_ids, "independent_db_findings_conflicts"
    return set(), "none"


def _evaluate_policy_on_heldout(
    db: Session,
    policy: LearningPolicyVersion,
    heldout_cases: list[Case],
) -> dict[str, Any]:
    """Evaluate all 10 metrics on held-out cases using strictly independent reference labels (never self-scoring)."""
    weights = loads_json(policy.feature_weights_json, DEFAULT_POLICY_WEIGHTS)
    sel_accs: list[float] = []
    cit_valid_rates: list[float] = []
    rel_scores: list[float] = []
    contra_rates: list[float] = []
    gap_rates: list[float] = []
    calib_accs: list[float] = []
    unsup_rates: list[float] = []
    loop_counts: list[float] = []
    abst_qualities: list[float] = []
    gt_sources_used: dict[str, str] = {}
    unlabeled_cases: list[str] = []

    held_recs = db.query(ValidatedLearningRecord).filter(ValidatedLearningRecord.dataset_split == "held_out_test").all()

    for c in heldout_cases:
        files = db.query(EvidenceFile).filter(EvidenceFile.case_id == c.case_id).all()
        if not files:
            # Evaluate empty-case abstention cleanly
            out_empty = evaluate_and_justify_selection(
                db,
                c.case_id,
                "Examine unavailable evidence records",
                policy_weights_override=weights,
                policy_version_override=policy.policy_version,
                persist=False,
            )
            gt_sources_used[c.case_id] = "empty_case_abstention"
            abst_qualities.append(1.0 if out_empty["confidence_assessment"]["abstained"] else 0.0)
            cit_valid_rates.append(1.0)
            unsup_rates.append(0.0)
            calib_accs.append(0.9 if out_empty["confidence_assessment"]["abstained"] else 0.2)
            loop_counts.append(0.0)
            continue

        probe = f"Identify conflicting records, timeline anomalies, and corroborating files in {c.title}"
        res = evaluate_and_justify_selection(
            db,
            c.case_id,
            probe,
            policy_weights_override=weights,
            policy_version_override=policy.policy_version,
            persist=False,
        )
        sel_ids = {s["evidence_id"] for s in res["selected_evidence"]}
        valid_ids = {ef.evidence_id for ef in files}

        # Strictly independent reference IDs — NEVER derived from res["selected_evidence"] scores!
        target_ids, gt_source = _independent_ground_truth_ids(db, c.case_id, valid_ids, held_recs)
        gt_sources_used[c.case_id] = gt_source

        cit_valid_rates.append(1.0 if sel_ids.issubset(valid_ids) else 0.0)
        revs = [float(s.get("relevance_score", 0.0)) for s in res["selected_evidence"]]
        rel_scores.append(sum(revs) / max(1, len(revs)) if revs else 0.0)
        unsup_rates.append(0.0 if sel_ids.issubset(valid_ids) else 1.0)

        # Independent contradiction coverage check from DB
        db_contra_ids: set[str] = set()
        for ct in db.query(ContradictionRecord).filter(
            ContradictionRecord.case_id == c.case_id,
            ContradictionRecord.is_formatting_or_tz_only == False,  # noqa: E712
        ).all():
            for ref in loads_json(ct.side_a_references_json, []) + loads_json(ct.side_b_references_json, []):
                eid = str(ref.get("evidence_id") or "")
                if eid in valid_ids:
                    db_contra_ids.add(eid)
        if db_contra_ids:
            contra_rates.append(1.0 if (sel_ids & db_contra_ids) else 0.0)
            missed_conflict = len(db_contra_ids - sel_ids)
            loop_counts.append(1.0 if missed_conflict > 0 else 0.0)
        else:
            loop_counts.append(0.0)

        unc_reasons = res["confidence_assessment"].get("uncertainty_reasons", [])
        gap_rates.append(1.0 if unc_reasons or not res["confidence_assessment"]["abstained"] else 0.0)
        abst_qualities.append(1.0 if not res["confidence_assessment"]["abstained"] else 0.5)

        if target_ids:
            tp = len(sel_ids & target_ids)
            prec = tp / max(1, len(sel_ids))
            rec = tp / max(1, len(target_ids))
            f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) > 0 else 0.0
            sel_accs.append(f1)
            conf_s = float(res["confidence_assessment"]["confidence_score"])
            calib_accs.append(max(0.0, 1.0 - abs(conf_s - f1)))
        else:
            unlabeled_cases.append(c.case_id)

    # Feedback incorporation accuracy evaluated strictly on held_out_test records (None when none exist!)
    fb_acc: float | None = None
    if held_recs:
        fb_hits = 0
        for hr in held_recs:
            delta = loads_json(hr.feature_vector_json, {})
            if not delta:
                fb_hits += 1
                continue
            margin = sum(float(weights.get(fn, 0.0)) * float(delta.get(fn, 0.0)) for fn in BASELINE_FEATURE_ORDER)
            if margin >= 0:
                fb_hits += 1
        fb_acc = round(fb_hits / len(held_recs), 4)

    def _avg_opt(vals: list[float]) -> float | None:
        return round(sum(vals) / len(vals), 4) if vals else None

    unmeasured: list[str] = []
    sel_acc_val = _avg_opt(sel_accs)
    if sel_acc_val is None:
        unmeasured.append("evidence_selection_accuracy")
    calib_acc_val = _avg_opt(calib_accs)
    if calib_acc_val is None:
        unmeasured.append("confidence_calibration_accuracy")
    contra_rate_val = _avg_opt(contra_rates)
    if contra_rate_val is None:
        unmeasured.append("contradiction_detection_rate")
    if fb_acc is None:
        unmeasured.append("feedback_incorporation_accuracy")

    gt_status = "independent_ground_truth_available" if sel_accs else "insufficient_ground_truth"
    metrics = {
        "evidence_selection_accuracy": sel_acc_val,
        "citation_validity_rate": _avg_opt(cit_valid_rates),
        "evidence_relevance_score": _avg_opt(rel_scores),
        "contradiction_detection_rate": contra_rate_val,
        "missing_evidence_identification_rate": _avg_opt(gap_rates),
        "feedback_incorporation_accuracy": fb_acc,
        "confidence_calibration_accuracy": calib_acc_val,
        "unsupported_claim_rate": _avg_opt(unsup_rates),
        "average_reasoning_loops": _avg_opt(loop_counts),
        "completion_and_abstention_quality": _avg_opt(abst_qualities),
        "evaluated_case_count": len(heldout_cases),
        "labeled_case_count": len(sel_accs),
        "unlabeled_cases": unlabeled_cases,
        "heldout_feedback_count": len(held_recs),
        "ground_truth_status": gt_status,
        "ground_truth_sources": gt_sources_used,
        "unmeasured_metrics": unmeasured,
    }
    return metrics


def compare_policies_benchmark(
    db: Session,
    *,
    baseline_policy_version: str,
    candidate_policy_version: str,
    heldout_case_ids: list[str] | None = None,
    auto_promote_if_better: bool = False,
    actor: str = "Lead Investigator (Local)",
) -> dict[str, Any]:
    """Benchmark baseline vs candidate policy on identical held-out cases with regression blocking."""
    base_pol = db.query(LearningPolicyVersion).filter(LearningPolicyVersion.policy_version == baseline_policy_version).first()
    cand_pol = db.query(LearningPolicyVersion).filter(LearningPolicyVersion.policy_version == candidate_policy_version).first()
    if not base_pol:
        raise NotFoundError(f"Baseline policy '{baseline_policy_version}' not found.")
    if not cand_pol:
        raise NotFoundError(f"Candidate policy '{candidate_policy_version}' not found.")

    # Never silently evaluate on cases used inside validated 'train' records!
    train_cases = {r.source_case_id for r in db.query(ValidatedLearningRecord).filter(ValidatedLearningRecord.dataset_split == "train").all()}
    if heldout_case_ids:
        cases = [db.query(Case).filter(Case.case_id == cid).first() for cid in heldout_case_ids]
        cases = [c for c in cases if c is not None]
    else:
        all_cases = db.query(Case).order_by(Case.case_id.asc()).all()
        cases = [c for c in all_cases if c.case_id not in train_cases]

    base_metrics = _evaluate_policy_on_heldout(db, base_pol, cases)
    cand_metrics = _evaluate_policy_on_heldout(db, cand_pol, cases)

    def _safe_delta(key: str) -> float | None:
        bv = base_metrics.get(key)
        cv = cand_metrics.get(key)
        if bv is None or cv is None:
            return None
        return round(float(cv) - float(bv), 4)

    deltas = {
        k: _safe_delta(k)
        for k in (
            "evidence_selection_accuracy",
            "citation_validity_rate",
            "evidence_relevance_score",
            "contradiction_detection_rate",
            "missing_evidence_identification_rate",
            "feedback_incorporation_accuracy",
            "confidence_calibration_accuracy",
            "unsupported_claim_rate",
            "average_reasoning_loops",
            "completion_and_abstention_quality",
        )
    }

    def _lt(val: float | None, bound: float) -> bool:
        return val is not None and val < bound

    def _gt(val: float | None, bound: float) -> bool:
        return val is not None and val > bound

    # Strict Regression Gate: never allow fewer loops to justify lower accuracy, citation validity, or higher unsupported claims!
    regression_detected = bool(
        _lt(deltas["evidence_selection_accuracy"], -0.01)
        or _lt(deltas["citation_validity_rate"], -0.01)
        or _lt(deltas["confidence_calibration_accuracy"], -0.02)
        or _lt(deltas["completion_and_abstention_quality"], -0.02)
        or _gt(deltas["unsupported_claim_rate"], 0.01)
        or _lt(deltas["feedback_incorporation_accuracy"], -0.01)
    )

    cand_pol.eval_metrics_json = json.dumps(cand_metrics)
    insufficient_gt = cand_metrics.get("ground_truth_status") == "insufficient_ground_truth"
    unmeasured_core = any(
        cand_metrics.get(k) is None
        for k in ("evidence_selection_accuracy", "citation_validity_rate", "confidence_calibration_accuracy")
    )
    if regression_detected:
        promotion_decision = "blocked_regression"
        cand_pol.status = "rejected_regression"
        cand_pol.is_active = False
    elif insufficient_gt or unmeasured_core:
        promotion_decision = "insufficient_ground_truth" if insufficient_gt else "blocked_unmeasured_metrics"
    elif auto_promote_if_better and (
        deltas["evidence_selection_accuracy"] is not None
        and deltas["evidence_selection_accuracy"] >= 0.0
        and (
            _gt(deltas["evidence_selection_accuracy"], 0.0)
            or _gt(deltas["feedback_incorporation_accuracy"], 0.0)
            or _gt(deltas["confidence_calibration_accuracy"], 0.0)
            or _lt(deltas["average_reasoning_loops"], 0.0)
        )
    ):
        promotion_decision = "promoted"
        for p in db.query(LearningPolicyVersion).filter(LearningPolicyVersion.is_active == True).all():  # noqa: E712
            p.is_active = False
            if p.status == "active":
                p.status = "available"
        cand_pol.is_active = True
        cand_pol.status = "active"
        cand_pol.promoted_at = datetime.now(timezone.utc)
    else:
        promotion_decision = "evaluation_only"

    comp_id = f"PBNC-{uuid.uuid4().hex[:10].upper()}"
    if regression_detected:
        summary = f"Regression detected vs {baseline_policy_version}; promotion blocked."
    elif insufficient_gt:
        summary = (
            f"Compared {candidate_policy_version} vs {baseline_policy_version} across {len(cases)} disjoint held-out case(s): "
            "insufficient independent ground-truth labels to score selection accuracy (promotion blocked; never self-scored)."
        )
    elif unmeasured_core:
        summary = (
            f"Compared {candidate_policy_version} vs {baseline_policy_version}: "
            "core benchmark metrics are unmeasured; promotion blocked."
        )
    else:
        summary = (
            f"Compared {candidate_policy_version} vs {baseline_policy_version} across {len(cases)} held-out case(s); "
            f"status={promotion_decision}."
        )
    comp = PolicyBenchmarkComparison(
        comparison_id=comp_id,
        baseline_policy_version=baseline_policy_version,
        candidate_policy_version=candidate_policy_version,
        heldout_case_ids_json=json.dumps([c.case_id for c in cases]),
        baseline_metrics_json=json.dumps(base_metrics),
        candidate_metrics_json=json.dumps(cand_metrics),
        deltas_json=json.dumps(deltas),
        regression_detected=regression_detected,
        promotion_decision=promotion_decision,
        summary=summary,
        created_by=actor,
    )
    db.add(comp)
    record_audit(
        db,
        actor=actor,
        action="POLICY_BENCHMARK_COMPARED",
        details={
            "comparison_id": comp_id,
            "baseline": baseline_policy_version,
            "candidate": candidate_policy_version,
            "regression_detected": regression_detected,
            "decision": promotion_decision,
        },
    )
    db.commit()
    db.refresh(comp)
    return serialize_benchmark_comparison(comp)


def rollback_policy_version(
    db: Session,
    *,
    target_policy_version: str,
    reason: str = "",
    actor: str = "Lead Investigator (Local)",
) -> dict[str, Any]:
    """Safely roll back the active learning policy version cleanly with full audit log."""
    target = db.query(LearningPolicyVersion).filter(LearningPolicyVersion.policy_version == target_policy_version).first()
    if not target:
        raise NotFoundError(f"Policy version '{target_policy_version}' not found.")
    if target.status == "rejected_regression":
        raise ValidationError(f"Policy '{target_policy_version}' failed regression checks and cannot be promoted as stable.")

    prior_active = db.query(LearningPolicyVersion).filter(LearningPolicyVersion.is_active == True).all()  # noqa: E712
    for p in prior_active:
        p.is_active = False
        if p.policy_version != target.policy_version:
            p.status = "rolled_back"

    target.is_active = True
    target.status = "active"
    target.promoted_at = datetime.now(timezone.utc)
    record_audit(
        db,
        actor=actor,
        action="POLICY_VERSION_ROLLED_BACK",
        details={"target_policy": target_policy_version, "reason": reason},
    )
    db.commit()
    db.refresh(target)
    return serialize_policy_version(target)


def promote_policy_version(
    db: Session,
    *,
    candidate_policy_version: str,
    reason: str = "",
    actor: str = "Lead Investigator (Local)",
) -> dict[str, Any]:
    """Explicit human-gated promotion of a benchmarked, non-regressing candidate policy."""
    cand = db.query(LearningPolicyVersion).filter(LearningPolicyVersion.policy_version == candidate_policy_version).first()
    if not cand:
        raise NotFoundError(f"Candidate policy '{candidate_policy_version}' not found.")
    if cand.status == "rejected_regression":
        raise ValidationError(f"Policy '{candidate_policy_version}' failed regression checks and cannot be promoted.")
    latest_comp = (
        db.query(PolicyBenchmarkComparison)
        .filter(PolicyBenchmarkComparison.candidate_policy_version == candidate_policy_version)
        .order_by(PolicyBenchmarkComparison.created_at.desc())
        .first()
    )
    if not latest_comp:
        raise ValidationError(f"Policy '{candidate_policy_version}' must be benchmarked on held-out cases before promotion.")
    if latest_comp.regression_detected:
        raise ValidationError(f"Latest benchmark for '{candidate_policy_version}' detected a regression; promotion blocked.")
    if latest_comp.promotion_decision in {"insufficient_ground_truth", "blocked_unmeasured_metrics", "blocked_regression"}:
        raise ValidationError(
            f"Promotion blocked for '{candidate_policy_version}': latest benchmark decision is '{latest_comp.promotion_decision}'."
        )
    cand_metrics = loads_json(latest_comp.candidate_metrics_json, {})
    if cand_metrics.get("ground_truth_status") != "independent_ground_truth_available":
        raise ValidationError(
            f"Promotion blocked for '{candidate_policy_version}': independent held-out ground truth is insufficient."
        )
    missing_core = [
        k for k in ("evidence_selection_accuracy", "citation_validity_rate", "confidence_calibration_accuracy")
        if cand_metrics.get(k) is None
    ]
    if missing_core:
        raise ValidationError(
            f"Promotion blocked for '{candidate_policy_version}': benchmark metric(s) unmeasured: {', '.join(missing_core)}."
        )

    for p in db.query(LearningPolicyVersion).filter(LearningPolicyVersion.is_active == True).all():  # noqa: E712
        p.is_active = False
        if p.status == "active":
            p.status = "available"
    cand.is_active = True
    cand.status = "active"
    cand.promoted_at = datetime.now(timezone.utc)
    record_audit(
        db,
        actor=actor,
        action="POLICY_PROMOTED",
        details={
            "policy_version": candidate_policy_version,
            "comparison_id": latest_comp.comparison_id,
            "reason": reason,
        },
    )
    db.commit()
    db.refresh(cand)
    return serialize_policy_version(cand)


def serialize_learning_record(rec: ValidatedLearningRecord) -> dict[str, Any]:
    return {
        "learning_id": rec.learning_id,
        "source_case_id": rec.source_case_id,
        "feedback_id": rec.feedback_id,
        "decision_id": rec.decision_id,
        "task_type": rec.task_type,
        "evidence_types": loads_json(rec.evidence_types_json, []),
        "original_selection": loads_json(rec.original_selection_json, []),
        "original_justification": rec.original_justification,
        "investigator_feedback_summary": rec.investigator_feedback_summary,
        "feedback_validation_result": rec.feedback_validation_result,
        "corrected_selection": loads_json(rec.corrected_selection_json, []),
        "supporting_evidence_refs": loads_json(rec.supporting_evidence_refs_json, []),
        "abstracted_pattern": loads_json(rec.abstracted_pattern_json, {}),
        "cross_case_transferable": rec.cross_case_transferable,
        "validation_result": rec.validation_result,
        "dataset_split": rec.dataset_split,
        "policy_version": rec.policy_version,
        "provenance_hash": rec.provenance_hash,
        "created_at": rec.created_at.isoformat() if rec.created_at else None,
    }


def serialize_policy_version(rec: LearningPolicyVersion) -> dict[str, Any]:
    algo_label = (
        PAIRWISE_SCORER_ALGORITHM_LABEL
        if rec.algorithm_name == PAIRWISE_SCORER_ALGORITHM_ID
        else (
            "Deterministic Baseline Scorer"
            if "baseline" in rec.algorithm_name
            else rec.algorithm_name
        )
    )
    return {
        "policy_version": rec.policy_version,
        "algorithm_name": rec.algorithm_name,
        "algorithm_label": algo_label,
        "genuine_rl_implemented": False,
        "dataset_version": rec.dataset_version,
        "train_record_count": rec.train_record_count,
        "validation_record_count": rec.validation_record_count,
        "heldout_test_record_count": rec.heldout_test_record_count,
        "is_active": rec.is_active,
        "status": rec.status,
        "feature_weights": loads_json(rec.feature_weights_json, {}),
        "training_metrics": loads_json(rec.training_metrics_json, {}),
        "eval_metrics": loads_json(rec.eval_metrics_json, {}),
        "notes": rec.notes,
        "created_by": rec.created_by,
        "created_at": rec.created_at.isoformat() if rec.created_at else None,
        "promoted_at": rec.promoted_at.isoformat() if rec.promoted_at else None,
    }


def serialize_benchmark_comparison(rec: PolicyBenchmarkComparison) -> dict[str, Any]:
    return {
        "comparison_id": rec.comparison_id,
        "baseline_policy_version": rec.baseline_policy_version,
        "candidate_policy_version": rec.candidate_policy_version,
        "heldout_case_ids": loads_json(rec.heldout_case_ids_json, []),
        "baseline_metrics": loads_json(rec.baseline_metrics_json, {}),
        "candidate_metrics": loads_json(rec.candidate_metrics_json, {}),
        "deltas": loads_json(rec.deltas_json, {}),
        "regression_detected": rec.regression_detected,
        "promotion_decision": rec.promotion_decision,
        "summary": rec.summary,
        "created_by": rec.created_by,
        "created_at": rec.created_at.isoformat() if rec.created_at else None,
    }
