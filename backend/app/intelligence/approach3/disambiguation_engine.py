"""Module D: Progressive Case Disambiguation & Context Isolation Engine."""

from __future__ import annotations

import json
import re
import uuid
from datetime import datetime, timezone
from typing import Any

from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS, TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
from sqlalchemy.orm import Session

from ...core.audit import record_audit
from ...core.errors import NotFoundError, ValidationError
from ...models import (
    Case,
    Entity,
    EvidenceFile,
    EvidenceSelectionDecision,
    FeedbackContextSession,
    InvestigationEvent,
    InvestigatorFeedbackEntry,
)
from .common import (
    append_feedback_status_event,
    case_corpus_summary,
    extract_structured_signals,
    loads_json,
    parse_iso_dt,
)
from .feedback_gateway import validate_feedback_against_case


GENERIC_DISAMBIGUATION_WORDS: set[str] = {
    "routine", "normal", "standard", "regular", "pending", "review", "check", "note", "notes",
    "shift", "night", "morning", "evening", "afternoon", "entry", "record", "records", "file",
    "files", "data", "info", "detail", "details", "report", "system", "local", "remote", "active",
    "closed", "open", "status", "update", "message", "email", "call", "log", "logs", "access",
    "user", "admin", "staff", "clerk", "desk", "team", "office", "branch", "general", "other",
    "attached", "later", "please", "thank", "thanks", "verify", "confirm", "about", "transaction",
    "payment", "account", "serial", "device", "reader", "source", "target", "event", "events",
    "audit", "alert", "error", "warning", "issue", "found", "valid", "invalid", "unknown",
    "missing", "summary", "sample", "manual", "daily", "weekly", "monthly", "annual", "internal",
    "external", "private", "public", "primary", "secondary", "case", "evidence", "investigation",
    "item", "items", "copy", "time", "date", "week", "month", "year",
}


