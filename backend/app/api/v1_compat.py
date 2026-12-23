"""Additive /api/v1 compatibility router aligned with Laptop 2 CaseWeaveAdapter (v1.0.0).

All existing /api/* V2 routes remain untouched. This router maps CASEWEAVE V2 database
models and intelligence engines onto the frozen Laptop 2 adapter contract shapes.
"""

from __future__ import annotations

import json
import uuid
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..config import load_settings
from ..core.audit import record_audit
from ..core.errors import NotFoundError, ValidationError
from ..database import get_db
from ..intelligence.assistant import check_local_ollama_status
from ..intelligence.contradiction_engine import detect_case_contradictions
from ..intelligence.devils_advocate_engine import generate_devils_advocate_challenges
from ..intelligence.evidence_shadow_engine import detect_evidence_shadows
from ..intelligence.hypothesis_engine import generate_competing_hypotheses
from ..intelligence.simulation_engine import (
    VALID_SIMULATION_TYPES,
    compute_robustness_report,
    generate_simulation_scenarios,
    render_robustness_markdown,
    run_crash_test_simulation,
)
from ..models import (
    AnomalyFinding,
    AuditLog,
    Case,
    ContradictionRecord,
    DevilsAdvocateChallenge,
    Entity,
    EntityResolutionProposal,
    EvidenceFile,
    EvidenceGap,
    InvestigationEvent,
    InvestigationHypothesis,
    InvestigatorReview,
    RelationshipEdge,
    SimulationRun,
)
from ..schemas import (
    V1ChallengeReviewRequest,
    V1ContradictionReviewRequest,
    V1HypothesisReviewRequest,
    V1SimulationRunRequest,
)
from .routes import get_actor


router = APIRouter(prefix="/api/v1", tags=["v1-compat"])


_FORMAT_TO_SOURCE_TYPE = {
    "pcap": "NETWORK_LOG",
    "pcapng": "NETWORK_LOG",
    "log": "NETWORK_LOG",
    "csv": "FINANCIAL_LEDGER",
    "xlsx": "FINANCIAL_LEDGER",
    "xls": "FINANCIAL_LEDGER",
    "txt": "WITNESS_STATEMENT",
    "pdf": "WITNESS_STATEMENT",
    "docx": "WITNESS_STATEMENT",
    "eml": "EMAIL_HEADER",
    "mbox": "EMAIL_HEADER",
    "msg": "EMAIL_HEADER",
    "jpg": "CCTV_METADATA",
    "jpeg": "CCTV_METADATA",
    "png": "CCTV_METADATA",
    "mp4": "CCTV_METADATA",
    "sqlite": "DEVICE_ARTIFACT",
    "plist": "DEVICE_ARTIFACT",
    "evtx": "DEVICE_ARTIFACT",
    "vcf": "DEVICE_ARTIFACT",
    "json": "DEVICE_ARTIFACT",
}

_ENTITY_TYPE_TO_V1 = {
    "person": "PERSON",
    "device_id": "DEVICE",
    "account_id": "ACCOUNT",
    "ip": "IP_ADDRESS",
    "organization": "ORGANIZATION",
    "phone": "ACCOUNT",
    "email": "ACCOUNT",
    "username": "ACCOUNT",
    "vehicle_reg": "DEVICE",
    "location": "ORGANIZATION",
    "url": "IP_ADDRESS",
}

_SEVERITY_TO_V1 = {
    "High priority": "HIGH",
    "Medium priority": "MEDIUM",
    "Requires verification": "MEDIUM",
    "Low priority": "LOW",
    "Information": "LOW",
}

_HYP_STATUS_TO_V1 = {
    "active": "ACTIVE",
    "investigator_confirmed": "RETAINED",
    "investigator_rejected": "REJECTED",
    "needs_verification": "NEEDS_EVIDENCE",
}

_CHG_STATUS_TO_V1 = {
    "open": "OPEN",
    "investigator_acknowledged": "ACCEPTED",
    "mitigated": "ACCEPTED",
    "dismissed": "REJECTED",
    "requires_verification": "REQUIRES_VERIFICATION",
}

_CHG_STATUS_FROM_V1 = {
    "OPEN": "open",
    "ACCEPTED": "investigator_acknowledged",
    "REJECTED": "dismissed",
    "REQUIRES_VERIFICATION": "requires_verification",
}

_CTR_STATUS_TO_V1 = {
    "unresolved": "UNRESOLVED",
    "under_review": "UNDER_REVIEW",
    "resolved_verified": "RESOLVED",
    "resolved_timezone_or_format": "RESOLVED",
    "dismissed": "DISMISSED",
}

_CTR_STATUS_FROM_V1 = {
    "UNRESOLVED": "unresolved",
    "UNDER_REVIEW": "under_review",
    "RESOLVED": "resolved_verified",
    "DISMISSED": "dismissed",
}

_SIM_TYPE_TO_V1 = {
    "source_removal": "SOURCE_REMOVAL",
    "timestamp_uncertainty": "TIMESTAMP_UNCERTAINTY",
    "identity_uncertainty": "IDENTITY_UNCERTAINTY",
    "hypothesis_comparison": "ALTERNATIVE_HYPOTHESIS_COMPARISON",
}

_SIM_TYPE_FROM_V1 = {
    "SOURCE_REMOVAL": "source_removal",
    "source_removal": "source_removal",
    "TIMESTAMP_UNCERTAINTY": "timestamp_uncertainty",
    "timestamp_uncertainty": "timestamp_uncertainty",
    "IDENTITY_UNCERTAINTY": "identity_uncertainty",
    "identity_uncertainty": "identity_uncertainty",
    "ALTERNATIVE_HYPOTHESIS_COMPARISON": "hypothesis_comparison",
    "HYPOTHESIS_COMPARISON": "hypothesis_comparison",
    "hypothesis_comparison": "hypothesis_comparison",
}


def _require_case(db: Session, case_id: str) -> Case:
    case_obj = db.query(Case).filter(Case.case_id == case_id).first()
    if not case_obj:
        raise NotFoundError(f"Case '{case_id}' not found.")
    return case_obj


