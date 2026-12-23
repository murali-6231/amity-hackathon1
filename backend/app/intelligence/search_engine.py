"""Unified cross-evidence search and plain-language case summary engine for CASEWEAVE v2."""

from __future__ import annotations

import json
from typing import Any

from sqlalchemy.orm import Session

from ..models import AnomalyFinding, Case, Entity, EvidenceFile, InvestigationEvent, RelationshipEdge


def search_case_evidence(db: Session, case_id: str, query: str) -> dict[str, Any]:
    """Search across evidence filenames/text, timeline events, entities, and anomaly findings."""
    q = query.strip()
    if not q:
        return {"query": "", "total_hits": 0, "file_hits": [], "event_hits": [], "entity_hits": [], "finding_hits": []}
    ql = q.lower()

    evidence_files = db.query(EvidenceFile).filter(EvidenceFile.case_id == case_id).all()
    events = db.query(InvestigationEvent).filter(InvestigationEvent.case_id == case_id).order_by(InvestigationEvent.sort_key.asc()).all()
    entities = db.query(Entity).filter(Entity.case_id == case_id).all()
    findings = db.query(AnomalyFinding).filter(AnomalyFinding.case_id == case_id).all()

    file_hits: list[dict[str, Any]] = []
    for ef in evidence_files:
        name_match = ql in ef.original_filename.lower() or ql in ef.sha256_hash.lower() or ql in ef.detected_format.lower()
        matching_lines: list[dict[str, Any]] = []
        if ef.extracted_text:
            for line_no, line in enumerate(ef.extracted_text.splitlines(), start=1):
                if ql in line.lower():
                    matching_lines.append({"line": line_no, "snippet": line.strip()[:260]})
                    if len(matching_lines) >= 5:
                        break
        if name_match or matching_lines:
            file_hits.append({
                "evidence_id": ef.evidence_id,
                "filename": ef.original_filename,
                "format": ef.detected_format,
                "status": ef.status,
                "matches": matching_lines,
                "summary": ef.plain_summary or ef.extraction_summary,
            })

    ev_map = {ef.evidence_id: ef.original_filename for ef in evidence_files}
    event_hits: list[dict[str, Any]] = []
    for ev in events:
        hay = f"{ev.description} {ev.location or ''} {ev.timestamp_original or ''} {ev.source_location}".lower()
        if ql in hay:
            event_hits.append({
                "event_id": ev.event_id,
                "evidence_id": ev.source_evidence_id,
                "filename": ev_map.get(ev.source_evidence_id, ev.source_evidence_id),
                "source_location": ev.source_location,
                "timestamp": ev.timestamp_original or ev.timestamp_normalized or "No timestamp",
                "description": ev.description,
                "location": ev.location,
            })
            if len(event_hits) >= 40:
                break

    entity_hits: list[dict[str, Any]] = []
    for ent in entities:
        if ql in ent.display_label.lower() or ql in ent.entity_type.lower() or ql in ent.normalized_value.lower():
            entity_hits.append({
                "entity_id": ent.entity_id,
                "entity_type": ent.entity_type,
                "display_label": ent.display_label,
                "mention_count": ent.mention_count,
                "source_evidence_ids": json.loads(ent.source_evidence_ids_json or "[]"),
            })

    finding_hits: list[dict[str, Any]] = []
    for f in findings:
        if ql in f.title.lower() or ql in f.description.lower() or ql in f.category.lower():
            finding_hits.append({
                "finding_id": f.finding_id,
                "title": f.title,
                "severity": f.severity,
                "category": f.category,
                "description": f.description,
                "supporting_evidence_ids": json.loads(f.supporting_evidence_ids_json or "[]"),
            })

    return {
        "query": q,
        "total_hits": len(file_hits) + len(event_hits) + len(entity_hits) + len(finding_hits),
        "file_hits": file_hits,
        "event_hits": event_hits,
        "entity_hits": entity_hits,
        "finding_hits": finding_hits,
    }