def _score_cases_for_entry(
    db: Session,
    *,
    feedback_text: str,
    explicit_case_id: str | None,
    referenced_evidence: list[dict[str, Any]],
    expected_selected_evidence_ids: list[str],
) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    """Compute hierarchical evidentiary support C_step(case) across all cases in the DB."""
    cases = db.query(Case).order_by(Case.created_at.asc()).all()
    if not cases:
        return {}, extract_structured_signals(feedback_text)

    signals = extract_structured_signals(feedback_text)
    attached_ids = [str(r.get("evidence_id") or "").upper() for r in referenced_evidence if r.get("evidence_id")]
    expected_ids = [str(e).upper() for e in expected_selected_evidence_ids if e]
    all_ev_refs = list(dict.fromkeys(signals["evidence_ids"] + attached_ids + expected_ids))

    ev_by_id = {ef.evidence_id.upper(): ef for ef in db.query(EvidenceFile).all()}
    corpora: dict[str, dict[str, Any]] = {c.case_id: case_corpus_summary(db, c) for c in cases}

    # Global map of normalized entity identifiers -> set of case_ids so we distinguish unique vs shared entities
    ent_cases_map: dict[str, set[str]] = {}
    case_ent_keys_by_cid: dict[str, set[str]] = {}
    for cid, info in corpora.items():
        c_keys: set[str] = set()
        for ent in info["entities"]:
            for key in (ent.normalized_value.lower(), ent.display_label.lower()):
                if len(key) >= 4:
                    ent_cases_map.setdefault(key, set()).add(cid)
                    c_keys.add(key)
        case_ent_keys_by_cid[cid] = c_keys

    # Pairwise TF-IDF over case corpora (bounded <= 1.0 weak semantic weight, excluding generic filler words)
    case_ids_ordered = [c.case_id for c in cases]
    tfidf_scores = {cid: 0.0 for cid in case_ids_ordered}
    try:
        docs = [corpora[cid]["corpus_text"] or cases[idx].title for idx, cid in enumerate(case_ids_ordered)]
        combined_stops = sorted(set(ENGLISH_STOP_WORDS) | GENERIC_DISAMBIGUATION_WORDS)
        vec = TfidfVectorizer(stop_words=combined_stops)
        mat = vec.fit_transform(docs + [feedback_text])
        sims = cosine_similarity(mat[-1], mat[:-1]).flatten()
        for idx, cid in enumerate(case_ids_ordered):
            tfidf_scores[cid] = round(max(0.0, float(sims[idx])), 4)
    except Exception:
        pass

    feedback_lower = feedback_text.lower()
    feedback_dts = [parse_iso_dt(ts) for ts in signals["timestamps"]]
    feedback_dts = [dt for dt in feedback_dts if dt is not None]

    per_case: dict[str, dict[str, Any]] = {}
    for c in cases:
        cid = c.case_id
        info = corpora[cid]
        files: list[EvidenceFile] = info["files"]
        events: list[InvestigationEvent] = info["events"]
        entities: list[Entity] = info["entities"]
        corpus_l = info["corpus_text"].lower()

        tier1_explicit = 0.0
        tier2_entities = 0.0
        tier3_temporal = 0.0
        tier4_semantic = 0.0
        supporting_signals: list[str] = []
        conflicting_signals: list[str] = []

        # Tier 1a: Explicit case reference (case_id or title reference)
        if explicit_case_id and explicit_case_id.upper() == cid.upper():
            tier1_explicit += 7.0
            supporting_signals.append(f"Explicit case_id parameter matches {cid}")
        if cid.upper() in signals["case_ids"]:
            tier1_explicit += 6.0
            supporting_signals.append(f"Explicit mention of {cid} in feedback text")
        if c.case_reference and len(c.case_reference) >= 3 and c.case_reference.lower() in feedback_lower:
            tier1_explicit += 4.0
            supporting_signals.append(f"References case_reference '{c.case_reference}'")

        # Tier 1b: Evidence IDs and filenames
        for eid in all_ev_refs:
            ef = ev_by_id.get(eid)
            if ef:
                if ef.case_id == cid:
                    tier1_explicit += 5.0
                    supporting_signals.append(f"Verified evidence ID {ef.evidence_id} belongs to {cid}")
                else:
                    conflicting_signals.append(f"Feedback cites {ef.evidence_id} belonging to {ef.case_id}")
        for ef in files:
            if len(ef.original_filename) >= 5 and ef.original_filename.lower() in feedback_lower:
                tier1_explicit += 3.5
                supporting_signals.append(f"Mentions filename '{ef.original_filename}' in {cid}")

        # Tier 2: Entity / identifier overlap (distinguish structured identifiers & unique non-generic tokens)
        case_ent_keys = {ent.normalized_value.lower() for ent in entities} | {ent.display_label.lower() for ent in entities}
        matched_ent_terms: list[str] = []
        shared_only_terms: list[str] = []
        structured_terms = signals["phones"] + signals["ips"] + signals["emails"] + signals["plates"]
        word_terms = [
            t for t in signals["tokens"]
            if len(t) >= 4 and t.lower() not in GENERIC_DISAMBIGUATION_WORDS
        ]
        # Structured identifiers: substring / normalized match is reliable.
        for term in structured_terms:
            tl = term.lower()
            matched_keys = [k for k in case_ent_keys if len(k) >= 4 and (tl in k or k in tl)]
            if matched_keys:
                is_shared = any(len(ent_cases_map.get(mk, {cid})) >= 2 for mk in matched_keys)
                if is_shared:
                    tier2_entities += 0.65
                    shared_only_terms.append(term)
                else:
                    tier2_entities += 2.2
                    matched_ent_terms.append(term)
        # Plain lexical tokens: require whole-word match against non-generic entity keys (never substring).
        for term in word_terms:
            tl = term.lower()
            word_pat = re.compile(rf"(?<!\w){re.escape(tl)}(?!\w)")
            matched_keys = [
                k for k in case_ent_keys
                if len(k) >= 4 and k not in GENERIC_DISAMBIGUATION_WORDS and word_pat.search(k)
            ]
            if matched_keys:
                matching_case_ids = {
                    other_cid
                    for other_cid, other_keys in case_ent_keys_by_cid.items()
                    if any(ok not in GENERIC_DISAMBIGUATION_WORDS and word_pat.search(ok) for ok in other_keys)
                }
                is_shared = len(matching_case_ids) >= 2 or any(len(ent_cases_map.get(mk, {cid})) >= 2 for mk in matched_keys)
                if is_shared:
                    tier2_entities += 0.5
                    shared_only_terms.append(term)
                else:
                    tier2_entities += 2.0
                    matched_ent_terms.append(term)
        if matched_ent_terms:
            supporting_signals.append(f"Matches unique case entities: {', '.join(matched_ent_terms[:4])}")
        if shared_only_terms:
            supporting_signals.append(f"Matches entity identifiers shared with other cases: {', '.join(shared_only_terms[:3])}")

        # Tier 3: Temporal alignment
        if feedback_dts and events:
            case_dts = [parse_iso_dt(ev.timestamp_normalized or ev.timestamp_original) for ev in events if not ev.is_missing_timestamp]
            case_dts = [dt for dt in case_dts if dt is not None]
            if case_dts:
                lo, hi = min(case_dts), max(case_dts)
                from datetime import timedelta

                if any((lo - timedelta(days=2)) <= dt <= (hi + timedelta(days=2)) for dt in feedback_dts):
                    tier3_temporal += 1.4
                    supporting_signals.append("Timestamp aligns within active event window")

        # Tier 4: Event/corpus lexical + TF-IDF semantic score (never overwhelms explicit evidence or promotes generic words!)
        meaningful_tokens = [
            t for t in signals["tokens"]
            if len(t) >= 3 and t.lower() not in GENERIC_DISAMBIGUATION_WORDS
        ]
        tok_hits = [
            t for t in meaningful_tokens
            if re.search(rf"(?<!\w){re.escape(t)}(?!\w)", corpus_l)
        ]
        concept_hits = [concept for concept in signals["concepts"] if any(term in corpus_l for term in _concept_terms(concept))]
        # Distinguish distinct case evidence content hits vs generic overlap
        token_density = min(1.8, len(tok_hits) * 0.35 + len(concept_hits) * 0.45)
        sem_sim = tfidf_scores[cid]
        if tier1_explicit == 0 and tier2_entities == 0 and tier3_temporal == 0 and not tok_hits and not concept_hits:
            tier4_semantic = 0.0
        elif tier1_explicit == 0 and tier2_entities == 0 and tier3_temporal == 0 and not concept_hits and len(tok_hits) < 2:
            # A single weak unanchored lexical token cannot unilaterally narrow an active multi-case pool
            tier4_semantic = round(min(0.40, token_density + sem_sim * 0.4), 4)
        else:
            tier4_semantic = round(min(2.6, token_density + sem_sim * 1.1), 4)
        if tok_hits or concept_hits:
            supporting_signals.append(f"Lexical/concept match ({', '.join((tok_hits + concept_hits)[:5])}; tfidf={sem_sim:.2f})")

        step_score = round(tier1_explicit + tier2_entities + tier3_temporal + tier4_semantic, 4)
        factual_anchor_score = round(tier1_explicit + tier2_entities + tier3_temporal + min(1.2, len(tok_hits) * 0.25), 4)

        per_case[cid] = {
            "case_id": cid,
            "title": c.title,
            "status": c.status,
            "step_score": step_score,
            "factual_anchor_score": factual_anchor_score,
            "tier1_explicit": round(tier1_explicit, 3),
            "tier2_entities": round(tier2_entities, 3),
            "tier3_temporal": round(tier3_temporal, 3),
            "tier4_semantic": round(tier4_semantic, 3),
            "tfidf_similarity": sem_sim,
            "matched_tokens": tok_hits[:10],
            "matched_entities": matched_ent_terms[:6],
            "shared_entities": shared_only_terms[:6],
            "supporting_signals": supporting_signals,
            "conflicting_signals": conflicting_signals,
        }

    return per_case, signals