def _ensure_case_intelligence(db: Session, case_id: str) -> None:
    """Lazily populate contradictions, shadows, hypotheses, and challenges if files exist."""
    if db.query(EvidenceFile).filter(EvidenceFile.case_id == case_id).count() == 0:
        return
    dirty = False
    if db.query(ContradictionRecord).filter(ContradictionRecord.case_id == case_id).count() == 0:
        detect_case_contradictions(db, case_id)
        dirty = True
    if db.query(EvidenceGap).filter(EvidenceGap.case_id == case_id).count() == 0:
        detect_evidence_shadows(db, case_id)
        dirty = True
    if db.query(InvestigationHypothesis).filter(InvestigationHypothesis.case_id == case_id).count() == 0:
        generate_competing_hypotheses(db, case_id)
        dirty = True
    if db.query(DevilsAdvocateChallenge).filter(DevilsAdvocateChallenge.case_id == case_id).count() == 0:
        generate_devils_advocate_challenges(db, case_id)
        dirty = True
    if dirty:
        db.commit()


def _ref_ids(raw_json: str | None) -> list[str]:
    items = json.loads(raw_json or "[]")
    out: list[str] = []
    seen: set[str] = set()
    for item in items:
        eid = str(item.get("evidence_id") if isinstance(item, dict) else item or "")
        if eid and eid not in seen:
            seen.add(eid)
            out.append(eid)
    return out


def _map_evidence(
    ef: EvidenceFile,
    *,
    entities_by_ev: dict[str, list[str]],
    corrob_by_ev: dict[str, list[str]],
    events_by_ev: dict[str, list[InvestigationEvent]],
) -> dict[str, Any]:
    warnings = json.loads(ef.warnings_json or "[]")
    limitations = json.loads(ef.limitations_json or "[]")
    evs = events_by_ev.get(ef.evidence_id, [])
    first_ts = next((e.timestamp_normalized or e.timestamp_original for e in evs if not e.is_missing_timestamp), None)
    tz_note = next((e.timezone_info for e in evs if e.timezone_info), "UNKNOWN")
    is_complete = ef.status == "Successfully analysed" and not limitations and not ef.error_message
    if ef.extension_mismatch or ef.status in {"Corrupted", "Processing failed"}:
        tier = "LOW"
    elif ef.status == "Successfully analysed" and corroborated_count(corrob_by_ev.get(ef.evidence_id, [])) >= 1:
        tier = "HIGH"
    elif ef.status in {"Successfully analysed", "Partially analysed"}:
        tier = "MEDIUM"
    else:
        tier = "UNVERIFIED"

    return {
        "evidenceId": ef.evidence_id,
        "caseId": ef.case_id,
        "sourceType": _FORMAT_TO_SOURCE_TYPE.get((ef.detected_format or "").lower(), "DEVICE_ARTIFACT"),
        "sourceSystem": f"CASEWEAVE Vault ({(ef.detected_format or 'unknown').upper()})",
        "title": ef.original_filename,
        "summary": ef.plain_summary or ef.extraction_summary or ef.original_filename,
        "hashSha256": ef.sha256_hash,
        "reliabilityTier": tier,
        "corroboratedBy": sorted(set(corrob_by_ev.get(ef.evidence_id, []))),
        "entityIds": entities_by_ev.get(ef.evidence_id, []),
        "claimedTimestamp": first_ts,
        "timezoneNote": tz_note,
        "isComplete": is_complete,
        "missingFields": limitations or warnings,
        "epistemicClass": "EXTRACTED_FACT",
        "isSynthetic": bool(ef.is_synthetic),
        "collectedAt": (ef.acquired_at or ef.uploaded_at or datetime.now(timezone.utc)).isoformat(),
        "status": ef.status,
        "fileSize": ef.file_size,
        "detectedFormat": ef.detected_format,
        "warnings": warnings,
        "limitations": limitations,
    }


def corroborated_count(items: list[str]) -> int:
    return len(set(items))


def _build_evidence_lookup(db: Session, case_id: str) -> tuple[list[EvidenceFile], dict[str, dict[str, Any]], dict[str, list[str]], dict[str, list[str]]]:
    files = db.query(EvidenceFile).filter(EvidenceFile.case_id == case_id).order_by(EvidenceFile.uploaded_at.desc()).all()
    entities = db.query(Entity).filter(Entity.case_id == case_id).all()
    events = db.query(InvestigationEvent).filter(InvestigationEvent.case_id == case_id).all()

    entities_by_ev: dict[str, list[str]] = defaultdict(list)
    corrob_by_ev: dict[str, list[str]] = defaultdict(list)
    for ent in entities:
        eids = json.loads(ent.source_evidence_ids_json or "[]")
        for eid in eids:
            entities_by_ev[eid].append(ent.entity_id)
            for other in eids:
                if other != eid:
                    corrob_by_ev[eid].append(other)

    events_by_ev: dict[str, list[InvestigationEvent]] = defaultdict(list)
    for ev in events:
        events_by_ev[ev.source_evidence_id].append(ev)

    mapped = [
        _map_evidence(ef, entities_by_ev=entities_by_ev, corrob_by_ev=corrob_by_ev, events_by_ev=events_by_ev)
        for ef in files
    ]
    return files, {m["evidenceId"]: m for m in mapped}, entities_by_ev, events_by_ev


def _map_hypothesis(
    h: InvestigationHypothesis,
    ev_map: dict[str, dict[str, Any]],
    findings: list[AnomalyFinding],
    *,
    is_synth: bool,
) -> dict[str, Any]:
    supp_ids = _ref_ids(h.supporting_evidence_json)
    contra_ids = _ref_ids(h.contradicting_evidence_json)
    rel_eids = set(supp_ids) | set(contra_ids)
    dep_findings = [
        f.finding_id
        for f in findings
        if rel_eids.intersection(set(json.loads(f.supporting_evidence_ids_json or "[]")))
    ]
    v1_status = _HYP_STATUS_TO_V1.get(h.status, "ACTIVE")
    missing = json.loads(h.missing_evidence_json or "[]")
    questions = json.loads(h.unresolved_questions_json or "[]")
    return {
        "hypothesisId": h.hypothesis_id,
        "caseId": h.case_id,
        "title": h.title,
        "narrative": h.description,
        "status": v1_status,
        "rejectionReason": h.review_notes if v1_status == "REJECTED" else None,
        "version": int(h.version or 1),
        "supportingEvidenceIds": supp_ids,
        "contradictingEvidenceIds": contra_ids,
        "supportingEvidence": [ev_map[eid] for eid in supp_ids if eid in ev_map],
        "contradictingEvidence": [ev_map[eid] for eid in contra_ids if eid in ev_map],
        "dependentFindingIds": dep_findings,
        "assumptions": json.loads(h.assumptions_json or "[]"),
        "missingEvidence": missing,
        "unresolvedQuestions": questions,
        "distinguishingEvidenceNeeded": questions or missing,
        "confidence": float(h.confidence),
        "assessmentLevel": h.assessment_level,
        "assessmentMethodology": h.assessment_methodology,
        "reviewedBy": h.reviewed_by,
        "reviewedAt": h.reviewed_at.isoformat() if h.reviewed_at else None,
        "epistemicClass": "INVESTIGATOR_APPROVED" if v1_status == "RETAINED" else "UNVERIFIED_HYPOTHESIS",
        "isSynthetic": is_synth,
    }


