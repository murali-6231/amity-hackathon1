"""Module A (Evidence Justification Engine) & Module H (Confidence Calibration and Evidence-Aware Abstention)."""

from __future__ import annotations

import json
import math
import uuid
from datetime import datetime, timezone
from typing import Any

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
from sqlalchemy.orm import Session

from ...ai.providers import get_ai_provider
from ...config import RuntimeSettings, load_settings
from ...core.audit import record_audit
from ...core.errors import NotFoundError
from ...models import (
    AnomalyFinding,
    Case,
    ContradictionRecord,
    DevilsAdvocateChallenge,
    Entity,
    EvidenceFile,
    EvidenceGap,
    EvidenceSelectionDecision,
    InvestigationEvent,
    InvestigationHypothesis,
    ReasoningCorrectionIteration,
)
from ..assistant import _sanitize_invalid_refs, validate_citations_and_claims
from .common import (
    BASELINE_FEATURE_ORDER,
    extract_source_device_label,
    get_active_policy,
    loads_json,
    parse_iso_dt,
    tokenize_meaningful,
)


def _extract_relevant_excerpt(ef: EvidenceFile, query_tokens: list[str], max_len: int = 260) -> str:
    """Return opening summary or a matched snippet window when query terms appear deep in extracted_text."""
    full_text = (ef.extracted_text or "").strip()
    base = (ef.plain_summary or ef.extraction_summary or full_text[:max_len]).strip()
    if not query_tokens or not full_text:
        return base
    lower_full = full_text.lower()
    lower_base = base.lower()
    if any(t in lower_base for t in query_tokens):
        return base
    for tok in query_tokens:
        idx = lower_full.find(tok.lower())
        if idx >= 0:
            start = max(0, idx - 80)
            end = min(len(full_text), idx + max_len - 80)
            snippet = " ".join(full_text[start:end].split())
            prefix = "…" if start > 0 else ""
            suffix = "…" if end < len(full_text) else ""
            return f"{prefix}{snippet}{suffix}"
    return base


STANCE_MESSAGES = {
    "sufficient_support": "Evidence sufficiently supports the finding.",
    "partial_support": "Evidence partially supports the finding.",
    "conflicting_evidence": "Evidence is conflicting.",
    "insufficient_evidence": "Evidence is insufficient.",
    "further_investigation_required": "Further investigation is required.",
}


def _sigmoid(x: float) -> float:
    return 1.0 / (1.0 + math.exp(-max(-20.0, min(20.0, x))))


def score_evidence_candidate(
    ef: EvidenceFile,
    *,
    query_tokens: list[str],
    tfidf_sim: float,
    ev_events: list[InvestigationEvent],
    ev_entities: list[Entity],
    ev_findings: list[AnomalyFinding],
    ev_contradictions: list[ContradictionRecord],
    policy_weights: dict[str, float],
) -> tuple[float, dict[str, float]]:
    """Compute interpretable deterministic + policy-weighted selection score and feature vector."""
    doc_blob = " ".join(
        [
            ef.original_filename or "",
            ef.detected_format or "",
            ef.plain_summary or "",
            ef.extraction_summary or "",
            (ef.extracted_text or "")[:50000],
            " ".join(ev.description for ev in ev_events[:30]),
            " ".join(ent.display_label for ent in ev_entities[:40]),
        ]
    ).lower()

    tok_hits = sum(1 for t in query_tokens if t in doc_blob) if query_tokens else 0
    tok_ratio = (tok_hits / max(1, len(query_tokens))) if query_tokens else 0.0
    tfidf_relevance = round(min(1.0, 0.55 * max(0.0, tfidf_sim) + 0.65 * tok_ratio), 4)

    ent_matches = sum(
        1 for ent in ev_entities
        if any(t in ent.display_label.lower() or t in ent.normalized_value.lower() for t in query_tokens)
    )
    entity_overlap = round(min(1.0, (ent_matches * 0.45) + (min(len(ev_entities), 6) * 0.06)), 4)

    multi_src_entities = [
        ent for ent in ev_entities if len(loads_json(ent.source_evidence_ids_json, [])) >= 2
    ]
    cross_file_corroboration = round(min(1.0, len(multi_src_entities) * 0.28), 4)

    sub_contradictions = [c for c in ev_contradictions if not c.is_formatting_or_tz_only]
    finding_and_conflict_signal = round(
        min(1.0, len(ev_findings) * 0.22 + len(sub_contradictions) * 0.32),
        4,
    )

    if ef.status == "Successfully analysed":
        extraction_completeness = 1.0
    elif ef.status == "Partially analysed":
        extraction_completeness = 0.55
    elif ef.status in {"Uploaded", "Identified", "Processing"}:
        extraction_completeness = 0.2
    else:
        extraction_completeness = 0.15

    if ef.pre_hash_verified and ef.post_hash_verified:
        integrity_verified = 1.0
    elif ef.pre_hash_verified or ef.post_hash_verified:
        integrity_verified = 0.5
    else:
        integrity_verified = 0.0

    ts_events = [ev for ev in ev_events if not ev.is_missing_timestamp]
    temporal_match = round(
        min(1.0, (0.65 if ts_events else 0.0) + (0.35 if any(ev.timezone_info != "UNKNOWN" for ev in ts_events) else 0.0)),
        4,
    )
    device_record_match = round(min(1.0, (0.5 if len(ev_events) > 0 else 0.15) + (0.5 if ef.detected_format != "unknown" else 0.0)), 4)

    features = {
        "tfidf_relevance": tfidf_relevance,
        "entity_overlap": entity_overlap,
        "cross_file_corroboration": cross_file_corroboration,
        "finding_and_conflict_signal": finding_and_conflict_signal,
        "extraction_completeness": extraction_completeness,
        "integrity_verified": integrity_verified,
        "temporal_match": temporal_match,
        "device_record_match": device_record_match,
    }
    logit = float(policy_weights.get("bias", -1.25))
    for fname in BASELINE_FEATURE_ORDER:
        logit += float(policy_weights.get(fname, 0.0)) * features[fname]
    score = round(_sigmoid(logit), 4)
    return score, features