def _concept_terms(concept: str) -> tuple[str, ...]:
    from .common import DOMAIN_CONCEPT_HINTS

    return DOMAIN_CONCEPT_HINTS.get(concept, ())


def submit_feedback_with_disambiguation(
    db: Session,
    *,
    feedback_text: str,
    proposed_correction_text: str = "",
    feedback_category: str = "selection_error",
    context_id: str | None = None,
    decision_id: str | None = None,
    ui_case_id: str | None = None,
    explicit_case_id: str | None = None,
    referenced_evidence: list[dict[str, Any]] | None = None,
    expected_selected_evidence_ids: list[str] | None = None,
    start_new_context: bool = False,
    actor: str = "Lead Investigator (Local)",
) -> dict[str, Any]:
    """
    Process investigator feedback sequentially through Module D (Progressive Case Disambiguation)
    and Module C (Defensible 7-Dimension Feedback Validation Gateway).
    Never merges conflicting cases silently and never updates training until confirmed + accepted.
    """
    refs = referenced_evidence or []
    expected_ids = expected_selected_evidence_ids or []

    prior_session: FeedbackContextSession | None = None
    if context_id and not start_new_context:
        prior_session = db.query(FeedbackContextSession).filter(FeedbackContextSession.context_id == context_id).first()
        if prior_session and prior_session.case_deleted:
            raise ValidationError(
                f"Feedback context '{context_id}' is tombstoned because its source case was deleted. "
                "Start a new context for active investigations."
            )

    if prior_session is None:
        session = FeedbackContextSession(
            context_id=f"FCTX-{uuid.uuid4().hex[:10].upper()}",
            ui_active_case_id=ui_case_id,
            confirmed_case_id=None,
            context_state="AMBIGUOUS",
            candidate_cases_json="[]",
            explicit_multi_case_ids_json="[]",
            clarification_prompt="",
            status_reason="Initialized new progressive feedback context.",
            sequence_count=0,
            created_by=actor,
        )
        db.add(session)
        db.flush()
        prior_candidates_list: list[dict[str, Any]] = []
    else:
        session = prior_session
        prior_candidates_list = loads_json(session.candidate_cases_json, [])

    prior_by_cid = {c["case_id"]: c for c in prior_candidates_list if isinstance(c, dict) and c.get("case_id")}
    step_scores, signals = _score_cases_for_entry(
        db,
        feedback_text=feedback_text,
        explicit_case_id=explicit_case_id,
        referenced_evidence=refs,
        expected_selected_evidence_ids=expected_ids,
    )

    # Check if explicit or Tier-1 evidence references span multiple distinct cases -> Multi-Case detection
    tier1_matched_cases = [cid for cid, s in step_scores.items() if s["tier1_explicit"] >= 4.0]
    unique_ent_cases = [cid for cid, s in step_scores.items() if s["tier2_entities"] >= 2.0 and s["step_score"] >= 2.2]
    distinct_strong_cases = list(dict.fromkeys(tier1_matched_cases + unique_ent_cases))

    # Build cumulative candidate set C(t) while never erasing prior history
    updated_candidates: list[dict[str, Any]] = []
    for cid, s in step_scores.items():
        prev_rec = prior_by_cid.get(cid)
        prev_score = float(prev_rec["cumulative_score"]) if prev_rec else 0.0
        cum_score = round(prev_score * 0.72 + s["step_score"], 4)
        updated_candidates.append(
            {
                "case_id": cid,
                "title": s["title"],
                "case_status": s["status"],
                "step_score": s["step_score"],
                "cumulative_score": cum_score,
                "tier1_explicit": s["tier1_explicit"],
                "tier2_entities": s["tier2_entities"],
                "tier3_temporal": s["tier3_temporal"],
                "tier4_semantic": s["tier4_semantic"],
                "matched_tokens": s["matched_tokens"],
                "matched_entities": s["matched_entities"],
                "shared_entities": s["shared_entities"],
                "supporting_signals": s["supporting_signals"],
                "conflicting_signals": s["conflicting_signals"],
                "plausible": False,
                "excluded_by_evidence": False,
            }
        )
    updated_candidates.sort(key=lambda r: r["cumulative_score"], reverse=True)

    # Identify top current turn candidate & top cumulative candidate
    ranked_step = sorted(step_scores.values(), key=lambda r: r["step_score"], reverse=True)
    top_step = ranked_step[0] if ranked_step else None
    second_step = ranked_step[1] if len(ranked_step) > 1 else None

    prev_established = session.confirmed_case_id
    if not prev_established and prior_candidates_list and session.context_state == "PROVISIONALLY_IDENTIFIED":
        prev_established = prior_candidates_list[0].get("case_id")

    context_changes: list[str] = []
    supporting_reasons: list[str] = []
    context_conflict_detected = False
    clarification_prompt = ""
    target_case_for_gateway: str | None = None

    # Determine plausibility on each candidate
    top_cum = updated_candidates[0]["cumulative_score"] if updated_candidates else 0.0
    plausible_cases: list[dict[str, Any]] = []
    for cand in updated_candidates:
        cid = cand["case_id"]
        is_archived = cand["case_status"] != "active"
        # Active cases keep plausibility if score is nontrivial or close to leader
        if cand["cumulative_score"] >= max(0.35, top_cum * 0.58) or cand["tier1_explicit"] >= 4.0:
            cand["plausible"] = True
            plausible_cases.append(cand)
        elif prior_by_cid.get(cid, {}).get("plausible") and cand["step_score"] < 0.20 and (top_cum - cand["cumulative_score"]) >= 1.15:
            cand["excluded_by_evidence"] = True
            context_changes.append(f"Reduced support for {cid} due to lack of corroborating signals compared to leading candidate.")
        if is_archived and cand["step_score"] >= 1.0:
            cand["plausible"] = True
            if cand not in plausible_cases:
                plausible_cases.append(cand)

    # 1. Detect Genuine Multi-Case References
    if len(distinct_strong_cases) >= 2 and len(tier1_matched_cases) >= 2:
        new_context_state = "MULTI_CASE"
        clarification_prompt = (
            f"This feedback contains direct references to multiple cases ({', '.join(distinct_strong_cases)}). "
            "Should it be reviewed as a multi-case observation?"
        )
        supporting_reasons.append(f"Direct multi-case references detected across {', '.join(distinct_strong_cases)}.")
        context_changes.append("Held multi-case references separate pending explicit investigator scope confirmation.")
        target_case_for_gateway = ui_case_id if ui_case_id in distinct_strong_cases else distinct_strong_cases[0]

    # 2. Detect Context Conflict against previously narrowed/confirmed case!
    elif (
        prev_established
        and top_step
        and top_step["case_id"] != prev_established
        and top_step["step_score"] >= 0.85
        and step_scores.get(prev_established, {}).get("step_score", 0.0) <= max(0.45, top_step["step_score"] * 0.48)
        and (top_step["step_score"] - step_scores.get(prev_established, {}).get("step_score", 0.0)) >= 0.55
    ):
        context_conflict_detected = True
        new_context_state = "CONTEXT_CONFLICT"
        target_case_for_gateway = prev_established  # Keep active context isolated; do NOT overwrite with conflicting case!
        clarification_prompt = (
            f"Your latest feedback appears to reference a different investigation "
            f"({top_step['case_id']}: {top_step['title']}) rather than established context {prev_established}. "
            "Have you switched cases, or should this open a new case-scoped context?"
        )
        supporting_reasons.extend(top_step["supporting_signals"])
        context_changes.append(
            f"Blocked automatic merge between prior context {prev_established} and conflicting signal for {top_step['case_id']}."
        )

    # 3. Archived / Closed Case check
    elif top_step and top_step["status"] != "active" and top_step["step_score"] >= 1.2:
        new_context_state = "QUARANTINED"
        target_case_for_gateway = top_step["case_id"]
        clarification_prompt = f"Matched case {top_step['case_id']} is closed ('{top_step['status']}'). Authorised human review required."
        supporting_reasons.append(f"Case {top_step['case_id']} status is '{top_step['status']}'.")
        context_changes.append("Quarantined feedback targeting non-active investigation.")

    # 4. Explicit confirmation via Tier-1 Case ID or unique Evidence ID
    elif len(tier1_matched_cases) == 1 and (not context_conflict_detected):
        resolved_cid = tier1_matched_cases[0]
        new_context_state = "CONFIRMED"
        target_case_for_gateway = resolved_cid
        session.confirmed_case_id = resolved_cid
        supporting_reasons.extend(step_scores[resolved_cid]["supporting_signals"])
        context_changes.append(f"Authoritative reference confirmed case context {resolved_cid}.")

    # 5. Progressive Narrowing: Strong factual/token separation for one case while reducing conflicting/weak alternatives
    elif top_step and (
        second_step is None
        or (
            (top_step["step_score"] - second_step["step_score"]) >= 0.60
            and second_step["step_score"] <= top_step["step_score"] * 0.55
        )
        or (
            len(updated_candidates) > 1
            and (updated_candidates[0]["cumulative_score"] - updated_candidates[1]["cumulative_score"]) >= 0.90
            and top_step["case_id"] == updated_candidates[0]["case_id"]
        )
    ) and top_step["step_score"] >= 0.70:
        leader_cid = updated_candidates[0]["case_id"] if updated_candidates[0]["step_score"] >= top_step["step_score"] * 0.8 else top_step["case_id"]
        for cand in updated_candidates:
            cand["plausible"] = cand["case_id"] == leader_cid
            if cand["case_id"] != leader_cid and cand["case_id"] in prior_by_cid:
                cand["excluded_by_evidence"] = False if cand["step_score"] >= 0.30 else True
                if cand["excluded_by_evidence"]:
                    context_changes.append(f"Reduced support for {cand['case_id']} as new feedback specifically aligns with {leader_cid}.")
        new_context_state = "PROVISIONALLY_IDENTIFIED"
        target_case_for_gateway = leader_cid
        clarification_prompt = (
            f"Candidate context narrowed to {leader_cid} ({step_scores[leader_cid]['title']}) based on evidentiary match. "
            "Confirm this case explicitly or attach exact evidence IDs to incorporate into learning."
        )
        supporting_reasons.extend(step_scores[leader_cid]["supporting_signals"])
        context_changes.append(f"Narrowed candidate set C(t) to {leader_cid}; prior candidate history preserved.")

    # 6. Ambiguous across >=2 plausible cases (or shared entities across cases)
    elif len(plausible_cases) >= 2:
        new_context_state = "AMBIGUOUS"
        # Pick UI case only as reference for gateway validation when ambiguous; Gateway keeps outcome NEEDS_CLARIFICATION
        target_case_for_gateway = ui_case_id if ui_case_id in {c["case_id"] for c in plausible_cases} else None
        cand_labels = ", ".join(f"{c['case_id']} ({c['title']})" for c in plausible_cases[:4])
        clarification_prompt = f"This feedback may refer to more than one active investigation ({cand_labels}). Please select the intended case."
        supporting_reasons.append(f"Multiple plausible cases remain in candidate set C(t): {', '.join(c['case_id'] for c in plausible_cases[:4])}.")
        context_changes.append("Retained multiple candidates in C(t); refused silent single-case assignment.")

    # 7. Weak or no matches anywhere
    elif top_step and top_step["step_score"] >= 0.45:
        new_context_state = "PROVISIONALLY_IDENTIFIED"
        target_case_for_gateway = top_step["case_id"]
        clarification_prompt = f"Weak tentative match to {top_step['case_id']}; please confirm intended case and supply supporting evidence references."
        supporting_reasons.extend(top_step["supporting_signals"])
    else:
        new_context_state = "AMBIGUOUS" if len(step_scores) > 1 else "QUARANTINED"
        target_case_for_gateway = ui_case_id
        clarification_prompt = "Insufficient case-specific references to isolate investigation safely; confirm case and attach evidence references."
        supporting_reasons.append("No reliable case or evidence identifier found in feedback.")

    # Run 7-Dimension Feedback Validation Gateway (Module C)
    gw_report = validate_feedback_against_case(
        db,
        feedback_text=feedback_text,
        feedback_category=feedback_category,
        target_case_id=target_case_for_gateway,
        ui_case_id=ui_case_id,
        explicit_case_id=explicit_case_id,
        referenced_evidence=refs,
        expected_selected_evidence_ids=expected_ids,
        context_state=new_context_state,
        context_conflict_detected=context_conflict_detected,
    )

    # Align outcome cleanly when context is MULTI_CASE awaiting explicit confirmation
    if new_context_state == "MULTI_CASE" and gw_report["outcome"] not in {"REJECTED", "QUARANTINED_FOR_REVIEW"}:
        gw_report["outcome"] = "NEEDS_CLARIFICATION"
        gw_report["status"] = "awaiting_clarification"
        if clarification_prompt and clarification_prompt not in gw_report["clarification_questions"]:
            gw_report["clarification_questions"].insert(0, clarification_prompt)

    # Update persistent context session state WITHOUT overwriting prior confirmed case on conflict
    session.sequence_count = int(session.sequence_count or 0) + 1
    session.context_state = new_context_state
    session.candidate_cases_json = json.dumps(updated_candidates)
    session.clarification_prompt = clarification_prompt or (gw_report["clarification_questions"][0] if gw_report["clarification_questions"] else "")
    session.status_reason = "; ".join(supporting_reasons[:3]) or session.clarification_prompt
    session.ui_active_case_id = ui_case_id or session.ui_active_case_id

    # Snapshot the original decision conclusion immutably if linked to a decision_id
    original_snapshot: dict[str, Any] = {}
    if decision_id:
        linked_dec = db.query(EvidenceSelectionDecision).filter(EvidenceSelectionDecision.decision_id == decision_id).first()
        if linked_dec:
            dec_details = loads_json(linked_dec.decision_details_json, {})
            dec_conf = loads_json(linked_dec.confidence_assessment_json, {})
            original_snapshot = {
                "decision_id": linked_dec.decision_id,
                "case_id": linked_dec.case_id,
                "policy_version": linked_dec.policy_version,
                "selected_evidence_ids": loads_json(linked_dec.selected_evidence_ids_json, []),
                "rejected_evidence_ids": loads_json(linked_dec.rejected_evidence_ids_json, []),
                "summary_explanation": dec_details.get("summary_explanation", ""),
                "confidence_score": dec_conf.get("confidence_score"),
                "stance": dec_conf.get("stance"),
                "stance_label": dec_conf.get("stance_label"),
                "abstained": dec_conf.get("abstained", False),
                "captured_at": datetime.now(timezone.utc).isoformat(),
            }

    feedback_id = f"FDBK-{uuid.uuid4().hex[:10].upper()}"
    final_assoc_case = session.confirmed_case_id if new_context_state == "CONFIRMED" else None
    entry = InvestigatorFeedbackEntry(
        feedback_id=feedback_id,
        context_id=session.context_id,
        sequence_number=session.sequence_count,
        decision_id=decision_id,
        ui_case_id=ui_case_id,
        submitted_case_id=explicit_case_id,
        associated_case_id=final_assoc_case,
        multi_case_ids_json=json.dumps(distinct_strong_cases if new_context_state == "MULTI_CASE" else []),
        feedback_text=feedback_text,
        proposed_correction_text=proposed_correction_text or "",
        original_conclusion_snapshot_json=json.dumps(original_snapshot),
        feedback_category=feedback_category,
        referenced_evidence_json=json.dumps(refs),
        expected_selected_evidence_ids_json=json.dumps([e.upper() for e in expected_ids]),
        status=gw_report["status"],
        validation_outcome=gw_report["outcome"],
        validation_report_json=json.dumps(gw_report),
        candidate_cases_before_json=json.dumps(prior_candidates_list),
        candidate_cases_after_json=json.dumps(updated_candidates),
        extracted_entities_json=json.dumps(signals),
        context_decision=new_context_state,
        supporting_reasons_json=json.dumps(supporting_reasons),
        context_changes_json=json.dumps(context_changes),
        submitted_by=actor,
    )
    db.add(entry)
    db.flush()
    # Immutable lifecycle trail: submitted -> under_validation -> gateway outcome
    append_feedback_status_event(
        db,
        feedback_id=feedback_id,
        from_status=None,
        to_status="submitted",
        validation_outcome=None,
        actor=actor,
        reason="Investigator feedback recorded.",
    )
    append_feedback_status_event(
        db,
        feedback_id=feedback_id,
        from_status="submitted",
        to_status="under_validation",
        validation_outcome=None,
        actor="System (Validation Gateway)",
        reason=f"Evaluated through progressive disambiguation ({new_context_state}) and 7-dimension gateway.",
    )
    append_feedback_status_event(
        db,
        feedback_id=feedback_id,
        from_status="under_validation",
        to_status=gw_report["status"],
        validation_outcome=gw_report["outcome"],
        actor="System (Validation Gateway)",
        reason="; ".join(gw_report.get("clarification_questions", [])[:2]) or "Validation checks completed.",
    )
    record_audit(
        db,
        actor=actor,
        action="FEEDBACK_SUBMITTED_AND_VALIDATED",
        case_id=final_assoc_case or target_case_for_gateway,
        details={
            "feedback_id": feedback_id,
            "context_id": session.context_id,
            "context_state": new_context_state,
            "outcome": gw_report["outcome"],
        },
    )
    db.commit()
    db.refresh(session)
    db.refresh(entry)
    return {
        "feedback": serialize_feedback_entry(entry),
        "context_session": serialize_context_session(db, session),
    }