def _map_challenge(
    ch: DevilsAdvocateChallenge,
    ev_map: dict[str, dict[str, Any]],
    hyps_by_ev: dict[str, list[str]],
    *,
    is_synth: bool,
) -> dict[str, Any]:
    assoc_ids = _ref_ids(ch.affected_evidence_references_json)
    target_hyps: list[str] = [ch.target_id] if ch.target_type == "hypothesis" else []
    for eid in assoc_ids:
        for hid in hyps_by_ev.get(eid, []):
            if hid not in target_hyps:
                target_hyps.append(hid)
    v1_status = _CHG_STATUS_TO_V1.get(ch.status, "OPEN")
    return {
        "challengeId": ch.challenge_id,
        "caseId": ch.case_id,
        "challengeType": (ch.challenge_category or "alternative_explanation").upper(),
        "severity": _SEVERITY_TO_V1.get(ch.severity, "MEDIUM"),
        "title": ch.title,
        "description": ch.challenge_statement,
        "alternativeExplanation": ch.alternative_explanation,
        "targetType": ch.target_type,
        "targetId": ch.target_id,
        "targetHypothesisIds": target_hyps,
        "associatedEvidenceIds": assoc_ids,
        "associatedEvidence": [ev_map[eid] for eid in assoc_ids if eid in ev_map],
        "affectedFindingIds": json.loads(ch.affected_finding_ids_json or "[]"),
        "recommendedVerification": json.loads(ch.verification_questions_json or "[]"),
        "status": v1_status,
        "resolutionReason": ch.resolution_notes or None,
        "reviewedBy": ch.reviewed_by,
        "reviewedAt": ch.reviewed_at.isoformat() if ch.reviewed_at else None,
        "epistemicClass": "INVESTIGATOR_APPROVED" if v1_status == "ACCEPTED" else "DETERMINISTIC_FINDING",
        "isSynthetic": is_synth,
    }


def _map_contradiction(c: ContradictionRecord, ev_map: dict[str, dict[str, Any]], *, is_synth: bool) -> dict[str, Any]:
    refs_a = json.loads(c.side_a_references_json or "[]")
    refs_b = json.loads(c.side_b_references_json or "[]")
    side_a_ids = _ref_ids(c.side_a_references_json)
    side_b_ids = _ref_ids(c.side_b_references_json)
    v1_status = _CTR_STATUS_TO_V1.get(c.resolution_status, "UNRESOLVED")
    is_tx = c.contradiction_type == "transcript_statement_conflict"
    has_ocr = any(isinstance(r, dict) and r.get("source_type") == "video_frame_ocr" for r in refs_a + refs_b)
    source_type = "machine_transcript" if is_tx else ("video_frame_ocr" if has_ocr else "recorded_evidence")
    return {
        "contradictionId": c.contradiction_id,
        "caseId": c.case_id,
        "category": (c.contradiction_type or "timestamp_conflict").upper(),
        "severity": _SEVERITY_TO_V1.get(c.severity, "HIGH"),
        "title": c.title,
        "description": c.description,
        "sourceType": source_type,
        "requiresHumanVerification": bool(is_tx or has_ocr or c.severity == "Requires verification" or v1_status == "UNRESOLVED"),
        "sideA": {
            "label": "Side A",
            "detail": c.side_a_summary,
            "evidenceIds": side_a_ids,
            "evidence": [ev_map[eid] for eid in side_a_ids if eid in ev_map],
        },
        "sideB": {
            "label": "Side B",
            "detail": c.side_b_summary,
            "evidenceIds": side_b_ids,
            "evidence": [ev_map[eid] for eid in side_b_ids if eid in ev_map],
        },
        "status": v1_status,
        "resolutionReason": c.resolution_notes or None,
        "reviewedBy": c.reviewed_by,
        "reviewedAt": c.reviewed_at.isoformat() if c.reviewed_at else None,
        "isFormattingOnly": bool(c.is_formatting_or_tz_only),
        "epistemicClass": "INVESTIGATOR_APPROVED" if v1_status in {"RESOLVED", "DISMISSED"} else "DETERMINISTIC_FINDING",
        "isSynthetic": is_synth,
    }


def _map_simulation(s: SimulationRun, *, is_synth: bool) -> dict[str, Any]:
    affected = json.loads(s.affected_findings_json or "{}")
    timeline_cmp = affected.get("timeline_comparison") if isinstance(affected, dict) else None
    results: dict[str, Any] = {
        "disappearedFindings": [{"statement": x} for x in affected.get("disappeared", [])],
        "survivingFindings": [{"statement": x} for x in affected.get("persisted", [])],
        "newlyTriggeredFindings": [{"statement": x} for x in affected.get("newly_triggered", [])],
        "affectedHypotheses": json.loads(s.hypothesis_impacts_json or "[]"),
        "robustnessMetrics": json.loads(s.robustness_metrics_json or "{}"),
        "baselineCounts": json.loads(s.baseline_counts_json or "{}"),
        "simulatedCounts": json.loads(s.simulated_counts_json or "{}"),
    }
    if isinstance(timeline_cmp, dict):
        results.update(timeline_cmp)
    sim_type_v1 = _SIM_TYPE_TO_V1.get(s.simulation_type, s.simulation_type.upper())
    seed_short = (s.reproducible_seed_hash or "000000000000")[:12]
    return {
        "simulationId": s.simulation_id,
        "caseId": s.case_id,
        "simulationType": sim_type_v1,
        "title": f"{sim_type_v1.replace('_', ' ').title()} ({s.simulation_id})",
        "isHypothetical": True,
        "isIsolated": bool(s.is_isolated),
        "originalStateModified": bool(s.original_state_modified),
        "epistemicClass": "SIMULATED_OUTCOME",
        "reproducibilityHash": f"sim-v1-{seed_short}",
        "config": json.loads(s.configuration_json or "{}"),
        "results": results,
        "disclaimer": s.non_evidentiary_disclaimer,
        "createdAt": (s.created_at or datetime.now(timezone.utc)).isoformat(),
        "isSynthetic": is_synth,
    }