def get_case_overview_summary(db: Session, case_id: str) -> dict[str, Any]:
    """Return a clean, jargon-free overview of case progress and cross-evidence correlations."""
    case_obj = db.query(Case).filter(Case.case_id == case_id).first()
    if not case_obj:
        return {}

    files = db.query(EvidenceFile).filter(EvidenceFile.case_id == case_id).all()
    events = db.query(InvestigationEvent).filter(InvestigationEvent.case_id == case_id).order_by(InvestigationEvent.sort_key.asc()).all()
    entities = db.query(Entity).filter(Entity.case_id == case_id).all()
    edges = db.query(RelationshipEdge).filter(RelationshipEdge.case_id == case_id).all()
    findings = db.query(AnomalyFinding).filter(AnomalyFinding.case_id == case_id).all()

    pending_analysis = sum(1 for f in files if f.status in {"Uploaded", "Identified", "Processing"})
    analysed_ok = sum(1 for f in files if f.status == "Successfully analysed")
    partial = sum(1 for f in files if f.status == "Partially analysed")
    unsupported_or_locked = sum(1 for f in files if f.status in {"Unsupported format", "Encrypted", "Corrupted", "Processing failed"})

    cross_links = []
    for ent in sorted(entities, key=lambda e: len(json.loads(e.source_evidence_ids_json or "[]")), reverse=True):
        srcs = json.loads(ent.source_evidence_ids_json or "[]")
        if len(srcs) >= 2:
            cross_links.append({
                "entity_id": ent.entity_id,
                "entity_type": ent.entity_type,
                "label": ent.display_label,
                "file_count": len(srcs),
                "evidence_ids": srcs,
                "mention_count": ent.mention_count,
            })

    non_file_edges = [e for e in edges if e.relationship_type != "FOUND_IN_FILE"]
    timed = [ev for ev in events if not ev.is_missing_timestamp]

    return {
        "case_id": case_obj.case_id,
        "title": case_obj.title,
        "case_reference": case_obj.case_reference,
        "description": case_obj.description,
        "is_demo": case_obj.is_demo,
        "counts": {
            "files_total": len(files),
            "files_pending": pending_analysis,
            "files_analysed": analysed_ok,
            "files_partial": partial,
            "files_attention": unsupported_or_locked,
            "events_total": len(events),
            "entities_total": len(entities),
            "connections_total": len(non_file_edges),
            "anomalies_total": len(findings),
            "high_priority_anomalies": sum(1 for f in findings if f.severity == "High priority"),
            "needs_review": sum(1 for f in findings if f.verification_status in {"Requires verification", "Requires further examination"}),
            "confirmed_anomalies": sum(1 for f in findings if f.verification_status == "Confirmed"),
            "rejected_anomalies": sum(1 for f in findings if f.verification_status == "Rejected"),
        },
        "time_span": {
            "earliest": timed[0].timestamp_normalized or timed[0].timestamp_original if timed else None,
            "latest": timed[-1].timestamp_normalized or timed[-1].timestamp_original if timed else None,
            "earliest_original": timed[0].timestamp_original if timed else None,
            "latest_original": timed[-1].timestamp_original if timed else None,
            "earliest_tz": timed[0].timezone_info if timed else None,
            "latest_tz": timed[-1].timezone_info if timed else None,
        },
        "cross_evidence_highlights": cross_links[:10],
        "top_findings": [
            {
                "finding_id": f.finding_id,
                "severity": f.severity,
                "verification_status": f.verification_status,
                "title": f.title,
                "description": f.description,
                "supporting_evidence_ids": json.loads(f.supporting_evidence_ids_json or "[]"),
            }
            for f in sorted(
                findings,
                key=lambda x: (
                    0 if x.verification_status in {"Requires verification", "Requires further examination"} else 1,
                    0 if x.severity == "High priority" else 1,
                ),
            )
            if f.severity in {"High priority", "Medium priority"} and f.verification_status != "Rejected"
        ][:5],
    }