def clarify_or_confirm_context(
    db: Session,
    feedback_id: str,
    *,
    action: str,
    intended_case_id: str | None = None,
    multi_case_ids: list[str] | None = None,
    clarification_note: str = "",
    actor: str = "Lead Investigator (Local)",
) -> dict[str, Any]:
    """Handle investigator explicit confirmation, case switch, multi-case confirmation, or quarantine."""
    entry = db.query(InvestigatorFeedbackEntry).filter(InvestigatorFeedbackEntry.feedback_id == feedback_id).first()
    if not entry:
        raise NotFoundError(f"Feedback entry '{feedback_id}' not found.")
    session = db.query(FeedbackContextSession).filter(FeedbackContextSession.context_id == entry.context_id).first()
    if not session:
        raise NotFoundError(f"Feedback context '{entry.context_id}' not found.")
    if entry.case_deleted or session.case_deleted:
        raise ValidationError(
            f"Feedback entry '{feedback_id}' is tombstoned from a deleted case and cannot be modified or confirmed."
        )

    now = datetime.now(timezone.utc)

    if action == "switch_case":
        if not intended_case_id:
            raise ValidationError("intended_case_id is required to switch cases cleanly.")
        new_case = db.query(Case).filter(Case.case_id == intended_case_id).first()
        if not new_case:
            raise NotFoundError(f"Target case '{intended_case_id}' not found.")

        # Preserve previous session untouched in its prior case context!
        if session.context_state == "CONTEXT_CONFLICT":
            session.status_reason = f"Retained prior case context; entry {feedback_id} split into new case-scoped context for {new_case.case_id}."
            session.context_state = "CONFIRMED" if session.confirmed_case_id else "PROVISIONALLY_IDENTIFIED"
            session.clarification_prompt = ""

        # Create a brand-new case-scoped context for the switched case
        new_session = FeedbackContextSession(
            context_id=f"FCTX-{uuid.uuid4().hex[:10].upper()}",
            ui_active_case_id=new_case.case_id,
            confirmed_case_id=new_case.case_id,
            context_state="CONFIRMED",
            candidate_cases_json=json.dumps([{"case_id": new_case.case_id, "title": new_case.title, "case_status": new_case.status, "plausible": True, "cumulative_score": 7.0}]),
            clarification_prompt="",
            status_reason=f"Explicit case switch to {new_case.case_id} initiated by {actor}.",
            sequence_count=1,
            created_by=actor,
        )
        db.add(new_session)
        db.flush()

        # Move/copy the conflicting entry into the newly scoped context while recording full audit provenance
        old_ctx = entry.context_id
        entry.context_id = new_session.context_id
        entry.sequence_number = 1
        entry.associated_case_id = new_case.case_id
        entry.context_decision = "CONFIRMED"
        entry.investigator_clarification = clarification_note or f"Explicitly switched to {new_case.case_id} from context {old_ctx}."
        entry.clarified_by = actor
        entry.clarified_at = now

        gw = validate_feedback_against_case(
            db,
            feedback_text=entry.feedback_text,
            feedback_category=entry.feedback_category,
            target_case_id=new_case.case_id,
            ui_case_id=new_case.case_id,
            explicit_case_id=new_case.case_id,
            referenced_evidence=loads_json(entry.referenced_evidence_json, []),
            expected_selected_evidence_ids=loads_json(entry.expected_selected_evidence_ids_json, []),
            context_state="CONFIRMED",
            context_conflict_detected=False,
        )
        old_status = entry.status
        entry.validation_report_json = json.dumps(gw)
        entry.validation_outcome = gw["outcome"]
        entry.status = gw["status"]
        changes = loads_json(entry.context_changes_json, [])
        changes.append(f"Explicit case switch from {old_ctx} created new isolated context {new_session.context_id} for {new_case.case_id}.")
        entry.context_changes_json = json.dumps(changes)
        append_feedback_status_event(
            db,
            feedback_id=feedback_id,
            from_status=old_status,
            to_status=gw["status"],
            validation_outcome=gw["outcome"],
            actor=actor,
            reason=f"Explicit case switch from {old_ctx} to {new_case.case_id} ({new_session.context_id}).",
        )
        record_audit(db, actor=actor, action="FEEDBACK_CASE_SWITCHED", case_id=new_case.case_id, details={"feedback_id": feedback_id, "old_context_id": old_ctx, "new_context_id": new_session.context_id})
        db.commit()
        return {
            "feedback": serialize_feedback_entry(entry),
            "context_session": serialize_context_session(db, new_session),
            "previous_context_preserved": old_ctx,
        }

    if action == "confirm_multi_case":
        selected_cases = list(dict.fromkeys([cid for cid in (multi_case_ids or []) if db.query(Case).filter(Case.case_id == cid).first()]))
        if len(selected_cases) < 2:
            raise ValidationError("Confirming multi-case feedback requires at least 2 valid case IDs.")
        # Never bypass the Feedback Validation Gateway in multi-case mode!
        gw = validate_feedback_against_case(
            db,
            feedback_text=f"{entry.feedback_text} {clarification_note}".strip(),
            feedback_category=entry.feedback_category,
            target_case_id=None,
            ui_case_id=entry.ui_case_id,
            explicit_case_id=None,
            referenced_evidence=loads_json(entry.referenced_evidence_json, []),
            expected_selected_evidence_ids=loads_json(entry.expected_selected_evidence_ids_json, []),
            context_state="MULTI_CASE",
            context_conflict_detected=False,
            allowed_case_ids=selected_cases,
        )
        old_status = entry.status
        session.context_state = "MULTI_CASE"
        session.explicit_multi_case_ids_json = json.dumps(selected_cases)
        session.clarification_prompt = "" if gw["outcome"] == "ACCEPTED" else (gw["clarification_questions"][0] if gw["clarification_questions"] else "")
        session.status_reason = (
            f"Multi-case scope confirmed and validated across {', '.join(selected_cases)} (outcome={gw['outcome']})."
        )
        entry.context_decision = "MULTI_CASE"
        # Keep strict case separation: do NOT collapse multi-case ownership onto selected_cases[0].
        entry.associated_case_id = None
        entry.multi_case_ids_json = json.dumps(selected_cases)
        entry.investigator_clarification = clarification_note or f"Confirmed multi-case observation across {', '.join(selected_cases)}."
        entry.clarified_by = actor
        entry.clarified_at = now
        entry.validation_report_json = json.dumps(gw)
        entry.validation_outcome = gw["outcome"]
        entry.status = gw["status"]
        append_feedback_status_event(
            db,
            feedback_id=feedback_id,
            from_status=old_status,
            to_status=gw["status"],
            validation_outcome=gw["outcome"],
            actor=actor,
            reason=f"Multi-case validation across {', '.join(selected_cases)} completed with outcome {gw['outcome']}.",
            details={"multi_case_ids": selected_cases},
        )
        record_audit(
            db,
            actor=actor,
            action="FEEDBACK_MULTI_CASE_CONFIRMED",
            details={"feedback_id": feedback_id, "cases": selected_cases, "validation_outcome": gw["outcome"]},
        )
        db.commit()
        return {"feedback": serialize_feedback_entry(entry), "context_session": serialize_context_session(db, session)}

    if action == "quarantine":
        old_status = entry.status
        session.context_state = "QUARANTINED"
        session.status_reason = clarification_note or "Quarantined for review by investigator."
        entry.context_decision = "QUARANTINED"
        entry.status = "quarantined_for_review"
        entry.validation_outcome = "QUARANTINED_FOR_REVIEW"
        entry.investigator_clarification = clarification_note or "Quarantined for human review."
        entry.clarified_by = actor
        entry.clarified_at = now
        append_feedback_status_event(
            db,
            feedback_id=feedback_id,
            from_status=old_status,
            to_status="quarantined_for_review",
            validation_outcome="QUARANTINED_FOR_REVIEW",
            actor=actor,
            reason=entry.investigator_clarification,
        )
        record_audit(db, actor=actor, action="FEEDBACK_QUARANTINED", case_id=entry.associated_case_id, details={"feedback_id": feedback_id})
        db.commit()
        return {"feedback": serialize_feedback_entry(entry), "context_session": serialize_context_session(db, session)}

    if action == "confirm_case":
        if not intended_case_id:
            raise ValidationError("intended_case_id is required to confirm case context.")
        case_obj = db.query(Case).filter(Case.case_id == intended_case_id).first()
        if not case_obj:
            raise NotFoundError(f"Case '{intended_case_id}' not found.")

        old_status = entry.status
        session.confirmed_case_id = case_obj.case_id
        session.context_state = "CONFIRMED" if case_obj.status == "active" else "QUARANTINED"
        session.clarification_prompt = ""
        session.status_reason = f"Case {case_obj.case_id} explicitly confirmed by {actor}."

        entry.associated_case_id = case_obj.case_id
        entry.multi_case_ids_json = "[]"
        entry.context_decision = session.context_state
        entry.investigator_clarification = clarification_note or f"Confirmed intended case: {case_obj.case_id}."
        entry.clarified_by = actor
        entry.clarified_at = now

        gw = validate_feedback_against_case(
            db,
            feedback_text=f"{entry.feedback_text} {clarification_note}".strip(),
            feedback_category=entry.feedback_category,
            target_case_id=case_obj.case_id,
            ui_case_id=case_obj.case_id,
            explicit_case_id=case_obj.case_id,
            referenced_evidence=loads_json(entry.referenced_evidence_json, []),
            expected_selected_evidence_ids=loads_json(entry.expected_selected_evidence_ids_json, []),
            context_state=session.context_state,
            context_conflict_detected=False,
        )
        entry.validation_report_json = json.dumps(gw)
        entry.validation_outcome = gw["outcome"]
        entry.status = gw["status"]
        append_feedback_status_event(
            db,
            feedback_id=feedback_id,
            from_status=old_status,
            to_status=gw["status"],
            validation_outcome=gw["outcome"],
            actor=actor,
            reason=f"Case {case_obj.case_id} confirmed and re-validated (outcome={gw['outcome']}).",
        )
        record_audit(db, actor=actor, action="FEEDBACK_CASE_CONFIRMED", case_id=case_obj.case_id, details={"feedback_id": feedback_id, "outcome": gw["outcome"]})
        db.commit()
        return {"feedback": serialize_feedback_entry(entry), "context_session": serialize_context_session(db, session)}

    # clarify_text
    if clarification_note:
        old_status = entry.status
        entry.feedback_text = f"{entry.feedback_text}\n[Clarification]: {clarification_note}"
        entry.investigator_clarification = clarification_note
        entry.clarified_by = actor
        entry.clarified_at = now
        multi_ids = loads_json(entry.multi_case_ids_json, [])
        target = session.confirmed_case_id or entry.associated_case_id or entry.ui_case_id
        gw = validate_feedback_against_case(
            db,
            feedback_text=entry.feedback_text,
            feedback_category=entry.feedback_category,
            target_case_id=None if multi_ids else target,
            ui_case_id=entry.ui_case_id,
            explicit_case_id=None if multi_ids else session.confirmed_case_id,
            referenced_evidence=loads_json(entry.referenced_evidence_json, []),
            expected_selected_evidence_ids=loads_json(entry.expected_selected_evidence_ids_json, []),
            context_state=session.context_state,
            context_conflict_detected=False,
            allowed_case_ids=multi_ids or None,
        )
        entry.validation_report_json = json.dumps(gw)
        entry.validation_outcome = gw["outcome"]
        entry.status = gw["status"]
        append_feedback_status_event(
            db,
            feedback_id=feedback_id,
            from_status=old_status,
            to_status=gw["status"],
            validation_outcome=gw["outcome"],
            actor=actor,
            reason=f"Clarification note submitted and re-validated: {clarification_note[:200]}",
        )
    db.commit()
    return {"feedback": serialize_feedback_entry(entry), "context_session": serialize_context_session(db, session)}