def _map_review(r: InvestigatorReview, *, is_synth: bool) -> dict[str, Any]:
    return {
        "reviewId": r.review_id,
        "caseId": r.case_id,
        "targetType": r.target_type.upper(),
        "targetId": r.target_id,
        "action": r.decision,
        "comment": r.notes,
        "reason": r.notes or None,
        "reviewer": r.reviewer,
        "epistemicClass": "INVESTIGATOR_APPROVED",
        "createdAt": (r.created_at or datetime.now(timezone.utc)).isoformat(),
        "isSynthetic": is_synth,
    }


def _hyps_by_evidence(hyps: list[InvestigationHypothesis]) -> dict[str, list[str]]:
    idx: dict[str, list[str]] = defaultdict(list)
    for h in hyps:
        for eid in _ref_ids(h.supporting_evidence_json) + _ref_ids(h.contradicting_evidence_json):
            if h.hypothesis_id not in idx[eid]:
                idx[eid].append(h.hypothesis_id)
    return idx


def _build_v1_entities(db: Session, case_id: str, *, is_synth: bool) -> list[dict[str, Any]]:
    entities = db.query(Entity).filter(Entity.case_id == case_id).order_by(Entity.mention_count.desc()).all()
    edges = db.query(RelationshipEdge).filter(RelationshipEdge.case_id == case_id).all()
    proposals = db.query(EntityResolutionProposal).filter(EntityResolutionProposal.case_id == case_id).all()

    pending_ent_ids = {p.entity_a_id for p in proposals if p.status == "pending"} | {p.entity_b_id for p in proposals if p.status == "pending"}
    confirmed_ent_ids = {p.entity_a_id for p in proposals if p.status == "confirmed_same"} | {p.entity_b_id for p in proposals if p.status == "confirmed_same"}
    rejected_ent_ids = {p.entity_a_id for p in proposals if p.status == "rejected_distinct"} | {p.entity_b_id for p in proposals if p.status == "rejected_distinct"}

    linked_by_ent: dict[str, list[str]] = defaultdict(list)
    for ed in edges:
        if ed.source_node_id in linked_by_ent or ed.source_node_id.startswith("ENT-"):
            if ed.target_node_id.startswith("ENT-") and ed.target_node_id not in linked_by_ent[ed.source_node_id]:
                linked_by_ent[ed.source_node_id].append(ed.target_node_id)
        if ed.target_node_id.startswith("ENT-") and ed.source_node_id.startswith("ENT-"):
            if ed.source_node_id not in linked_by_ent[ed.target_node_id]:
                linked_by_ent[ed.target_node_id].append(ed.source_node_id)

    out: list[dict[str, Any]] = []
    for ent in entities:
        srcs = json.loads(ent.source_evidence_ids_json or "[]")
        if ent.entity_id in pending_ent_ids:
            ver_status = "CONFLICTING_ALIAS"
            id_verified = False
        elif ent.entity_id in confirmed_ent_ids or (len(srcs) >= 2 and ent.entity_id not in rejected_ent_ids):
            ver_status = "VERIFIED"
            id_verified = True
        else:
            ver_status = "UNVERIFIED_LINK"
            id_verified = False
        conf = "STRONG" if len(srcs) >= 3 else ("MODERATE" if len(srcs) == 2 else "WEAK")
        out.append({
            "entityId": ent.entity_id,
            "caseId": ent.case_id,
            "entityType": _ENTITY_TYPE_TO_V1.get(ent.entity_type, "ACCOUNT"),
            "label": ent.display_label,
            "aliases": [ent.normalized_value] if ent.normalized_value and ent.normalized_value != ent.display_label else [],
            "identityVerified": id_verified,
            "verificationStatus": ver_status,
            "linkedEntityIds": linked_by_ent.get(ent.entity_id, []),
            "supportingEvidenceIds": srcs,
            "graphConfidence": conf,
            "notes": f"{ent.mention_count} mention(s) across {len(srcs)} source file(s).",
            "isSynthetic": is_synth,
        })
    return out


@router.get("/health")
def v1_health(db: Session = Depends(get_db)) -> dict[str, Any]:
    settings = load_settings()
    ollama = check_local_ollama_status(settings)
    return {
        "status": "OK",
        "mode": "LAPTOP1_SOVEREIGN_V2",
        "contractVersion": "1.0.0",
        "aiProvider": settings.ai_provider,
        "ollamaAvailable": bool(ollama.get("available")),
        "caseCount": db.query(func.count(Case.case_id)).scalar() or 0,
    }