def calibrate_evidence_confidence(
    *,
    case_files: list[EvidenceFile],
    selected_records: list[dict[str, Any]],
    contradictions: list[ContradictionRecord],
    gaps: list[EvidenceGap],
    query_or_task: str,
) -> dict[str, Any]:
    """Module H: Honest confidence calibration anchored on evidence strength & abstention criteria."""
    if not case_files or not selected_records:
        return {
            "confidence_score": 0.12,
            "stance": "insufficient_evidence",
            "stance_label": STANCE_MESSAGES["insufficient_evidence"],
            "abstained": True,
            "source_integrity_score": 0.0,
            "content_truthfulness_note": "No validated evidence records support the requested conclusion.",
            "factors": {
                "relevance": 0.0,
                "source_integrity": 0.0,
                "provenance_completeness": 0.0,
                "independent_corroboration": 0.0,
                "contradictory_evidence_penalty": 0.0,
                "timestamp_reliability": 0.0,
                "missing_information_penalty": 0.5,
                "directness_of_support": 0.0,
            },
            "uncertainty_reasons": ["Zero sufficiently relevant and integrity-verified evidence items matched this inquiry."],
        }

    rel_vals = [float(r.get("relevance_score", 0.0)) for r in selected_records]
    avg_rel = sum(rel_vals) / max(1, len(rel_vals))

    unique_hashes = {r["sha256_hash"] for r in selected_records if r.get("sha256_hash")}
    integrity_hits = sum(1 for r in selected_records if r.get("pre_hash_verified") and r.get("post_hash_verified"))
    source_integrity = round(integrity_hits / max(1, len(selected_records)), 4)

    prov_hits = sum(1 for r in selected_records if r.get("exact_source_reference"))
    provenance_completeness = round(prov_hits / max(1, len(selected_records)), 4)

    corrob_items = sum(1 for r in selected_records if len(r.get("corroborating_evidence", [])) > 0)
    independent_corroboration = round(min(1.0, (max(0, len(unique_hashes) - 1) * 0.3) + (corrob_items / max(1, len(selected_records))) * 0.5), 4)

    selected_id_set = {r["evidence_id"] for r in selected_records}
    sub_conflicts = [
        c for c in contradictions
        if not c.is_formatting_or_tz_only
        and (
            any(str(ref.get("evidence_id")) in selected_id_set for ref in loads_json(c.side_a_references_json, []))
            or any(str(ref.get("evidence_id")) in selected_id_set for ref in loads_json(c.side_b_references_json, []))
        )
    ]
    contradiction_penalty = round(min(0.45, len(sub_conflicts) * 0.16), 4)

    total_events_all = sum(int(r.get("total_event_count", len(r.get("relevant_events", [])))) for r in selected_records)
    known_tz_events_all = sum(int(r.get("known_tz_event_count", 0)) for r in selected_records)
    if total_events_all > 0:
        timestamp_reliability = round(known_tz_events_all / max(1, total_events_all), 4)
    else:
        ts_known = sum(1 for r in selected_records if r.get("relevant_timestamp") and "TZ:UNKNOWN" not in str(r.get("relevant_timestamp")) and "No structured timestamp" not in str(r.get("relevant_timestamp")))
        timestamp_reliability = round(ts_known / max(1, len(selected_records)), 4)

    partial_or_limited = sum(1 for r in selected_records if r.get("evidence_status") in {"Partially analysed", "Unsupported format", "Corrupted", "Encrypted", "Processing failed"})
    high_gaps = [g for g in gaps if g.impact_level == "high" and g.status == "open"]
    missing_penalty = round(min(0.4, partial_or_limited * 0.12 + min(len(high_gaps), 4) * 0.06), 4)

    direct_fact_count = sum(len(r.get("relevant_events", [])) for r in selected_records)
    directness = round(min(1.0, 0.35 + direct_fact_count * 0.06), 4)

    raw_score = (
        0.28 * avg_rel
        + 0.16 * source_integrity
        + 0.14 * provenance_completeness
        + 0.20 * independent_corroboration
        + 0.12 * timestamp_reliability
        + 0.10 * directness
        - contradiction_penalty
        - 0.65 * missing_penalty
    )
    confidence_score = round(max(0.05, min(0.95, raw_score)), 4)

    reasons: list[str] = []
    if len(unique_hashes) < 2:
        reasons.append("Single distinct source hash currently supports selection; independent corroboration is limited.")
    if sub_conflicts:
        reasons.append(f"{len(sub_conflicts)} substantive contradiction(s) affect selected evidence.")
    if partial_or_limited:
        reasons.append(f"{partial_or_limited} selected source(s) have partial or limited extraction.")
    if timestamp_reliability < 0.7:
        reasons.append("One or more selected sources contain missing or TZ:UNKNOWN timestamps.")
    if high_gaps:
        reasons.append(f"{len(high_gaps)} high-impact evidence gap(s) remain open.")

    if avg_rel < 0.25 or (avg_rel < 0.30 and direct_fact_count == 0):
        stance = "insufficient_evidence"
        abstained = True
        if avg_rel < 0.25:
            reasons.append(f"Average query relevance ({avg_rel:.2f}) is below abstention threshold (0.25).")
    elif sub_conflicts and confidence_score < 0.68:
        stance = "conflicting_evidence"
        abstained = False
    elif confidence_score >= 0.68 and len(unique_hashes) >= 2 and not sub_conflicts:
        stance = "sufficient_support"
        abstained = False
    elif confidence_score >= 0.42:
        stance = "partial_support"
        abstained = False
    else:
        stance = "further_investigation_required"
        abstained = False

    return {
        "confidence_score": confidence_score,
        "stance": stance,
        "stance_label": STANCE_MESSAGES[stance],
        "abstained": abstained,
        "source_integrity_score": source_integrity,
        "content_truthfulness_note": (
            "Vault SHA-256 verification establishes file integrity only, NOT truthfulness or completeness of claims inside the file."
        ),
        "factors": {
            "relevance": round(avg_rel, 4),
            "source_integrity": source_integrity,
            "provenance_completeness": provenance_completeness,
            "independent_corroboration": independent_corroboration,
            "contradictory_evidence_penalty": contradiction_penalty,
            "timestamp_reliability": timestamp_reliability,
            "missing_information_penalty": missing_penalty,
            "directness_of_support": directness,
        },
        "uncertainty_reasons": reasons,
    }