def switch_active_context_session(
    db: Session,
    *,
    new_case_id: str,
    reason: str = "",
    actor: str = "Lead Investigator (Local)",
) -> dict[str, Any]:
    """Create a brand-new case-scoped feedback context session without deleting previous sessions."""
    case_obj = db.query(Case).filter(Case.case_id == new_case_id).first()
    if not case_obj:
        raise NotFoundError(f"Case '{new_case_id}' not found.")
    new_session = FeedbackContextSession(
        context_id=f"FCTX-{uuid.uuid4().hex[:10].upper()}",
        ui_active_case_id=case_obj.case_id,
        confirmed_case_id=case_obj.case_id,
        context_state="CONFIRMED" if case_obj.status == "active" else "QUARANTINED",
        candidate_cases_json=json.dumps([{"case_id": case_obj.case_id, "title": case_obj.title, "case_status": case_obj.status, "plausible": True, "cumulative_score": 7.0}]),
        clarification_prompt="",
        status_reason=reason or f"New case-scoped context opened for {case_obj.case_id}.",
        sequence_count=0,
        created_by=actor,
    )
    db.add(new_session)
    record_audit(db, actor=actor, action="FEEDBACK_CONTEXT_SWITCHED", case_id=case_obj.case_id, details={"context_id": new_session.context_id, "reason": reason})
    db.commit()
    db.refresh(new_session)
    return serialize_context_session(db, new_session)