@router.get("/cases/{case_id}/overview")
def v1_case_overview(case_id: str, db: Session = Depends(get_db), _actor: str = Depends(get_actor)) -> dict[str, Any]:
    case_obj = _require_case(db, case_id)
    _ensure_case_intelligence(db, case_id)
    is_synth = bool(case_obj.is_demo)
    files, _ev_map, _ent_by_ev, _evts_by_ev = _build_evidence_lookup(db, case_id)
    entities = _build_v1_entities(db, case_id, is_synth=is_synth)
    events = db.query(InvestigationEvent).filter(InvestigationEvent.case_id == case_id).order_by(InvestigationEvent.sort_key.asc()).all()
    findings = db.query(AnomalyFinding).filter(AnomalyFinding.case_id == case_id).all()
    hyps = db.query(InvestigationHypothesis).filter(InvestigationHypothesis.case_id == case_id).all()
    challenges = db.query(DevilsAdvocateChallenge).filter(DevilsAdvocateChallenge.case_id == case_id).all()
    contradictions = db.query(ContradictionRecord).filter(ContradictionRecord.case_id == case_id).all()
    gaps = db.query(EvidenceGap).filter(EvidenceGap.case_id == case_id).all()
    sims_count = db.query(func.count(SimulationRun.simulation_id)).filter(SimulationRun.case_id == case_id).scalar() or 0
    revs_count = db.query(func.count(InvestigatorReview.review_id)).filter(InvestigatorReview.case_id == case_id).scalar() or 0

    ent_map = {e["entityId"]: e for e in entities}
    events_by_id = {ev.event_id: ev for ev in events}
    mapped_findings = []
    for f in findings:
        srcs = json.loads(f.supporting_evidence_ids_json or "[]")
        req_ents = sorted({eid for sid in srcs for eid in _ent_by_ev.get(sid, [])})
        dep_evts = [ev.event_id for ev in events if ev.source_evidence_id in srcs][:20]
        mapped_findings.append({
            "findingId": f.finding_id,
            "caseId": f.case_id,
            "statement": f.description or f.title,
            "title": f.title,
            "category": f.category,
            "severity": _SEVERITY_TO_V1.get(f.severity, "MEDIUM"),
            "verificationStatus": f.verification_status,
            "sourceEvidenceIds": srcs,
            "requiredEntityIds": req_ents,
            "dependentEventIds": dep_evts,
            "isSingleSource": len(srcs) == 1,
            "independentCorroborationCount": len(set(srcs)),
            "epistemicClass": "INVESTIGATOR_APPROVED" if f.verification_status == "Confirmed" else "DETERMINISTIC_FINDING",
            "isSynthetic": bool(f.is_synthetic or is_synth),
        })

    ts_conflict_ev_ids = {
        str(ref.get("evidence_id"))
        for c in contradictions
        if c.contradiction_type == "timestamp_conflict" and not c.is_formatting_or_tz_only
        for ref in json.loads(c.side_a_references_json or "[]") + json.loads(c.side_b_references_json or "[]")
        if ref.get("evidence_id")
    }
    mapped_timeline = []
    for ev in events:
        ent_ids = [eid for eid in json.loads(ev.entities_json or "[]") if eid in ent_map]
        mapped_timeline.append({
            "eventId": ev.event_id,
            "caseId": ev.case_id,
            "title": f"{ev.event_type}: {ev.source_location}",
            "description": ev.description,
            "timestamp": ev.timestamp_normalized or ev.timestamp_original or "UNKNOWN",
            "timezone": ev.timezone_info,
            "actorEntityId": ent_ids[0] if ent_ids else None,
            "targetEntityId": ent_ids[1] if len(ent_ids) > 1 else None,
            "evidenceIds": [ev.source_evidence_id],
            "hasTimestampConflict": ev.source_evidence_id in ts_conflict_ev_ids,
            "conflictingEventIds": [],
            "epistemicClass": "EXTRACTED_FACT",
            "isSynthetic": bool(ev.is_synthetic or is_synth),
        })

    _ = events_by_id
    return {
        "adapterMode": "LAPTOP1_HTTP_V2",
        "case": {
            "caseId": case_obj.case_id,
            "title": case_obj.title,
            "summary": case_obj.description,
            "status": case_obj.status.upper(),
            "isSynthetic": is_synth,
            "syntheticNotice": "SYNTHETIC DATASET — GENERATED FOR TESTING/VALIDATION" if is_synth else None,
            "leadInvestigator": case_obj.lead_investigator,
            "createdAt": (case_obj.created_at or datetime.now(timezone.utc)).isoformat(),
            "updatedAt": (case_obj.updated_at or datetime.now(timezone.utc)).isoformat(),
            "contractVersion": "1.0.0",
        },
        "counts": {
            "evidence": len(files),
            "entities": len(entities),
            "events": len(events),
            "findings": len(findings),
            "hypotheses": len(hyps),
            "challenges": len(challenges),
            "contradictions": sum(1 for c in contradictions if not c.is_formatting_or_tz_only),
            "evidenceGaps": len(gaps),
            "simulationsRun": sims_count,
            "reviewsRecorded": revs_count,
        },
        "findings": mapped_findings,
        "entities": entities,
        "timeline": mapped_timeline,
    }


@router.get("/cases/{case_id}/evidence")
def v1_evidence_list(case_id: str, db: Session = Depends(get_db), _actor: str = Depends(get_actor)) -> list[dict[str, Any]]:
    _require_case(db, case_id)
    _files, ev_map, _ent, _evts = _build_evidence_lookup(db, case_id)
    return list(ev_map.values())


@router.get("/cases/{case_id}/hypotheses")
def v1_hypothesis_arena(case_id: str, db: Session = Depends(get_db), _actor: str = Depends(get_actor)) -> dict[str, Any]:
    case_obj = _require_case(db, case_id)
    _ensure_case_intelligence(db, case_id)
    is_synth = bool(case_obj.is_demo)
    _files, ev_map, _ent, _evts = _build_evidence_lookup(db, case_id)
    hyps = db.query(InvestigationHypothesis).filter(InvestigationHypothesis.case_id == case_id).order_by(InvestigationHypothesis.confidence.desc()).all()
    findings = db.query(AnomalyFinding).filter(AnomalyFinding.case_id == case_id).all()
    items = [_map_hypothesis(h, ev_map, findings, is_synth=is_synth) for h in hyps]

    roles: dict[str, dict[str, list[str]]] = defaultdict(lambda: {"supporting": [], "contradicting": []})
    for it in items:
        for eid in it["supportingEvidenceIds"]:
            roles[eid]["supporting"].append(it["hypothesisId"])
        for eid in it["contradictingEvidenceIds"]:
            roles[eid]["contradicting"].append(it["hypothesisId"])

    shared_ev = [
        {"evidenceId": eid, "title": ev_map.get(eid, {}).get("title", eid), "sharedByHypotheses": r["supporting"]}
        for eid, r in roles.items()
        if len(r["supporting"]) > 1
    ]
    conflicting_ev = [
        {"evidenceId": eid, "title": ev_map.get(eid, {}).get("title", eid), "supports": r["supporting"], "contradicts": r["contradicting"]}
        for eid, r in roles.items()
        if r["supporting"] and r["contradicting"]
    ]
    distinguishing = [
        {"hypothesisId": it["hypothesisId"], "requirement": req}
        for it in items
        for req in it["distinguishingEvidenceNeeded"]
    ]
    return {
        "caseId": case_id,
        "hypotheses": items,
        "sharedEvidence": shared_ev,
        "conflictingEvidence": conflicting_ev,
        "distinguishingEvidence": distinguishing,
        "forcesSingleWinner": False,
    }


