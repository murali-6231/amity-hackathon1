"""Module C: Defensible 7-Dimension Feedback Validation Gateway."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from ...models import Case, ContradictionRecord, Entity, EvidenceFile, InvestigationEvent
from .common import extract_structured_signals, parse_iso_dt


TIMELINE_SOFT_DRIFT_HOURS = 48
TIMELINE_HARD_MISMATCH_DAYS = 30


PROOF_CORRECTION_CATEGORIES = {
    "selection_error",
    "missed_evidence",
    "overlooked_proof",
    "reasoning_error",
    "alternative_interpretation",
    "missing_evidence",
    "report_correction",
    "general",
}


def validate_feedback_against_case(
    db: Session,
    *,
    feedback_text: str,
    feedback_category: str,
    target_case_id: str | None,
    ui_case_id: str | None,
    explicit_case_id: str | None,
    referenced_evidence: list[dict[str, Any]],
    expected_selected_evidence_ids: list[str],
    context_state: str,
    context_conflict_detected: bool = False,
    allowed_case_ids: list[str] | None = None,
) -> dict[str, Any]:
    """
    Validate investigator feedback across all 7 dimensions A..G before any correction or learning occurs.
    Never treats investigator authority alone as proof.
    Supports scoped multi-case validation via allowed_case_ids without bypassing proof checks.
    """
    signals = extract_structured_signals(feedback_text)
    attached_ids = [str(r.get("evidence_id") or "").upper() for r in referenced_evidence if r.get("evidence_id")]
    expected_ids = [str(e).upper() for e in expected_selected_evidence_ids if e]
    all_ev_refs = list(dict.fromkeys(signals["evidence_ids"] + attached_ids + expected_ids))

    # Scoped case lookup (avoids full-table dump across unrelated cases)
    scope_case_ids_req = list(dict.fromkeys(cid for cid in (allowed_case_ids or []) if cid))
    case_lookup_keys = set(k.upper() for k in signals["case_ids"])
    if target_case_id:
        case_lookup_keys.add(target_case_id.upper())
    if explicit_case_id:
        case_lookup_keys.add(explicit_case_id.upper())
    for cid in scope_case_ids_req:
        case_lookup_keys.add(cid.upper())

    matched_cases_rows = (
        db.query(Case).filter(func.upper(Case.case_id).in_(list(case_lookup_keys))).all()
        if case_lookup_keys
        else []
    )
    all_cases = {c.case_id.upper(): c for c in matched_cases_rows}
    target_case = all_cases.get((target_case_id or "").upper()) if target_case_id else None

    if scope_case_ids_req:
        scoped_cases = [all_cases[cid.upper()] for cid in scope_case_ids_req if cid.upper() in all_cases]
    elif target_case is not None:
        scoped_cases = [target_case]
    else:
        scoped_cases = []
    scoped_case_id_set = {c.case_id.upper() for c in scoped_cases}
    scoped_case_ids_exact = [c.case_id for c in scoped_cases]

    # --- A. CASE IDENTITY VALIDATION ---
    case_identity_issues: list[str] = []
    explicit_text_cases = [c for c in signals["case_ids"] if c in all_cases]
    submitted_explicit = explicit_case_id.upper() if explicit_case_id else None

    if not scoped_cases:
        case_identity_issues.append("Target case is ambiguous or unresolved.")
    else:
        for sc in scoped_cases:
            if sc.status != "active":
                case_identity_issues.append(
                    f"Case '{sc.case_id}' has status '{sc.status}' (not active); cannot silently mutate closed case policy."
                )
        if not scope_case_ids_req and target_case is not None:
            if submitted_explicit and submitted_explicit != target_case.case_id.upper():
                case_identity_issues.append(
                    f"Explicit case '{submitted_explicit}' does not match target context '{target_case.case_id}'."
                )
            for tc in explicit_text_cases:
                if tc != target_case.case_id.upper():
                    case_identity_issues.append(
                        f"Feedback references another case '{tc}' while active target is '{target_case.case_id}'."
                    )
        else:
            for tc in explicit_text_cases:
                if tc not in scoped_case_id_set:
                    case_identity_issues.append(
                        f"Feedback references unselected case '{tc}' outside confirmed multi-case scope."
                    )

    case_identity_ok = bool(scoped_cases) and not case_identity_issues

    # --- B. EVIDENCE REFERENCE VALIDATION (scoped SQL query) ---
    ref_ev_rows = (
        db.query(EvidenceFile).filter(func.upper(EvidenceFile.evidence_id).in_(all_ev_refs)).all()
        if all_ev_refs
        else []
    )
    ev_db = {ef.evidence_id.upper(): ef for ef in ref_ev_rows}
    valid_in_target: list[dict[str, Any]] = []
    wrong_case_refs: list[dict[str, Any]] = []
    invalid_missing_refs: list[str] = []
    unverified_integrity_refs: list[str] = []
    source_loc_mismatches: list[str] = []

    target_events = (
        db.query(InvestigationEvent).filter(InvestigationEvent.case_id.in_(scoped_case_ids_exact)).all()
        if scoped_case_ids_exact
        else []
    )
    target_locs_by_evd: dict[str, set[str]] = {}
    for ev in target_events:
        if ev.source_location:
            target_locs_by_evd.setdefault(ev.source_evidence_id.upper(), set()).add(ev.source_location.lower())

    for eid in all_ev_refs:
        ef = ev_db.get(eid)
        if not ef:
            invalid_missing_refs.append(eid)
            continue
        if scoped_case_id_set and ef.case_id.upper() not in scoped_case_id_set:
            wrong_case_refs.append({"evidence_id": ef.evidence_id, "belongs_to_case": ef.case_id})
            continue
        integrity_ok = bool(ef.pre_hash_verified and ef.post_hash_verified)
        if not integrity_ok:
            unverified_integrity_refs.append(ef.evidence_id)
        valid_in_target.append({
            "evidence_id": ef.evidence_id,
            "case_id": ef.case_id,
            "filename": ef.original_filename,
            "status": ef.status,
            "integrity_verified": integrity_ok,
        })

    for ref in referenced_evidence:
        eid = str(ref.get("evidence_id") or "").upper()
        loc = str(ref.get("source_location") or "").strip().lower()
        if eid in target_locs_by_evd and loc:
            known_locs = target_locs_by_evd[eid]
            if loc not in known_locs and loc not in {"extracted_text", "file_metadata", "summary", "document"}:
                if not any(loc in kl or kl in loc for kl in known_locs):
                    source_loc_mismatches.append(f"{eid}:{loc}")

    # --- C. ENTITY RELEVANCE VALIDATION (scoped SQL query) ---
    target_entities = (
        db.query(Entity).filter(Entity.case_id.in_(scoped_case_ids_exact)).all()
        if scoped_case_ids_exact
        else []
    )
    target_ent_vals = (
        {ent.normalized_value.lower() for ent in target_entities}
        | {ent.display_label.lower() for ent in target_entities}
    )

    candidate_terms = list(
        dict.fromkeys(signals["phones"] + signals["ips"] + signals["emails"] + signals["plates"] + signals["tokens"])
    )
    candidate_terms_lower = [t.lower() for t in candidate_terms if len(t) >= 4]
    other_ent_cases: dict[str, set[str]] = {}
    if candidate_terms_lower:
        other_q = db.query(Entity.case_id, Entity.normalized_value, Entity.display_label).filter(
            or_(
                func.lower(Entity.normalized_value).in_(candidate_terms_lower),
                func.lower(Entity.display_label).in_(candidate_terms_lower),
            )
        )
        if scoped_case_ids_exact:
            other_q = other_q.filter(~Entity.case_id.in_(scoped_case_ids_exact))
        for row_cid, row_norm, row_label in other_q.all():
            for key in ((row_norm or "").lower(), (row_label or "").lower()):
                if len(key) >= 4:
                    other_ent_cases.setdefault(key, set()).add(row_cid)

    matched_target_entities: list[str] = []
    foreign_only_entities: list[dict[str, Any]] = []
    for term in candidate_terms:
        tl = term.lower()
        if any(tl in tv or tv in tl for tv in target_ent_vals if len(tv) >= 4):
            matched_target_entities.append(term)
        elif tl in other_ent_cases:
            foreign_only_entities.append({"term": term, "other_cases": sorted(other_ent_cases[tl])})

    # --- D. TIMELINE VALIDATION (±48h soft drift warning, ±30d hard mismatch flag; never auto-rejects evidence) ---
    timeline_warnings: list[str] = []
    timeline_issues: list[str] = []
    parsed_dts = [parse_iso_dt(ts) for ts in signals["timestamps"]]
    parsed_dts = [dt for dt in parsed_dts if dt is not None]
    case_dts = [parse_iso_dt(ev.timestamp_normalized or ev.timestamp_original) for ev in target_events if not ev.is_missing_timestamp]
    case_dts = [dt for dt in case_dts if dt is not None]
    tz_unknown_count = sum(1 for ev in target_events if ev.timezone_info == "UNKNOWN")
    missing_ts_count = sum(1 for ev in target_events if ev.is_missing_timestamp)
    scope_label = ", ".join(scoped_case_ids_exact) if scoped_case_ids_exact else (target_case.case_id if target_case else "scope")

    if parsed_dts and case_dts:
        min_case, max_case = min(case_dts), max(case_dts)
        for dt in parsed_dts:
            if dt < (min_case - timedelta(days=TIMELINE_HARD_MISMATCH_DAYS)) or dt > (max_case + timedelta(days=TIMELINE_HARD_MISMATCH_DAYS)):
                timeline_issues.append(
                    f"Referenced timestamp {dt.isoformat()} falls more than {TIMELINE_HARD_MISMATCH_DAYS} days outside "
                    f"{scope_label} activity window ({min_case.date().isoformat()} to {max_case.date().isoformat()}). "
                    "Flagged for investigator review (evidence is not automatically invalidated)."
                )
            elif dt < (min_case - timedelta(hours=TIMELINE_SOFT_DRIFT_HOURS)) or dt > (max_case + timedelta(hours=TIMELINE_SOFT_DRIFT_HOURS)):
                timeline_warnings.append(
                    f"Soft timeline drift warning: timestamp {dt.isoformat()} is more than {TIMELINE_SOFT_DRIFT_HOURS}h "
                    f"outside {scope_label} activity window ({min_case.isoformat()} to {max_case.isoformat()}); "
                    "verify timezone offsets and device clock drift."
                )

    # --- E. CLAIM AND PROOF VALIDATION ---
    target_files = (
        db.query(EvidenceFile).filter(EvidenceFile.case_id.in_(scoped_case_ids_exact)).all()
        if scoped_case_ids_exact
        else []
    )
    target_contradictions = (
        db.query(ContradictionRecord).filter(ContradictionRecord.case_id.in_(scoped_case_ids_exact)).all()
        if scoped_case_ids_exact
        else []
    )

    lexical_file_hits = 0
    for ef in target_files:
        blob = f"{ef.original_filename} {ef.plain_summary} {(ef.extracted_text or '')[:12000]}".lower()
        if any(tok in blob for tok in signals["tokens"]):
            lexical_file_hits += 1

    authority_only_claim = any(
        phrase in feedback_text.lower()
        for phrase in ("trust me", "i am lead", "override without", "ignore evidence", "because i say so")
    )
    has_supporting_proof = bool(
        valid_in_target
        or matched_target_entities
        or lexical_file_hits > 0
        or (target_contradictions and any(k in feedback_text.lower() for k in ("contradict", "conflict")))
    )
    claim_supported = bool(
        (valid_in_target or (matched_target_entities and lexical_file_hits > 0) or lexical_file_hits >= 1)
        and not authority_only_claim
    )

    # --- F. CROSS-CASE CONTAMINATION DETECTION ---
    contamination_reasons: list[str] = []
    if wrong_case_refs:
        contamination_reasons.append(
            "Cross-case evidence ID reference(s): " + ", ".join(f"{r['evidence_id']}->{r['belongs_to_case']}" for r in wrong_case_refs)
        )
    if explicit_text_cases and scoped_case_id_set and any(tc not in scoped_case_id_set for tc in explicit_text_cases):
        contamination_reasons.append("Text explicitly names an investigation case outside the active scope.")
    if foreign_only_entities and not matched_target_entities and not valid_in_target:
        contamination_reasons.append(
            "Entity identifiers match another investigation only: " + ", ".join(f"{e['term']}->{e['other_cases']}" for e in foreign_only_entities[:3])
        )
    if context_conflict_detected or context_state == "CONTEXT_CONFLICT":
        contamination_reasons.append("Progressive case context engine detected a switch or conflict against prior established context.")

    # --- G. FEEDBACK COMPLETENESS ---
    completeness_gaps: list[str] = []
    if len(signals["tokens"]) < 3 and not all_ev_refs:
        completeness_gaps.append("Feedback is too brief or generic; describe what evidence or reasoning needs correction.")
    if feedback_category in {"missed_evidence", "overlooked_proof", "selection_error"} and not all_ev_refs and not matched_target_entities and lexical_file_hits == 0:
        completeness_gaps.append("Cite at least one evidence ID, filename, entity, or concrete record reference supporting your correction.")

    # --- OUTCOME DETERMINATION ---
    non_active_cases = [sc for sc in scoped_cases if sc.status != "active"]
    clarification_questions: list[str] = []
    if contamination_reasons or context_state == "QUARANTINED":
        outcome = "QUARANTINED_FOR_REVIEW"
        status = "quarantined_for_review"
        clarification_questions.append("Possible cross-case contamination or context switch detected. Confirm whether to switch cases, open a new context, or keep quarantined.")
    elif non_active_cases:
        outcome = "QUARANTINED_FOR_REVIEW"
        status = "quarantined_for_review"
        names = ", ".join(f"{sc.case_id} ({sc.status})" for sc in non_active_cases)
        clarification_questions.append(f"Case(s) {names} are not active. Closed cases require authorised human review before accepting updates.")
    elif invalid_missing_refs and not valid_in_target:
        outcome = "REJECTED"
        status = "rejected_unrelated"
        clarification_questions.append(f"Referenced evidence ID(s) do not exist in CASEWEAVE: {', '.join(invalid_missing_refs)}.")
    elif invalid_missing_refs:
        outcome = "NEEDS_CLARIFICATION"
        status = "awaiting_clarification"
        clarification_questions.append(f"Some referenced evidence ID(s) do not exist in CASEWEAVE: {', '.join(invalid_missing_refs)}. Remove or correct invalid references before incorporation.")
    elif context_state in {"AMBIGUOUS", "PROVISIONALLY_IDENTIFIED"} and len(signals["evidence_ids"]) == 0 and not explicit_case_id:
        outcome = "NEEDS_CLARIFICATION"
        status = "awaiting_clarification"
        clarification_questions.append("Feedback is compatible with multiple active cases; please confirm intended case or provide case-specific evidence references.")
    elif completeness_gaps or timeline_issues or source_loc_mismatches or authority_only_claim or (not claim_supported and not valid_in_target):
        # Hard timeline mismatches flag for human review rather than silently invalidating evidence.
        outcome = "NEEDS_CLARIFICATION"
        status = "awaiting_clarification"
        clarification_questions.extend(completeness_gaps)
        clarification_questions.extend(timeline_issues)
        if authority_only_claim or not claim_supported:
            clarification_questions.append("Correction cannot be accepted solely on assertion; attach supporting case evidence IDs or corroborating record proof.")
        if source_loc_mismatches:
            clarification_questions.append(f"Source location reference(s) could not be verified: {', '.join(source_loc_mismatches)}.")
    else:
        outcome = "ACCEPTED"
        status = "accepted"
        clarification_questions.extend(timeline_warnings)

    contamination_clean = len(contamination_reasons) == 0
    return {
        "outcome": outcome,
        "status": status,
        "target_case_id": target_case.case_id if target_case else (scoped_case_ids_exact[0] if len(scoped_case_ids_exact) == 1 else None),
        "scoped_case_ids": scoped_case_ids_exact,
        "dimensions": {
            "A_case_identity": {
                "passed": case_identity_ok,
                "active_ui_case": ui_case_id,
                "resolved_case": target_case.case_id if target_case else (",".join(scoped_case_ids_exact) if scoped_case_ids_exact else None),
                "scoped_case_ids": scoped_case_ids_exact,
                "issues": case_identity_issues,
            },
            "B_evidence_references": {
                "passed": len(invalid_missing_refs) == 0 and len(wrong_case_refs) == 0 and len(source_loc_mismatches) == 0,
                "valid_in_target": valid_in_target,
                "invalid_or_missing_ids": invalid_missing_refs,
                "wrong_case_refs": wrong_case_refs,
                "unverified_integrity_ids": unverified_integrity_refs,
                "source_location_mismatches": source_loc_mismatches,
            },
            "C_entity_relevance": {
                "passed": len(matched_target_entities) > 0 or len(valid_in_target) > 0,
                "matched_target_entities": matched_target_entities,
                "foreign_only_entities": foreign_only_entities,
            },
            "D_timeline_validation": {
                "passed": len(timeline_issues) == 0,
                "timezone_drift_warning": len(timeline_warnings) > 0,
                "drift_warnings": timeline_warnings,
                "soft_drift_hours": TIMELINE_SOFT_DRIFT_HOURS,
                "hard_mismatch_days": TIMELINE_HARD_MISMATCH_DAYS,
                "referenced_timestamps": signals["timestamps"],
                "case_unknown_tz_events": tz_unknown_count,
                "case_missing_ts_events": missing_ts_count,
                "reliability_note": (
                    "Timeline checks account for timezone offsets and device clock drift; "
                    "mismatches flag investigator review and never automatically invalidate evidence."
                ),
                "issues": timeline_issues,
            },
            "E_claim_and_proof": {
                "passed": claim_supported and not authority_only_claim,
                "category": feedback_category,
                "has_supporting_proof": has_supporting_proof,
                "authority_only_rejected": authority_only_claim,
                "lexical_file_hits": lexical_file_hits,
            },
            "F_cross_case_contamination": {
                "clean": contamination_clean,
                "passed": contamination_clean,
                "reasons": contamination_reasons,
            },
            "G_feedback_completeness": {
                "passed": len(completeness_gaps) == 0,
                "gaps": completeness_gaps,
            },
        },
        "clarification_questions": clarification_questions,
        "extracted_signals": signals,
    }