def serialize_feedback_entry(entry: InvestigatorFeedbackEntry) -> dict[str, Any]:
    return {
        "feedback_id": entry.feedback_id,
        "context_id": entry.context_id,
        "sequence_number": entry.sequence_number,
        "decision_id": entry.decision_id,
        "ui_case_id": entry.ui_case_id,
        "submitted_case_id": entry.submitted_case_id,
        "associated_case_id": entry.associated_case_id,
        "multi_case_ids": loads_json(entry.multi_case_ids_json, []),
        "feedback_text": entry.feedback_text,
        "proposed_correction_text": entry.proposed_correction_text or "",
        "original_conclusion_snapshot": loads_json(entry.original_conclusion_snapshot_json, {}),
        "feedback_category": entry.feedback_category,
        "referenced_evidence": loads_json(entry.referenced_evidence_json, []),
        "expected_selected_evidence_ids": loads_json(entry.expected_selected_evidence_ids_json, []),
        "status": entry.status,
        "validation_outcome": entry.validation_outcome,
        "validation_report": loads_json(entry.validation_report_json, {}),
        "validation_override_reason": entry.validation_override_reason,
        "candidate_cases_before": loads_json(entry.candidate_cases_before_json, []),
        "candidate_cases_after": loads_json(entry.candidate_cases_after_json, []),
        "extracted_signals": loads_json(entry.extracted_entities_json, {}),
        "context_decision": entry.context_decision,
        "supporting_reasons": loads_json(entry.supporting_reasons_json, []),
        "context_changes": loads_json(entry.context_changes_json, []),
        "investigator_clarification": entry.investigator_clarification,
        "clarified_by": entry.clarified_by,
        "clarified_at": entry.clarified_at.isoformat() if entry.clarified_at else None,
        "reviewed_by": entry.reviewed_by,
        "reviewed_at": entry.reviewed_at.isoformat() if entry.reviewed_at else None,
        "case_deleted": bool(getattr(entry, "case_deleted", False)),
        "case_deleted_at": entry.case_deleted_at.isoformat() if getattr(entry, "case_deleted_at", None) else None,
        "deleted_case_id": getattr(entry, "deleted_case_id", None),
        "submitted_by": entry.submitted_by,
        "created_at": entry.created_at.isoformat() if entry.created_at else None,
        "updated_at": entry.updated_at.isoformat() if entry.updated_at else None,
    }