@router.post("/cases/{case_id}/hypotheses/{hypothesis_id}/review")
def v1_review_hypothesis(
    case_id: str,
    hypothesis_id: str,
    payload: V1HypothesisReviewRequest,
    db: Session = Depends(get_db),
    actor: str = Depends(get_actor),
) -> dict[str, Any]:
    case_obj = _require_case(db, case_id)
    h = db.query(InvestigationHypothesis).filter(
        InvestigationHypothesis.case_id == case_id,
        InvestigationHypothesis.hypothesis_id == hypothesis_id,
    ).first()
    if not h:
        raise NotFoundError(f"Hypothesis '{hypothesis_id}' not found in case '{case_id}'.")

    reviewer = (payload.reviewer or actor).strip() or actor
    prev_status = h.status
    note_text = ""

    if payload.action == "RETAIN":
        h.status = "investigator_confirmed"
        note_text = (payload.comment or "Retained for continued evaluation.").strip()
        h.review_notes = note_text
        h.version = int(h.version or 1) + 1
    elif payload.action == "REJECT":
        if not payload.reason or not payload.reason.strip():
            raise ValidationError("Rejecting a hypothesis requires a non-empty reason.")
        h.status = "investigator_rejected"
        note_text = payload.reason.strip()
        h.review_notes = note_text
        h.version = int(h.version or 1) + 1
    elif payload.action == "REQUEST_EVIDENCE":
        if not payload.requestedEvidence or not payload.requestedEvidence.strip():
            raise ValidationError("Requesting additional evidence requires a non-empty description.")
        missing = json.loads(h.missing_evidence_json or "[]")
        req_text = payload.requestedEvidence.strip()
        missing.append(req_text)
        h.missing_evidence_json = json.dumps(missing)
        h.status = "needs_verification"
        note_text = req_text
        h.review_notes = req_text
        h.version = int(h.version or 1) + 1
    else:  # COMMENT
        if not payload.comment or not payload.comment.strip():
            raise ValidationError("Comment cannot be empty.")
        note_text = payload.comment.strip()
        h.review_notes = note_text

    h.reviewed_by = reviewer
    h.reviewed_at = datetime.now(timezone.utc)

    rev = InvestigatorReview(
        review_id=f"REV-{uuid.uuid4().hex[:8].upper()}",
        case_id=case_id,
        target_type="hypothesis",
        target_id=hypothesis_id,
        decision=payload.action,
        notes=note_text,
        reviewer=reviewer,
        previous_status=prev_status,
        new_status=h.status,
        is_investigator_approved=payload.action == "RETAIN",
    )
    db.add(rev)
    record_audit(
        db,
        actor=reviewer,
        action=f"HYPOTHESIS_{payload.action}",
        case_id=case_id,
        details={"hypothesis_id": hypothesis_id, "version": h.version, "note": note_text[:200]},
    )
    db.commit()
    db.refresh(h)
    db.refresh(rev)

    is_synth = bool(case_obj.is_demo)
    _files, ev_map, _ent, _evts = _build_evidence_lookup(db, case_id)
    findings = db.query(AnomalyFinding).filter(AnomalyFinding.case_id == case_id).all()
    return {
        "hypothesis": _map_hypothesis(h, ev_map, findings, is_synth=is_synth),
        "review": _map_review(rev, is_synth=is_synth),
    }


@router.get("/cases/{case_id}/challenges")
def v1_devils_advocate(case_id: str, db: Session = Depends(get_db), _actor: str = Depends(get_actor)) -> dict[str, Any]:
    case_obj = _require_case(db, case_id)
    _ensure_case_intelligence(db, case_id)
    is_synth = bool(case_obj.is_demo)
    _files, ev_map, _ent, _evts = _build_evidence_lookup(db, case_id)
    rows = db.query(DevilsAdvocateChallenge).filter(DevilsAdvocateChallenge.case_id == case_id).all()
    hyps = db.query(InvestigationHypothesis).filter(InvestigationHypothesis.case_id == case_id).all()
    hyps_by_ev = _hyps_by_evidence(hyps)

    challenges = [_map_challenge(ch, ev_map, hyps_by_ev, is_synth=is_synth) for ch in rows]
    by_type: dict[str, int] = defaultdict(int)
    by_status: dict[str, int] = defaultdict(int)
    for ch in challenges:
        by_type[ch["challengeType"]] += 1
        by_status[ch["status"]] += 1
    return {
        "caseId": case_id,
        "totalChallenges": len(challenges),
        "byType": dict(by_type),
        "byStatus": dict(by_status),
        "challenges": challenges,
    }


@router.post("/cases/{case_id}/challenges/{challenge_id}/review")
def v1_review_challenge(
    case_id: str,
    challenge_id: str,
    payload: V1ChallengeReviewRequest,
    db: Session = Depends(get_db),
    actor: str = Depends(get_actor),
) -> dict[str, Any]:
    case_obj = _require_case(db, case_id)
    ch = db.query(DevilsAdvocateChallenge).filter(
        DevilsAdvocateChallenge.case_id == case_id,
        DevilsAdvocateChallenge.challenge_id == challenge_id,
    ).first()
    if not ch:
        raise NotFoundError(f"Challenge '{challenge_id}' not found in case '{case_id}'.")
    if payload.status == "REJECTED" and (not payload.reason or not payload.reason.strip()):
        raise ValidationError("Rejecting a challenge requires a non-empty reason.")

    reviewer = (payload.reviewer or actor).strip() or actor
    prev_status = ch.status
    note_text = (payload.reason or payload.comment or "").strip()
    ch.status = _CHG_STATUS_FROM_V1[payload.status]
    ch.resolution_notes = note_text
    ch.reviewed_by = reviewer
    ch.reviewed_at = datetime.now(timezone.utc)

    rev = InvestigatorReview(
        review_id=f"REV-{uuid.uuid4().hex[:8].upper()}",
        case_id=case_id,
        target_type="challenge",
        target_id=challenge_id,
        decision=payload.status,
        notes=note_text,
        reviewer=reviewer,
        previous_status=prev_status,
        new_status=ch.status,
        is_investigator_approved=payload.status == "ACCEPTED",
    )
    db.add(rev)
    record_audit(
        db,
        actor=reviewer,
        action=f"CHALLENGE_{payload.status}",
        case_id=case_id,
        details={"challenge_id": challenge_id, "reason": note_text[:200]},
    )
    db.commit()
    db.refresh(ch)
    db.refresh(rev)

    is_synth = bool(case_obj.is_demo)
    _files, ev_map, _ent, _evts = _build_evidence_lookup(db, case_id)
    hyps = db.query(InvestigationHypothesis).filter(InvestigationHypothesis.case_id == case_id).all()
    return {
        "challenge": _map_challenge(ch, ev_map, _hyps_by_evidence(hyps), is_synth=is_synth),
        "review": _map_review(rev, is_synth=is_synth),
    }


