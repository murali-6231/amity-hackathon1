"""Evidence Shadow Detector: discovers and prioritizes missing corroboration, gaps, and unavailable records."""

from __future__ import annotations

import json
import re
import uuid
from typing import Any

from sqlalchemy.orm import Session

from ..models import (
    AnomalyFinding,
    Entity,
    EntityResolutionProposal,
    EvidenceFile,
    EvidenceGap,
    InvestigationEvent,
    RelationshipEdge,
)


FINANCIAL_MENTION_RE = re.compile(
    r"\b(invoice|manifest|payment|transaction|ledger|bank transfer|wire transfer|settlement|receipt|payout)\b",
    re.I,
)


def _impact_from_score(score: float) -> str:
    if score >= 70.0:
        return "high"
    if score >= 40.0:
        return "medium"
    return "low"


def detect_evidence_shadows(db: Session, case_id: str) -> list[EvidenceGap]:
    existing = db.query(EvidenceGap).filter(EvidenceGap.case_id == case_id).all()
    prior_reviews = {
        (g.gap_category, g.title): {
            "gap_id": g.gap_id,
            "status": g.status,
            "notes": g.notes,
            "reviewed_by": g.reviewed_by,
            "reviewed_at": g.reviewed_at,
        }
        for g in existing
        if g.status != "open" or g.notes
    }
    db.query(EvidenceGap).filter(EvidenceGap.case_id == case_id).delete()

    evidence_files = db.query(EvidenceFile).filter(EvidenceFile.case_id == case_id).all()
    events = db.query(InvestigationEvent).filter(InvestigationEvent.case_id == case_id).order_by(InvestigationEvent.sort_key.asc()).all()
    entities = db.query(Entity).filter(Entity.case_id == case_id).all()
    edges = db.query(RelationshipEdge).filter(RelationshipEdge.case_id == case_id).all()
    findings = db.query(AnomalyFinding).filter(AnomalyFinding.case_id == case_id).all()
    proposals = db.query(EntityResolutionProposal).filter(EntityResolutionProposal.case_id == case_id).all()

    gaps_buf: list[dict[str, Any]] = []
    seen_keys: set[tuple[str, str]] = set()

    def add_gap(
        *,
        category: str,
        priority_score: float,
        title: str,
        description: str,
        refs: list[dict[str, Any]],
        recommended: list[str],
    ) -> None:
        key = (category, title)
        if key in seen_keys:
            return
        seen_keys.add(key)
        score = round(min(100.0, max(1.0, float(priority_score))), 1)
        gaps_buf.append({
            "gap_category": category,
            "impact_level": _impact_from_score(score),
            "priority_score": score,
            "title": title[:255],
            "description": description,
            "affected_references": refs[:10],
            "recommended_records": recommended,
        })

    # 1. Missing corroboration for single-source High/Medium findings
    for f in findings:
        ev_ids = json.loads(f.supporting_evidence_ids_json or "[]")
        if f.severity in {"High priority", "Medium priority"} and len(ev_ids) == 1:
            add_gap(
                category="missing_corroboration",
                priority_score=86.0 if f.severity == "High priority" else 62.0,
                title=f"Single-source dependency for finding: {f.title[:160]}",
                description=f"Finding {f.finding_id} ({f.severity}) depends exclusively on {ev_ids[0]} without independent corroboration.",
                refs=[{"evidence_id": ev_ids[0], "source_location": f.finding_id}],
                recommended=[f"Acquire independent secondary source corroborating {ev_ids[0]}"],
            )

    # 2. Unverified identities (pending EntityResolutionProposals & unresolved handles/device IDs)
    for p in proposals:
        if p.status == "pending":
            add_gap(
                category="unverified_identity",
                priority_score=74.0,
                title=f"Unverified identity resolution: '{p.entity_a_label}' vs '{p.entity_b_label}'",
                description=f"{p.reason} Similarity {p.similarity_score:.0%}; investigator review required before linking.",
                refs=[],
                recommended=["Human identity confirmation or government/HR contact verification"],
            )

    owned_devices = {e.target_node_id for e in edges if e.relationship_type == "USED_DEVICE"}
    for ent in entities:
        srcs = json.loads(ent.source_evidence_ids_json or "[]")
        if ent.entity_type == "device_id" and ent.entity_id not in owned_devices:
            add_gap(
                category="unverified_identity",
                priority_score=64.0 if len(srcs) >= 2 else 42.0,
                title=f"Unattributed device identifier '{ent.display_label}'",
                description=f"Device/MAC/IMEI '{ent.display_label}' appears in {len(srcs)} file(s) ({', '.join(srcs[:4])}) without a verified owner edge.",
                refs=[{"evidence_id": s, "source_location": f"Entity {ent.entity_id}"} for s in srcs[:4]],
                recommended=["Device custody log, MDM asset table, or carrier IMEI subscriber record"],
            )

    # 3. Unexplained security/timeline anomaly events
    security_ev_types = {"ssh_failed", "auth_failed", "unusual_gap", "http_error"}
    for ev in events:
        if ev.event_type in security_ev_types or any(tok in ev.description.lower() for tok in ("failed password", "unauthorized", "denied", "500 ", "403 ")):
            add_gap(
                category="unexplained_event",
                priority_score=78.0,
                title=f"Unexplained security/access event in {ev.source_evidence_id}",
                description=f"{ev.event_type}: {ev.description[:220]}",
                refs=[{"evidence_id": ev.source_evidence_id, "source_location": ev.source_location, "event_id": ev.event_id}],
                recommended=["Complete server firewall/IAM logs, VPN gateway logs, and incident ticket records"],
            )
    for f in findings:
        if f.category == "Unusual Timeline Gap":
            ev_ids = json.loads(f.supporting_evidence_ids_json or "[]")
            add_gap(
                category="unexplained_event",
                priority_score=68.0,
                title=f.title,
                description=f"{f.description} Activity gap may hide uncollected devices or deleted logs.",
                refs=[{"evidence_id": eid, "source_location": f.finding_id} for eid in ev_ids],
                recommended=["Check power-state logs, secondary tower handoffs, or deleted log buffers"],
            )

    # 4. Missing financial/transaction/manifest records mentioned in text but not uploaded
    uploaded_names_lower = " ".join(ef.original_filename.lower() for ef in evidence_files)
    mentioned_fin: list[dict[str, Any]] = []
    for ev in events:
        m = FINANCIAL_MENTION_RE.search(ev.description)
        if m:
            kw = m.group(1).lower()
            if kw == "manifest" and "manifest" in uploaded_names_lower:
                continue
            if kw in {"payment", "transaction", "invoice", "bank transfer", "wire transfer", "settlement", "ledger"} and not any(
                k in uploaded_names_lower for k in ("bank", "ledger", "invoice", "payment", "tx")
            ):
                mentioned_fin.append({
                    "keyword": kw,
                    "ref": {"evidence_id": ev.source_evidence_id, "source_location": ev.source_location, "event_id": ev.event_id},
                    "desc": ev.description,
                })
    if mentioned_fin:
        first = mentioned_fin[0]
        add_gap(
            category="missing_transaction_record",
            priority_score=82.0,
            title=f"Referenced financial/transaction records ({first['keyword']}) absent from vault",
            description=f"{len(mentioned_fin)} record(s) reference financial/transaction activity ('{first['keyword']}'), e.g. '{first['desc'][:140]}', without uploaded ledger/bank CSV or invoice records.",
            refs=[x["ref"] for x in mentioned_fin[:5]],
            recommended=["Authorized bank statement CSV, ERP payment ledger, or vendor invoice export"],
        )

    # 5. Unsupported graph connections (single-file inferred links lacking any direct edge)
    direct_pairs = {
        tuple(sorted((e.source_node_id, e.target_node_id)))
        for e in edges
        if e.relationship_origin == "direct"
    }
    weak_inferred = [
        e for e in edges
        if e.relationship_origin == "inferred"
        and len(json.loads(e.supporting_evidence_ids_json or "[]")) == 1
        and tuple(sorted((e.source_node_id, e.target_node_id))) not in direct_pairs
    ]
    if weak_inferred:
        sample = weak_inferred[0]
        ev_ids = json.loads(sample.supporting_evidence_ids_json or "[]")
        add_gap(
            category="unsupported_graph_connection",
            priority_score=54.0,
            title=f"{len(weak_inferred)} single-file inferred co-occurrence link(s) lack direct support",
            description=f"For example, '{sample.source_label}' <-> '{sample.target_label}' rests solely on co-occurrence in {ev_ids[0] if ev_ids else 'one record'}.",
            refs=[{"evidence_id": eid, "source_location": sample.edge_id} for eid in ev_ids],
            recommended=["Direct structured logs (CDR/vCard/PCAP/auth) confirming structural relationship"],
        )

    # 6. Missing timestamps or UNKNOWN timezone ambiguity
    missing_ts_events = [ev for ev in events if ev.is_missing_timestamp]
    unknown_tz_events = [ev for ev in events if not ev.is_missing_timestamp and ev.timezone_info == "UNKNOWN"]
    if missing_ts_events:
        srcs = sorted({ev.source_evidence_id for ev in missing_ts_events})
        add_gap(
            category="missing_timestamp",
            priority_score=72.0,
            title=f"{len(missing_ts_events)} event(s) lack valid timestamps across {len(srcs)} file(s)",
            description="Timelines cannot place undated records chronologically without corroborating file metadata or carrier logs.",
            refs=[{"evidence_id": ev.source_evidence_id, "source_location": ev.source_location, "event_id": ev.event_id} for ev in missing_ts_events[:5]],
            recommended=["File system MACB timestamps or synchronized upstream audit logs"],
        )
    if unknown_tz_events:
        srcs = sorted({ev.source_evidence_id for ev in unknown_tz_events})
        add_gap(
            category="missing_timestamp",
            priority_score=58.0,
            title=f"{len(unknown_tz_events)} event(s) have UNKNOWN timezone offset",
            description=f"Files {', '.join(srcs[:5])} record wall-clock timestamps without timezone indicators, risking false timeline shifts.",
            refs=[{"evidence_id": s, "source_location": "timestamp_offset"} for s in srcs[:5]],
            recommended=["Device BIOS/OS timezone settings or NTP synchronization status at seizure"],
        )

    # 7. Unavailable / Partially analysed / Corrupted / Encrypted records
    for ef in evidence_files:
        if ef.status in {"Encrypted", "Corrupted", "Unsupported format", "Processing failed", "Partially analysed"}:
            score = 84.0 if ef.status in {"Encrypted", "Corrupted", "Processing failed"} else 48.0
            lims = json.loads(ef.limitations_json or "[]")
            try:
                ef_meta = json.loads(ef.metadata_json or "{}")
            except Exception:
                ef_meta = {}
            if ef.status == "Partially analysed" and ef_meta.get("frame_extraction_status") == "partial":
                rec_msg = "Acquire uncorrupted original video copy or inspect extracted frames and error logs manually"
            elif ef.status in {"Encrypted", "Corrupted", "Partially analysed"}:
                rec_msg = "Supply authorized password / uncorrupted backup / local model weights"
            else:
                rec_msg = "Inspect with specialized external forensic suite"
            add_gap(
                category="unavailable_record",
                priority_score=score,
                title=f"Incomplete/unavailable evidence extraction: {ef.original_filename} ({ef.status})",
                description=f"{ef.plain_summary} {lims[0] if lims else ''}".strip(),
                refs=[{"evidence_id": ef.evidence_id, "source_location": "file_status"}],
                recommended=[rec_msg],
            )

    gaps_buf.sort(key=lambda g: g["priority_score"], reverse=True)

    persisted: list[EvidenceGap] = []
    for item in gaps_buf:
        prev = prior_reviews.get((item["gap_category"], item["title"]))
        row = EvidenceGap(
            gap_id=prev["gap_id"] if prev else f"GAP-{uuid.uuid4().hex[:8].upper()}",
            case_id=case_id,
            gap_category=item["gap_category"],
            impact_level=item["impact_level"],
            priority_score=item["priority_score"],
            title=item["title"],
            description=item["description"],
            affected_references_json=json.dumps(item["affected_references"]),
            recommended_records_json=json.dumps(item["recommended_records"]),
            status=prev["status"] if prev else "open",
            notes=prev["notes"] if prev else "",
            reviewed_by=prev["reviewed_by"] if prev else None,
            reviewed_at=prev["reviewed_at"] if prev else None,
            is_machine_generated=True,
        )
        db.add(row)
        persisted.append(row)
    db.flush()
    return persisted


def serialize_evidence_gap(g: EvidenceGap) -> dict[str, Any]:
    return {
        "gap_id": g.gap_id,
        "case_id": g.case_id,
        "gap_category": g.gap_category,
        "impact_level": g.impact_level,
        "priority_score": float(g.priority_score),
        "title": g.title,
        "description": g.description,
        "affected_references": json.loads(g.affected_references_json or "[]"),
        "recommended_records": json.loads(g.recommended_records_json or "[]"),
        "status": g.status,
        "notes": g.notes,
        "reviewed_by": g.reviewed_by,
        "reviewed_at": g.reviewed_at.isoformat() if g.reviewed_at else None,
        "is_machine_generated": bool(g.is_machine_generated),
        "created_at": g.created_at.isoformat() if g.created_at else None,
    }