def evaluate_and_justify_selection(
    db: Session,
    case_id: str,
    query_or_task: str,
    *,
    task_type: str = "evidence_selection",
    top_k: int = 5,
    actor: str = "Lead Investigator (Local)",
    settings: RuntimeSettings | None = None,
    override_selected_ids: list[str] | None = None,
    policy_weights_override: dict[str, float] | None = None,
    policy_version_override: str | None = None,
    persist: bool = True,
    is_benchmark_run: bool = False,
) -> dict[str, Any]:
    """
    Build a full Module A justification breakdown + Module H confidence calibration
    for evidence selection decisions within one case.
    """
    case_obj = db.query(Case).filter(Case.case_id == case_id).first()
    if not case_obj:
        raise NotFoundError(f"Case '{case_id}' not found.")

    active_policy, policy_weights = get_active_policy(db)
    weights = dict(policy_weights_override) if policy_weights_override else policy_weights
    policy_ver = policy_version_override or active_policy.policy_version
    cfg = settings or load_settings()

    files = db.query(EvidenceFile).filter(EvidenceFile.case_id == case_id).order_by(EvidenceFile.evidence_id.asc()).all()
    events = db.query(InvestigationEvent).filter(InvestigationEvent.case_id == case_id).all()
    entities = db.query(Entity).filter(Entity.case_id == case_id).all()
    findings = db.query(AnomalyFinding).filter(AnomalyFinding.case_id == case_id).all()
    contradictions = db.query(ContradictionRecord).filter(ContradictionRecord.case_id == case_id).all()
    gaps = db.query(EvidenceGap).filter(EvidenceGap.case_id == case_id).order_by(EvidenceGap.priority_score.desc()).all()
    hypotheses = db.query(InvestigationHypothesis).filter(InvestigationHypothesis.case_id == case_id).all()
    challenges = db.query(DevilsAdvocateChallenge).filter(DevilsAdvocateChallenge.case_id == case_id).all()

    query_tokens = tokenize_meaningful(query_or_task)
    events_by_evd: dict[str, list[InvestigationEvent]] = {}
    for ev in events:
        events_by_evd.setdefault(ev.source_evidence_id, []).append(ev)

    entities_by_evd: dict[str, list[Entity]] = {}
    for ent in entities:
        for eid in loads_json(ent.source_evidence_ids_json, []):
            entities_by_evd.setdefault(str(eid), []).append(ent)

    findings_by_evd: dict[str, list[AnomalyFinding]] = {}
    for f in findings:
        for eid in loads_json(f.supporting_evidence_ids_json, []):
            findings_by_evd.setdefault(str(eid), []).append(f)

    contradictions_by_evd: dict[str, list[ContradictionRecord]] = {}
    for c in contradictions:
        seen_c: set[str] = set()
        for ref in loads_json(c.side_a_references_json, []) + loads_json(c.side_b_references_json, []):
            eid = str(ref.get("evidence_id") or "")
            if eid and eid not in seen_c:
                seen_c.add(eid)
                contradictions_by_evd.setdefault(eid, []).append(c)

    tfidf_sims = [0.0] * len(files)
    if files:
        corpus = [
            f"{ef.original_filename} {ef.detected_format} {ef.plain_summary} {(ef.extracted_text or '')[:50000]} "
            + " ".join(ev.description for ev in events_by_evd.get(ef.evidence_id, [])[:30])
            for ef in files
        ]
        try:
            vec = TfidfVectorizer(stop_words="english")
            mat = vec.fit_transform(corpus + [query_or_task])
            tfidf_sims = [float(x) for x in cosine_similarity(mat[-1], mat[:-1]).flatten()]
        except Exception:
            tfidf_sims = [0.0] * len(files)

    scored_rows: list[tuple[EvidenceFile, float, dict[str, float]]] = []
    for idx, ef in enumerate(files):
        sc, feats = score_evidence_candidate(
            ef,
            query_tokens=query_tokens,
            tfidf_sim=tfidf_sims[idx],
            ev_events=events_by_evd.get(ef.evidence_id, []),
            ev_entities=entities_by_evd.get(ef.evidence_id, []),
            ev_findings=findings_by_evd.get(ef.evidence_id, []),
            ev_contradictions=contradictions_by_evd.get(ef.evidence_id, []),
            policy_weights=weights,
        )
        scored_rows.append((ef, sc, feats))

    scored_rows.sort(key=lambda r: (r[1], -len(r[0].evidence_id)), reverse=True)
    threshold = float(weights.get("selection_threshold", 0.42))

    if override_selected_ids is not None:
        override_set = {eid.upper() for eid in override_selected_ids}
        selected_rows = [r for r in scored_rows if r[0].evidence_id.upper() in override_set]
        rejected_rows = [r for r in scored_rows if r[0].evidence_id.upper() not in override_set]
    else:
        selected_rows = [r for r in scored_rows if r[1] >= threshold][:top_k]
        if not selected_rows and scored_rows:
            # Do not blindly force irrelevant files if query is unrelated, keep only if reasonable signal
            top_row = scored_rows[0]
            if top_row[2]["tfidf_relevance"] >= 0.20 or top_row[2]["entity_overlap"] >= 0.25 or not query_tokens:
                selected_rows = [top_row]
        sel_ids = {r[0].evidence_id for r in selected_rows}
        rejected_rows = [r for r in scored_rows if r[0].evidence_id not in sel_ids]

    selected_id_set = {r[0].evidence_id for r in selected_rows}
    selected_cards: list[dict[str, Any]] = []
    rejected_cards: list[dict[str, Any]] = []
    directly_extracted_facts: list[str] = []
    deterministic_findings: list[str] = []
    ai_interpretations: list[str] = []
    unverified_hypotheses: list[str] = []

    for ef, sc, feats in selected_rows:
        ev_events = events_by_evd.get(ef.evidence_id, [])
        ev_entities = entities_by_evd.get(ef.evidence_id, [])
        ev_findings = findings_by_evd.get(ef.evidence_id, [])
        ev_ctrs = contradictions_by_evd.get(ef.evidence_id, [])

        # Corroborating files via shared entities (distinct SHA-256)
        corrob_ids: list[str] = []
        for ent in ev_entities:
            for other_id in loads_json(ent.source_evidence_ids_json, []):
                if other_id != ef.evidence_id and other_id not in corrob_ids:
                    other_ef = next((x for x in files if x.evidence_id == other_id), None)
                    if other_ef and other_ef.sha256_hash != ef.sha256_hash:
                        corrob_ids.append(other_id)

        contra_list = [
            {
                "contradiction_id": c.contradiction_id,
                "title": c.title,
                "is_formatting_or_tz_only": c.is_formatting_or_tz_only,
                "other_evidence_ids": [
                    str(ref.get("evidence_id"))
                    for ref in (loads_json(c.side_a_references_json, []) + loads_json(c.side_b_references_json, []))
                    if str(ref.get("evidence_id") or "") not in {"", ef.evidence_id}
                ],
            }
            for c in ev_ctrs
        ]

        ts_sample = None
        if ev_events:
            ev0 = ev_events[0]
            ts_sample = ev0.timestamp_normalized or ev0.timestamp_original
            if ev0.timezone_info == "UNKNOWN" and ts_sample:
                ts_sample = f"{ts_sample} (TZ:UNKNOWN)"

        src_loc = ev_events[0].source_location if ev_events and ev_events[0].source_location else "extracted_text"
        extracted_excerpt = _extract_relevant_excerpt(ef, query_tokens, max_len=260)
        known_tz_count = sum(1 for ev in ev_events if not ev.is_missing_timestamp and ev.timezone_info != "UNKNOWN")
        unknown_tz_count = sum(1 for ev in ev_events if not ev.is_missing_timestamp and ev.timezone_info == "UNKNOWN")
        missing_ts_count = sum(1 for ev in ev_events if ev.is_missing_timestamp)

        reasons = []
        if feats["tfidf_relevance"] >= 0.35:
            reasons.append(f"High textual/concept match with query ({feats['tfidf_relevance']:.2f})")
        if feats["entity_overlap"] >= 0.30:
            reasons.append("Shares key investigated entities/identifiers")
        if corrob_ids:
            reasons.append(f"Corroborated independently across {len(corrob_ids)} other file(s)")
        if ev_findings or ev_ctrs:
            reasons.append(f"Linked to {len(ev_findings)} analytical finding(s) and {len(ev_ctrs)} contradiction(s)")
        if not reasons:
            reasons.append("Highest available evidence match under active policy scoring")

        integrity_status = (
            "Verified (pre & post SHA-256 matched vault)"
            if ef.pre_hash_verified and ef.post_hash_verified
            else ("Partial hash check" if ef.pre_hash_verified or ef.post_hash_verified else "Unverified integrity")
        )
        uncert = []
        if ef.status != "Successfully analysed":
            uncert.append(f"File analysis status is '{ef.status}'.")
        if ef.is_duplicate_of:
            uncert.append(f"Duplicate binary SHA-256 of {ef.is_duplicate_of}; not independent corroboration.")
        if not ev_events:
            uncert.append("No structured timeline events extracted; relying on document text/metadata.")
        if any(not c["is_formatting_or_tz_only"] for c in contra_list):
            uncert.append("Subject to substantive contradiction(s) with other records.")

        card = {
            "evidence_id": ef.evidence_id,
            "original_filename": ef.original_filename,
            "evidence_type": ef.detected_format,
            "evidence_status": ef.status,
            "sha256_hash": ef.sha256_hash,
            "pre_hash_verified": ef.pre_hash_verified,
            "post_hash_verified": ef.post_hash_verified,
            "source_device_or_record": extract_source_device_label(ef),
            "associated_case_id": ef.case_id,
            "relevant_timestamp": ts_sample or "No structured timestamp extracted",
            "total_event_count": len(ev_events),
            "known_tz_event_count": known_tz_count,
            "unknown_tz_event_count": unknown_tz_count,
            "missing_ts_event_count": missing_ts_count,
            "extracted_information": extracted_excerpt,
            "related_entities": [
                {"entity_id": ent.entity_id, "entity_type": ent.entity_type, "label": ent.display_label}
                for ent in ev_entities[:10]
            ],
            "relevant_events": [
                {
                    "event_id": ev.event_id,
                    "timestamp": ev.timestamp_normalized or ev.timestamp_original,
                    "timezone_info": ev.timezone_info,
                    "source_location": ev.source_location,
                    "description": ev.description[:200],
                }
                for ev in ev_events[:6]
            ],
            "supporting_findings": [
                {"finding_id": f.finding_id, "severity": f.severity, "title": f.title, "status": f.verification_status}
                for f in ev_findings[:5]
            ],
            "exact_source_reference": f"[{ef.evidence_id} | {src_loc}]",
            "reason_for_selection": "; ".join(reasons),
            "relevance_to_investigation": round(sc, 4),
            "relevance_score": round(feats["tfidf_relevance"], 4),
            "feature_vector": feats,
            "integrity_verification_status": integrity_status,
            "source_integrity_vs_truthfulness_note": "SHA-256 proves file bytes were not altered after ingestion; extracted statements remain subject to corroboration.",
            "corroborating_evidence": corrob_ids[:8],
            "contradictory_evidence": contra_list[:5],
            "confidence_and_uncertainty": " ".join(uncert) if uncert else "Extracted cleanly with verified vault hash; verify against case context.",
            "epistemic_classification": "EXTRACTED_FACT",
        }
        selected_cards.append(card)
        directly_extracted_facts.append(f"[{ef.evidence_id} | {src_loc}] {extracted_excerpt[:220]}")
        for f in ev_findings[:3]:
            deterministic_findings.append(f"[{f.finding_id} | {ef.evidence_id} | {f.verification_status}] {f.title}")

    total_rejected_count = len(rejected_rows)
    rejected_truncated = total_rejected_count > 20
    selected_sha_set = {r[0].sha256_hash for r in selected_rows}
    for ef, sc, feats in rejected_rows[:20]:
        ev_events = events_by_evd.get(ef.evidence_id, [])
        ev_ctrs = contradictions_by_evd.get(ef.evidence_id, [])
        if ef.is_duplicate_of or ef.sha256_hash in selected_sha_set:
            rej_cat = "duplicated"
            reason = f"Shares identical SHA-256 digest with selected/prior evidence ({ef.is_duplicate_of or 'selected set'}); excluded to prevent double-counting."
            additional_needed = "Only promote if original filename, path, or acquisition chain provides unique custody provenance."
        elif ef.status in {"Corrupted", "Unsupported format", "Encrypted", "Processing failed"}:
            rej_cat = "incomplete"
            reason = f"Extraction incomplete ({ef.status}): {ef.error_message or ef.plain_summary[:160]}."
            additional_needed = "Decryption key, repaired container, or alternate acquisition copy needed to extract usable records."
        elif feats["tfidf_relevance"] < 0.12 and feats["entity_overlap"] < 0.18:
            rej_cat = "irrelevant"
            reason = f"Minimal topical or entity alignment to '{query_or_task[:80]}' (relevance {feats['tfidf_relevance']:.2f}); not deemed false."
            additional_needed = "Become relevant if investigator links its device, timeframe, or actors to the active inquiry."
        elif any(not c.is_formatting_or_tz_only for c in ev_ctrs):
            rej_cat = "lower_priority_conflicting"
            reason = f"Lower overall rank ({sc:.2f}) and contains unresolved conflict with higher-ranked sources; not automatically false."
            additional_needed = "Additional corroborating device logs or clock-offset calibration to resolve conflict."
        else:
            rej_cat = "weakly_correlated" if sc < threshold else "lower_priority"
            reason = f"Ranked below selected top-{top_k} items (score {sc:.2f} vs threshold {threshold:.2f}); weak or indirect correlation."
            additional_needed = "Direct entity identifiers, matching timestamp window, or investigator pointer linking it to key events."

        rejected_cards.append(
            {
                "evidence_id": ef.evidence_id,
                "original_filename": ef.original_filename,
                "evidence_type": ef.detected_format,
                "evidence_status": ef.status,
                "reason_not_selected": reason,
                "rejection_category": rej_cat,
                "conflicts_with_other_sources": [c.contradiction_id for c in ev_ctrs],
                "what_would_make_relevant": additional_needed,
                "score": round(sc, 4),
                "feature_vector": feats,
                "epistemic_note": "Not selected for top context; non-selection does NOT mark evidence as false.",
            }
        )

    for h in hypotheses[:3]:
        unverified_hypotheses.append(f"[{h.hypothesis_id} | {h.assessment_level} ({h.confidence:.0%})] {h.title}")
    for ch in challenges[:2]:
        unverified_hypotheses.append(f"[{ch.challenge_id} | Challenge] {ch.title}: {ch.alternative_explanation[:120]}")

    confidence = calibrate_evidence_confidence(
        case_files=files,
        selected_records=selected_cards,
        contradictions=contradictions,
        gaps=gaps,
        query_or_task=query_or_task,
    )

    if selected_cards:
        sel_ids_str = ", ".join(f"[{c['evidence_id']}]" for c in selected_cards)
        det_narrative = (
            f"Selected {len(selected_cards)} evidence item(s) ({sel_ids_str}) out of {len(files)} file(s) in {case_id} "
            f"under policy {policy_ver}. Stance: {confidence['stance_label']} (calibrated confidence {confidence['confidence_score']:.0%})."
        )
    else:
        det_narrative = f"Abstaining for {case_id}: {confidence['stance_label']}"

    ai_text = det_narrative
    ai_citation_validation: dict[str, Any] = {"cited_ids_valid": True, "rejected_references": [], "sanitized": False}
    if selected_cards and cfg.ai_provider != "deterministic":
        provider = get_ai_provider(cfg)
        health = provider.check_health(cfg)
        if health.available:
            ai_res = provider.generate_grounded_summary(
                cfg,
                question=f"Justify why {', '.join(c['evidence_id'] for c in selected_cards)} answer: {query_or_task}",
                facts=directly_extracted_facts[:8],
                findings=deterministic_findings[:6],
                hypotheses=unverified_hypotheses[:4],
                max_tokens=256,
            )
            if ai_res.ok and ai_res.text:
                valid_locs: dict[str, set[str]] = {}
                for ev in events:
                    if ev.source_location:
                        valid_locs.setdefault(ev.source_evidence_id, set()).add(ev.source_location)
                cv = validate_citations_and_claims(
                    ai_res.text,
                    valid_evidence_ids={ef.evidence_id for ef in files},
                    valid_finding_ids={f.finding_id for f in findings},
                    valid_contradiction_ids={c.contradiction_id for c in contradictions},
                    valid_hypothesis_ids={h.hypothesis_id for h in hypotheses},
                    valid_challenge_ids={ch.challenge_id for ch in challenges},
                    valid_gap_ids={g.gap_id for g in gaps},
                    grounded_facts=directly_extracted_facts[:8],
                    citations=[
                        {"evidence_id": c["evidence_id"], "source_location": "extracted_text"}
                        for c in selected_cards
                    ],
                    abstained=bool(confidence["abstained"]),
                    valid_source_locations_by_evd=valid_locs,
                )
                rejected_refs = cv.get("rejected_references", [])
                if rejected_refs:
                    sanitized = _sanitize_invalid_refs(ai_res.text, rejected_refs)
                    ai_text = f"{sanitized}\n[Citation Guard: removed unverified reference(s): {', '.join(rejected_refs)}]"
                    ai_citation_validation = {
                        "cited_ids_valid": False,
                        "rejected_references": rejected_refs,
                        "sanitized": True,
                    }
                else:
                    ai_text = ai_res.text
                    ai_citation_validation = {
                        "cited_ids_valid": bool(cv.get("cited_ids_valid", True)),
                        "rejected_references": [],
                        "sanitized": False,
                    }
    ai_interpretations.append(ai_text)

    now_iso = datetime.now(timezone.utc).isoformat()
    decision_id = f"ESEL-{uuid.uuid4().hex[:10].upper()}"
    details_payload = {
        "selected": selected_cards,
        "rejected": rejected_cards,
        "total_rejected_count": total_rejected_count,
        "rejected_truncated": rejected_truncated,
        "ai_citation_validation": ai_citation_validation,
        "epistemic_separation": {
            "directly_extracted_facts": directly_extracted_facts,
            "deterministic_analytical_findings": list(dict.fromkeys(deterministic_findings)),
            "ai_interpretations": ai_interpretations,
            "unverified_hypotheses": unverified_hypotheses,
        },
        "summary_explanation": det_narrative,
    }
    initial_snapshot = {
        "decision_id": decision_id,
        "case_id": case_id,
        "policy_version": policy_ver,
        "selected_evidence_ids": [c["evidence_id"] for c in selected_cards],
        "rejected_evidence_ids": [c["evidence_id"] for c in rejected_cards],
        "total_rejected_count": total_rejected_count,
        "summary_explanation": det_narrative,
        "confidence_assessment": confidence,
        "captured_at": now_iso,
    }

    if persist:
        rec = EvidenceSelectionDecision(
            decision_id=decision_id,
            case_id=case_id,
            task_type=task_type,
            query_or_task=query_or_task,
            selected_evidence_ids_json=json.dumps([c["evidence_id"] for c in selected_cards]),
            rejected_evidence_ids_json=json.dumps([c["evidence_id"] for c in rejected_cards]),
            decision_details_json=json.dumps(details_payload),
            initial_snapshot_json=json.dumps(initial_snapshot),
            confidence_assessment_json=json.dumps(confidence),
            policy_version=policy_ver,
            iteration_count=1,
            reasoning_loops=0,
            completion_status="abstained" if confidence["abstained"] else "completed",
            abstention_reason=confidence["stance_label"] if confidence["abstained"] else None,
            is_benchmark_run=is_benchmark_run,
            created_by=actor,
        )
        db.add(rec)
        db.flush()

        # Record initial pass cleanly (is_initial_pass=True, counts_as_correction_loop=False per Module J)
        init_iter = ReasoningCorrectionIteration(
            iteration_id=f"RITER-{uuid.uuid4().hex[:10].upper()}",
            decision_id=decision_id,
            case_id=case_id,
            task_type=task_type,
            feedback_id=None,
            iteration_number=0,
            workflow_stage="justify",
            is_initial_pass=True,
            counts_as_correction_loop=False,
            trigger_reason="Initial evidence examination pass",
            identified_gap="",
            reconsidered_evidence_json=json.dumps([c["evidence_id"] for c in selected_cards]),
            what_changed="Initial selection generated",
            why_better_supported=det_narrative,
            selected_evidence_after_json=json.dumps([c["evidence_id"] for c in selected_cards]),
            previous_conclusion_json="{}",
            revised_conclusion_json=json.dumps(initial_snapshot),
            validation_passed=not confidence["abstained"],
            validation_checks_json=json.dumps({"selected_count": len(selected_cards), "policy_version": policy_ver}),
            internal_reward_signal=0.75 if selected_cards and not confidence["abstained"] else 0.45,
            reward_breakdown_json=json.dumps({"initial_selection": True}),
            escalated_human_review=confidence["stance"] in {"conflicting_evidence", "further_investigation_required"},
            stopped_reason="initial_pass_completed",
        )
        db.add(init_iter)
        record_audit(
            db,
            actor=actor,
            action="EVIDENCE_SELECTION_JUSTIFIED",
            case_id=case_id,
            details={"decision_id": decision_id, "selected": len(selected_cards), "rejected": total_rejected_count, "policy": policy_ver},
        )
        db.commit()

    return {
        "decision_id": decision_id,
        "case_id": case_id,
        "task_type": task_type,
        "query_or_task": query_or_task,
        "policy_version": policy_ver,
        "selected_evidence": selected_cards,
        "rejected_alternatives": rejected_cards,
        "total_rejected_count": total_rejected_count,
        "rejected_truncated": rejected_truncated,
        "ai_citation_validation": ai_citation_validation,
        "initial_snapshot": initial_snapshot,
        "has_been_revised": False,
        "epistemic_separation": details_payload["epistemic_separation"],
        "confidence_assessment": confidence,
        "summary_explanation": det_narrative,
        "iteration_count": 1,
        "reasoning_loops": 0,
        "completion_status": "abstained" if confidence["abstained"] else "completed",
        "created_at": now_iso,
    }