@router.get("/cases/{case_id}/contradictions")
def v1_contradictions(
    case_id: str,
    includeFormattingOnly: bool = Query(default=False),
    db: Session = Depends(get_db),
    _actor: str = Depends(get_actor),
) -> dict[str, Any]:
    case_obj = _require_case(db, case_id)
    _ensure_case_intelligence(db, case_id)
    is_synth = bool(case_obj.is_demo)
    _files, ev_map, _ent, _evts = _build_evidence_lookup(db, case_id)
    rows = db.query(ContradictionRecord).filter(ContradictionRecord.case_id == case_id).all()
    mapped = [_map_contradiction(c, ev_map, is_synth=is_synth) for c in rows]
    substantive = [c for c in mapped if not c["isFormattingOnly"]]
    formatting = [c for c in mapped if c["isFormattingOnly"]]
    return {
        "caseId": case_id,
        "substantiveCount": len(substantive),
        "formattingOnlyFilteredCount": len(formatting),
        "contradictions": mapped if includeFormattingOnly else substantive,
        "filteredFormattingChecks": formatting,
    }


@router.post("/cases/{case_id}/contradictions/{contradiction_id}/review")
def v1_review_contradiction(
    case_id: str,
    contradiction_id: str,
    payload: V1ContradictionReviewRequest,
    db: Session = Depends(get_db),
    actor: str = Depends(get_actor),
) -> dict[str, Any]:
    case_obj = _require_case(db, case_id)
    c = db.query(ContradictionRecord).filter(
        ContradictionRecord.case_id == case_id,
        ContradictionRecord.contradiction_id == contradiction_id,
    ).first()
    if not c:
        raise NotFoundError(f"Contradiction '{contradiction_id}' not found in case '{case_id}'.")
    if payload.status == "DISMISSED" and (not payload.reason or not payload.reason.strip()):
        raise ValidationError("Dismissing a contradiction requires a non-empty reason.")

    reviewer = (payload.reviewer or actor).strip() or actor
    prev_status = c.resolution_status
    note_text = (payload.reason or payload.comment or "").strip()
    c.resolution_status = _CTR_STATUS_FROM_V1[payload.status]
    c.resolution_notes = note_text
    c.reviewed_by = reviewer
    c.reviewed_at = datetime.now(timezone.utc)

    rev = InvestigatorReview(
        review_id=f"REV-{uuid.uuid4().hex[:8].upper()}",
        case_id=case_id,
        target_type="contradiction",
        target_id=contradiction_id,
        decision=payload.status,
        notes=note_text,
        reviewer=reviewer,
        previous_status=prev_status,
        new_status=c.resolution_status,
        is_investigator_approved=payload.status == "RESOLVED",
    )
    db.add(rev)
    record_audit(
        db,
        actor=reviewer,
        action=f"CONTRADICTION_{payload.status}",
        case_id=case_id,
        details={"contradiction_id": contradiction_id, "reason": note_text[:200]},
    )
    db.commit()
    db.refresh(c)
    db.refresh(rev)

    is_synth = bool(case_obj.is_demo)
    _files, ev_map, _ent, _evts = _build_evidence_lookup(db, case_id)
    return {
        "contradiction": _map_contradiction(c, ev_map, is_synth=is_synth),
        "review": _map_review(rev, is_synth=is_synth),
    }


@router.get("/cases/{case_id}/evidence-shadow")
def v1_evidence_shadow(case_id: str, db: Session = Depends(get_db), _actor: str = Depends(get_actor)) -> dict[str, Any]:
    case_obj = _require_case(db, case_id)
    _ensure_case_intelligence(db, case_id)
    is_synth = bool(case_obj.is_demo)
    _files, ev_map, _ent, _evts = _build_evidence_lookup(db, case_id)
    gaps = db.query(EvidenceGap).filter(EvidenceGap.case_id == case_id).order_by(EvidenceGap.priority_score.desc()).all()
    hyps = db.query(InvestigationHypothesis).filter(InvestigationHypothesis.case_id == case_id).all()
    hyps_by_ev = _hyps_by_evidence(hyps)

    prioritized_gaps = []
    for idx, g in enumerate(gaps, start=1):
        rel_ids = _ref_ids(g.affected_references_json)
        recs = json.loads(g.recommended_records_json or "[]")
        aff_hyps = sorted({hid for eid in rel_ids for hid in hyps_by_ev.get(eid, [])})
        importance = "CRITICAL" if float(g.priority_score) >= 85.0 else g.impact_level.upper()
        prioritized_gaps.append({
            "gapId": g.gap_id,
            "caseId": g.case_id,
            "gapType": g.gap_category.upper(),
            "importance": importance,
            "priorityRank": idx,
            "priorityScore": float(g.priority_score),
            "title": g.title,
            "whyItMatters": g.description,
            "nextVerification": "; ".join(recs) if recs else "Corroborate with independent raw source records.",
            "affectedHypothesisIds": aff_hyps,
            "relatedEvidenceIds": rel_ids,
            "relatedEvidence": [ev_map[eid] for eid in rel_ids if eid in ev_map],
            "status": g.status,
            "notes": g.notes or None,
            "reviewedBy": g.reviewed_by,
            "reviewedAt": g.reviewed_at.isoformat() if g.reviewed_at else None,
            "isSynthetic": is_synth,
        })

    entities_v1 = _build_v1_entities(db, case_id, is_synth=is_synth)
    incomplete_ev = [ev for ev in ev_map.values() if not ev["isComplete"]]
    unverified_ents = [ent for ent in entities_v1 if not ent["identityVerified"]]
    weak_ents = [ent for ent in entities_v1 if ent["graphConfidence"] == "WEAK"]
    return {
        "caseId": case_id,
        "prioritizedGaps": prioritized_gaps,
        "incompleteEvidence": incomplete_ev,
        "unverifiedEntities": unverified_ents,
        "weakGraphEntities": weak_ents,
        "summary": {
            "totalGaps": len(prioritized_gaps),
            "criticalGaps": sum(1 for g in prioritized_gaps if g["importance"] == "CRITICAL"),
            "incompleteRecordsCount": len(incomplete_ev),
            "unverifiedIdentitiesCount": len(unverified_ents),
        },
    }


