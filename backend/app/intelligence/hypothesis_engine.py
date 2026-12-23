"""Competing Hypothesis Engine evaluating multiple plausible forensic explanations."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from ..models import (
    AnomalyFinding,
    ContradictionRecord,
    Entity,
    EntityResolutionProposal,
    EvidenceFile,
    EvidenceGap,
    InvestigationEvent,
    InvestigationHypothesis,
    RelationshipEdge,
)


def compute_hypothesis_assessment(
    *,
    supporting_refs: list[dict[str, Any]],
    contradicting_refs: list[dict[str, Any]],
    missing_items: list[str],
    assumptions: list[str],
) -> tuple[float, str, str]:
    distinct_support = len({str(r.get("evidence_id")) for r in supporting_refs if r.get("evidence_id")})
    distinct_contra = len({str(r.get("evidence_id")) for r in contradicting_refs if r.get("evidence_id")})
    miss_n = len(missing_items)
    assump_n = len(assumptions)

    score = (
        0.42
        + min(0.38, distinct_support * 0.08)
        - min(0.36, distinct_contra * 0.14)
        - min(0.14, miss_n * 0.03)
        - min(0.10, assump_n * 0.025)
    )
    score = round(min(0.92, max(0.10, score)), 2)

    if distinct_contra >= 2 and distinct_support <= distinct_contra:
        level = "weakened_by_contradiction"
    elif distinct_contra >= 1 and distinct_support >= 2:
        level = "contested"
    elif distinct_support >= 2 and score >= 0.55:
        level = "plausible_supported"
    else:
        level = "weak_speculative"

    methodology = (
        f"Deterministic transparent score: base(0.42) + support_files({distinct_support}*0.08, cap 0.38) "
        f"- contradicting_files({distinct_contra}*0.14, cap 0.36) - missing_gaps({miss_n}*0.03) - assumptions({assump_n}*0.025) "
        f"= {score:.2f} [{level}]."
    )
    return score, level, methodology


def _ev_ref(ev: InvestigationEvent) -> dict[str, Any]:
    return {
        "evidence_id": ev.source_evidence_id,
        "source_location": ev.source_location,
        "event_id": ev.event_id,
        "excerpt": ev.description[:200],
        "timestamp": ev.timestamp_normalized or ev.timestamp_original,
    }


def generate_competing_hypotheses(db: Session, case_id: str) -> list[InvestigationHypothesis]:
    existing_all = db.query(InvestigationHypothesis).filter(InvestigationHypothesis.case_id == case_id).all()
    prior_map = {h.title: h for h in existing_all}

    # Remove old machine hypotheses cleanly (preserve manual investigator hypotheses)
    manual_hyps = [h for h in existing_all if not h.is_machine_generated]
    db.query(InvestigationHypothesis).filter(
        InvestigationHypothesis.case_id == case_id,
        InvestigationHypothesis.is_machine_generated.is_(True),
    ).delete()

    evidence_files = db.query(EvidenceFile).filter(EvidenceFile.case_id == case_id).all()
    events = db.query(InvestigationEvent).filter(InvestigationEvent.case_id == case_id).order_by(InvestigationEvent.sort_key.asc()).all()
    entities = db.query(Entity).filter(Entity.case_id == case_id).all()
    edges = db.query(RelationshipEdge).filter(RelationshipEdge.case_id == case_id).all()
    contradictions = db.query(ContradictionRecord).filter(ContradictionRecord.case_id == case_id).all()
    gaps = db.query(EvidenceGap).filter(EvidenceGap.case_id == case_id).all()
    proposals = db.query(EntityResolutionProposal).filter(EntityResolutionProposal.case_id == case_id).all()

    if not evidence_files:
        db.flush()
        return manual_hyps

    multi_ents = sorted(
        [e for e in entities if len(json.loads(e.source_evidence_ids_json or "[]")) >= 2],
        key=lambda e: len(json.loads(e.source_evidence_ids_json or "[]")),
        reverse=True,
    )
    true_contradictions = [c for c in contradictions if not c.is_formatting_or_tz_only]
    tz_contradictions = [c for c in contradictions if c.is_formatting_or_tz_only]
    sec_events = [ev for ev in events if ev.event_type in {"ssh_login", "ssh_failed", "http_access", "network_packet", "network_packet_ascii"}]
    ext_mismatches = [ef for ef in evidence_files if ef.extension_mismatch]

    candidates: list[dict[str, Any]] = []

    # Hypothesis 1: Coordinated multi-source activity around strongest shared identifiers
    if multi_ents or events:
        top_labels = ", ".join(e.display_label for e in multi_ents[:3]) or "case records"
        supp_refs: list[dict[str, Any]] = []
        seen_supp: set[str] = set()
        for ent in multi_ents[:4]:
            for eid in json.loads(ent.source_evidence_ids_json or "[]"):
                if eid not in seen_supp:
                    seen_supp.add(eid)
                    match_ev = next((ev for ev in events if ev.source_evidence_id == eid), None)
                    if match_ev:
                        supp_refs.append(_ev_ref(match_ev))
                    else:
                        supp_refs.append({"evidence_id": eid, "source_location": f"Entity {ent.entity_id}"})
        contra_refs = [
            ref
            for ctr in true_contradictions[:2]
            for ref in json.loads(ctr.side_b_references_json or "[]")[:1]
        ]
        missing = [g.title for g in gaps[:3]]
        questions = [
            f"Do independent raw carrier/system logs confirm unified custody of {top_labels}?",
            "Can investigators confirm pending entity resolution matches before linking records?",
        ]
        candidates.append({
            "title": "Corroborated Multi-Source Activity Along Primary Entities",
            "description": (
                f"Identifiers ({top_labels}) recur across multiple independent evidence sources, suggesting a continuous operational trail; "
                f"however, unresolved timeline/location conflicts prevent treating this single narrative as conclusive."
            ),
            "supporting_evidence": supp_refs[:10],
            "contradicting_evidence": contra_refs,
            "assumptions": [
                "Matching normalized identifiers (phones, plates, devices) belong to the same physical actor/asset across files.",
                "Device system clocks are roughly comparable once timezone offsets are applied.",
            ],
            "missing_evidence": missing or ["Additional corroborating access logs or carrier tower handoffs"],
            "unresolved_questions": questions,
        })

    # Hypothesis 2: Clock Drift, Timezone Misconfiguration, or Formatting Separation Explanation
    unk_tz_files = sorted({ev.source_evidence_id for ev in events if ev.timezone_info == "UNKNOWN" and not ev.is_missing_timestamp})
    ts_conflicts = [c for c in true_contradictions if c.contradiction_type == "timestamp_conflict"]
    if ts_conflicts or tz_contradictions or unk_tz_files:
        supp_clock: list[dict[str, Any]] = []
        for ef_id in unk_tz_files[:4]:
            ev_m = next((ev for ev in events if ev.source_evidence_id == ef_id), None)
            if ev_m:
                supp_clock.append(_ev_ref(ev_m))
        for tc in tz_contradictions[:2]:
            supp_clock.extend(json.loads(tc.side_a_references_json or "[]")[:1])
        if not supp_clock:
            for tc in ts_conflicts[:2]:
                supp_clock.extend(json.loads(tc.side_a_references_json or "[]")[:1])
        contra_clock = [
            ref
            for ctr in ts_conflicts[:2]
            for ref in json.loads(ctr.side_b_references_json or "[]")[:1]
        ]
        if supp_clock or contra_clock:
            candidates.append({
                "title": "Clock Drift / Unsynchronized Timezone Artifact Explanation",
                "description": (
                    "Apparent simultaneous locations or short travel intervals may arise from device clock skew, "
                    "stripped EXIF timezones (UNKNOWN), or local wall-clock vs UTC recording rather than impossible physical movement."
                ),
                "supporting_evidence": supp_clock[:8],
                "contradicting_evidence": contra_clock,
                "assumptions": [
                    "At least one logging sensor (e.g., camera or GPS tracker) stored local time without an explicit offset tag.",
                ],
                "missing_evidence": [
                    "Device BIOS/OS clock offset inspection at seizure time",
                    "NTP synchronization history logs",
                ],
                "unresolved_questions": [
                    "What timezone offset was configured on the capturing camera/tracker during the event window?",
                    "Do carrier cell-tower timestamps align cleanly when converted to UTC?",
                ],
            })

    # Hypothesis 3: Proxy / Shared Device, Credential Spoofing, or External Access Explanation
    if proposals or sec_events or ext_mismatches or [c for c in true_contradictions if c.contradiction_type in {"phone_account_conflict", "identifier_conflict", "statement_vs_event"}]:
        supp_spoof: list[dict[str, Any]] = [_ev_ref(ev) for ev in sec_events[:4]]
        for ef in ext_mismatches[:2]:
            supp_spoof.append({"evidence_id": ef.evidence_id, "source_location": "magic_byte_extension_check", "excerpt": ef.plain_summary})
        for pr in proposals[:2]:
            ent_by_id_h = {e.entity_id: e for e in entities}
            pr_srcs: list[str] = []
            for ent_obj in (ent_by_id_h.get(pr.entity_a_id), ent_by_id_h.get(pr.entity_b_id)):
                if ent_obj is not None:
                    for eid in json.loads(ent_obj.source_evidence_ids_json or "[]"):
                        if eid not in pr_srcs:
                            pr_srcs.append(eid)
            target_eid = pr_srcs[0] if pr_srcs else evidence_files[0].evidence_id
            supp_spoof.append({"evidence_id": target_eid, "source_location": pr.proposal_id, "excerpt": pr.reason})
        candidates.append({
            "title": "Credential Sharing, Identifier Transfer, or Proxy Relay Hypothesis",
            "description": (
                "Conflicting entity/location traces, disguised file types, or authentication/network events may reflect shared devices, "
                "handset/SIM transfer, remote relaying, or obfuscated artifact handling rather than a single actor at both locations."
            ),
            "supporting_evidence": supp_spoof[:8],
            "contradicting_evidence": [],
            "assumptions": [
                "Shared devices or external IPs observed in system logs may represent remote relay or credential reuse.",
            ],
            "missing_evidence": [
                "Full Windows EVTX / host firewall audit logs",
                "ISP subscriber NAT translation records",
            ],
            "unresolved_questions": [
                "Was the SIM/tracker/badge physically handed between shift personnel?",
                "Are remote login IPs attributable to automated sync services or interactive sessions?",
            ],
        })

    # Guarantee at least two competing hypotheses whenever evidence files >= 2
    if len(candidates) < 2 and len(evidence_files) >= 1:
        candidates.append({
            "title": "Incidental Overlap / Benign Baseline Operational Activity",
            "description": (
                "Observed events and entity co-occurrences reflect routine shift operations and incidental proximity in records, "
                "with missing metadata accounting for remaining gaps."
            ),
            "supporting_evidence": [_ev_ref(ev) for ev in events[:3]],
            "contradicting_evidence": [
                ref
                for ctr in true_contradictions[:2]
                for ref in json.loads(ctr.side_a_references_json or "[]")[:1]
            ],
            "assumptions": ["Incomplete timestamps and unverified co-occurrences do not imply causal coordination."],
            "missing_evidence": [g.title for g in gaps[:3]],
            "unresolved_questions": ["Which normal operational baselines distinguish routine shifts from anomalies?"],
        })

    persisted: list[InvestigationHypothesis] = []
    for item in candidates:
        prev = prior_map.get(item["title"])
        merged_missing = list(item["missing_evidence"])
        if prev and prev.status == "needs_verification":
            for prev_m in json.loads(prev.missing_evidence_json or "[]"):
                if prev_m not in merged_missing:
                    merged_missing.append(prev_m)
        score, level, meth = compute_hypothesis_assessment(
            supporting_refs=item["supporting_evidence"],
            contradicting_refs=item["contradicting_evidence"],
            missing_items=merged_missing,
            assumptions=item["assumptions"],
        )
        row = InvestigationHypothesis(
            hypothesis_id=prev.hypothesis_id if prev else f"HYP-{uuid.uuid4().hex[:8].upper()}",
            case_id=case_id,
            title=item["title"],
            description=item["description"],
            supporting_evidence_json=json.dumps(item["supporting_evidence"]),
            contradicting_evidence_json=json.dumps(item["contradicting_evidence"]),
            assumptions_json=json.dumps(item["assumptions"]),
            missing_evidence_json=json.dumps(merged_missing),
            unresolved_questions_json=json.dumps(item["unresolved_questions"]),
            confidence=score,
            assessment_level=level,
            assessment_methodology=meth,
            version=(prev.version + 1) if prev else 1,
            status=prev.status if prev and prev.status != "active" else "active",
            is_machine_generated=True,
            reviewed_by=prev.reviewed_by if prev else None,
            reviewed_at=prev.reviewed_at if prev else None,
            review_notes=prev.review_notes if prev else "",
        )
        db.add(row)
        persisted.append(row)

    # Re-evaluate manual hypotheses deterministically against current evidence IDs without overwriting title/notes
    for mh in manual_hyps:
        supp = json.loads(mh.supporting_evidence_json or "[]")
        contra = json.loads(mh.contradicting_evidence_json or "[]")
        miss = json.loads(mh.missing_evidence_json or "[]")
        assump = json.loads(mh.assumptions_json or "[]")
        score, level, meth = compute_hypothesis_assessment(
            supporting_refs=supp,
            contradicting_refs=contra,
            missing_items=miss,
            assumptions=assump,
        )
        mh.confidence = score
        mh.assessment_level = level
        mh.assessment_methodology = meth
        mh.updated_at = datetime.now(timezone.utc)
        persisted.append(mh)

    db.flush()
    return persisted


def serialize_hypothesis(h: InvestigationHypothesis) -> dict[str, Any]:
    return {
        "hypothesis_id": h.hypothesis_id,
        "case_id": h.case_id,
        "title": h.title,
        "description": h.description,
        "supporting_evidence": json.loads(h.supporting_evidence_json or "[]"),
        "contradicting_evidence": json.loads(h.contradicting_evidence_json or "[]"),
        "assumptions": json.loads(h.assumptions_json or "[]"),
        "missing_evidence": json.loads(h.missing_evidence_json or "[]"),
        "unresolved_questions": json.loads(h.unresolved_questions_json or "[]"),
        "confidence": float(h.confidence),
        "assessment_level": h.assessment_level,
        "assessment_methodology": h.assessment_methodology,
        "version": int(h.version),
        "status": h.status,
        "is_machine_generated": bool(h.is_machine_generated),
        "reviewed_by": h.reviewed_by,
        "reviewed_at": h.reviewed_at.isoformat() if h.reviewed_at else None,
        "review_notes": h.review_notes,
        "created_at": h.created_at.isoformat() if h.created_at else None,
        "updated_at": h.updated_at.isoformat() if h.updated_at else None,
    }