def serialize_decision(rec: EvidenceSelectionDecision) -> dict[str, Any]:
    details = loads_json(rec.decision_details_json, {})
    conf = loads_json(rec.confidence_assessment_json, {})
    rejected = details.get("rejected", [])
    initial_snap = loads_json(rec.initial_snapshot_json, {})
    return {
        "decision_id": rec.decision_id,
        "case_id": rec.case_id,
        "task_type": rec.task_type,
        "query_or_task": rec.query_or_task,
        "policy_version": rec.policy_version,
        "selected_evidence": details.get("selected", []),
        "rejected_alternatives": rejected,
        "total_rejected_count": int(details.get("total_rejected_count", len(rejected))),
        "rejected_truncated": bool(details.get("rejected_truncated", False)),
        "ai_citation_validation": details.get("ai_citation_validation", {"cited_ids_valid": True, "rejected_references": [], "sanitized": False}),
        "initial_snapshot": initial_snap,
        "has_been_revised": bool(rec.reasoning_loops and rec.reasoning_loops > 0),
        "epistemic_separation": details.get("epistemic_separation", {}),
        "confidence_assessment": conf,
        "summary_explanation": details.get("summary_explanation", ""),
        "iteration_count": rec.iteration_count,
        "reasoning_loops": rec.reasoning_loops,
        "completion_status": rec.completion_status,
        "abstention_reason": rec.abstention_reason,
        "created_by": rec.created_by,
        "created_at": rec.created_at.isoformat() if rec.created_at else None,
        "updated_at": rec.updated_at.isoformat() if rec.updated_at else None,
    }