@router.get("/cases/{case_id}/simulations/scenarios")
def v1_simulation_scenarios(case_id: str, db: Session = Depends(get_db), _actor: str = Depends(get_actor)) -> list[dict[str, Any]]:
    _require_case(db, case_id)
    _ensure_case_intelligence(db, case_id)
    return generate_simulation_scenarios(db, case_id)


@router.post("/cases/{case_id}/simulations/run", status_code=201)
def v1_run_simulation(
    case_id: str,
    payload: V1SimulationRunRequest,
    db: Session = Depends(get_db),
    actor: str = Depends(get_actor),
) -> dict[str, Any]:
    case_obj = _require_case(db, case_id)
    internal_type = _SIM_TYPE_FROM_V1.get(payload.simulationType)
    if not internal_type or internal_type not in VALID_SIMULATION_TYPES:
        raise ValidationError(f"Unsupported simulationType: {payload.simulationType}")

    cfg = payload.config or {}
    internal_cfg = {
        "simulation_type": internal_type,
        "removed_evidence_ids": list(cfg.get("removedEvidenceIds") or cfg.get("removed_evidence_ids") or []),
        "jitter_minutes": int(cfg.get("jitterMinutes") or cfg.get("jitter_minutes") or 15),
        "event_adjustments": list(cfg.get("eventAdjustments") or cfg.get("event_adjustments") or []),
        "drop_or_split_entity_ids": list(cfg.get("unknownEntityIds") or cfg.get("drop_or_split_entity_ids") or []),
        "hypothesis_ids": list(cfg.get("hypothesisIds") or cfg.get("hypothesis_ids") or []),
    }
    run_actor = (payload.actor or actor).strip() or actor
    sim = run_crash_test_simulation(
        db,
        case_id,
        simulation_type=internal_type,
        configuration=internal_cfg,
        actor=run_actor,
    )
    record_audit(
        db,
        actor=run_actor,
        action=f"SIMULATION_{_SIM_TYPE_TO_V1.get(internal_type, internal_type)}",
        case_id=case_id,
        details={"simulation_id": sim.simulation_id, "type": internal_type},
    )
    db.commit()
    db.refresh(sim)
    return _map_simulation(sim, is_synth=bool(case_obj.is_demo))


@router.get("/cases/{case_id}/simulations")
def v1_list_simulations(case_id: str, db: Session = Depends(get_db), _actor: str = Depends(get_actor)) -> list[dict[str, Any]]:
    case_obj = _require_case(db, case_id)
    sims = db.query(SimulationRun).filter(SimulationRun.case_id == case_id).order_by(SimulationRun.created_at.desc()).all()
    return [_map_simulation(s, is_synth=bool(case_obj.is_demo)) for s in sims]


@router.get("/cases/{case_id}/robustness-report")
def v1_robustness_report(
    case_id: str,
    format: str = Query(default="json", pattern="^(json|markdown)$"),
    db: Session = Depends(get_db),
    _actor: str = Depends(get_actor),
):
    _require_case(db, case_id)
    _ensure_case_intelligence(db, case_id)
    report = compute_robustness_report(db, case_id)
    hyps = db.query(InvestigationHypothesis).filter(InvestigationHypothesis.case_id == case_id).all()
    gaps = {g.gap_id: g for g in db.query(EvidenceGap).filter(EvidenceGap.case_id == case_id).all()}
    hyps_by_ev = _hyps_by_evidence(hyps)
    for gap_entry in report.get("evidenceGapsAffectingReliability", []):
        g_row = gaps.get(gap_entry["gapId"])
        if g_row:
            gap_entry["affectedHypothesisIds"] = sorted(
                {hid for eid in _ref_ids(g_row.affected_references_json) for hid in hyps_by_ev.get(eid, [])}
            )
    if format == "markdown":
        return Response(content=render_robustness_markdown(report), media_type="text/markdown; charset=utf-8")
    return report


@router.get("/cases/{case_id}/audit")
def v1_reviews_and_audit(case_id: str, db: Session = Depends(get_db), _actor: str = Depends(get_actor)) -> dict[str, Any]:
    case_obj = _require_case(db, case_id)
    is_synth = bool(case_obj.is_demo)
    revs = db.query(InvestigatorReview).filter(InvestigatorReview.case_id == case_id).order_by(InvestigatorReview.created_at.desc()).all()
    logs = db.query(AuditLog).filter(AuditLog.case_id == case_id).order_by(AuditLog.created_at.desc(), AuditLog.log_id.desc()).limit(200).all()
    return {
        "caseId": case_id,
        "reviews": [_map_review(r, is_synth=is_synth) for r in revs],
        "auditLogs": [
            {
                "logId": str(a.log_id),
                "caseId": a.case_id,
                "actor": a.actor,
                "eventType": a.action,
                "targetId": a.evidence_id or json.loads(a.details_json or "{}").get("hypothesis_id") or json.loads(a.details_json or "{}").get("challenge_id") or json.loads(a.details_json or "{}").get("contradiction_id") or json.loads(a.details_json or "{}").get("simulation_id"),
                "summary": f"{a.action}: {json.dumps(json.loads(a.details_json or '{}'))[:180]}",
                "metadata": json.loads(a.details_json or "{}"),
                "timestamp": (a.created_at or datetime.now(timezone.utc)).isoformat(),
                "isSynthetic": is_synth,
            }
            for a in logs
        ],
    }