def serialize_context_session(db: Session, session: FeedbackContextSession) -> dict[str, Any]:
    entries = (
        db.query(InvestigatorFeedbackEntry)
        .filter(InvestigatorFeedbackEntry.context_id == session.context_id)
        .order_by(InvestigatorFeedbackEntry.sequence_number.asc())
        .all()
    )
    return {
        "context_id": session.context_id,
        "ui_active_case_id": session.ui_active_case_id,
        "confirmed_case_id": session.confirmed_case_id,
        "context_state": session.context_state,
        "candidate_cases": loads_json(session.candidate_cases_json, []),
        "explicit_multi_case_ids": loads_json(session.explicit_multi_case_ids_json, []),
        "clarification_prompt": session.clarification_prompt,
        "status_reason": session.status_reason,
        "sequence_count": session.sequence_count,
        "case_deleted": bool(getattr(session, "case_deleted", False)),
        "case_deleted_at": session.case_deleted_at.isoformat() if getattr(session, "case_deleted_at", None) else None,
        "deleted_case_ids": loads_json(getattr(session, "deleted_case_ids_json", "[]"), []),
        "entries": [serialize_feedback_entry(e) for e in entries],
        "created_by": session.created_by,
        "created_at": session.created_at.isoformat() if session.created_at else None,
        "updated_at": session.updated_at.isoformat() if session.updated_at else None,
    }
