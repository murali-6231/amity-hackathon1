"""Transparent deterministic contradiction & anomaly detection for CASEWEAVE v2."""

from __future__ import annotations

import hashlib
import json
import math
import statistics
from collections import defaultdict
from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session

from ..models import AnomalyFinding, Entity, EntityResolutionProposal, EvidenceFile, InvestigationEvent


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2.0) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2.0) ** 2
    return 2.0 * r * math.asin(min(1.0, math.sqrt(a)))


def _parse_dt(val: str | None) -> datetime | None:
    if not val or val.startswith("9999"):
        return None
    try:
        return datetime.fromisoformat(val[:19])
    except Exception:
        return None


def _stable_finding_id(case_id: str, category: str, title: str, used_ids: set[str]) -> str:
    digest = hashlib.sha256(f"{case_id}|{category}|{title}".encode("utf-8")).hexdigest()[:8].upper()
    prefix = f"FND-{case_id[:25]}-"
    candidate = f"{prefix}{digest}"[:40]
    suffix = 2
    while candidate in used_ids:
        tail = f"-{suffix}"
        candidate = f"{prefix}{digest[: max(4, 8 - len(tail))]}{tail}"[:40]
        suffix += 1
    used_ids.add(candidate)
    return candidate


def detect_case_anomalies(db: Session, case_id: str) -> list[AnomalyFinding]:
    existing = db.query(AnomalyFinding).filter(AnomalyFinding.case_id == case_id).all()
    prior_reviews = {
        (f.category, f.title): {
            "finding_id": f.finding_id,
            "verification_status": f.verification_status,
            "investigator_notes": f.investigator_notes,
            "reviewed_by": f.reviewed_by,
            "reviewed_at": f.reviewed_at,
        }
        for f in existing
    }
    db.query(AnomalyFinding).filter(AnomalyFinding.case_id == case_id).delete()

    evidence_files = db.query(EvidenceFile).filter(EvidenceFile.case_id == case_id).all()
    events = db.query(InvestigationEvent).filter(InvestigationEvent.case_id == case_id).order_by(InvestigationEvent.sort_key.asc()).all()
    entities = db.query(Entity).filter(Entity.case_id == case_id).all()
    proposals = db.query(EntityResolutionProposal).filter(EntityResolutionProposal.case_id == case_id).all()

    is_demo = any(ef.is_synthetic for ef in evidence_files)
    buf: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()

    def add_finding(*, category: str, severity: str, title: str, description: str, evidence_ids: list[str], timestamps: list[str], detection_method: str, explanation: str) -> None:
        key = (category, title)
        if key in seen:
            return
        seen.add(key)
        buf.append({
            "category": category,
            "severity": severity,
            "title": title,
            "description": description,
            "supporting_evidence_ids": sorted(set(evidence_ids)),
            "relevant_timestamps": [t for t in timestamps if t][:10],
            "detection_method": detection_method,
            "explanation": explanation,
        })

    for ef in evidence_files:
        if ef.extension_mismatch:
            add_finding(
                category="File Signature Mismatch",
                severity="High priority",
                title=f"Extension mismatch on {ef.original_filename}",
                description=f"'{ef.original_filename}' has extension '.{ef.declared_extension}', but its file signature matches '{ef.detected_format}' ({ef.magic_signature}).",
                evidence_ids=[ef.evidence_id],
                timestamps=[],
                detection_method="magic_byte_extension_check",
                explanation="A renamed extension may indicate accidental mislabeling or intentional file-type disguise. Verify file provenance.",
            )

    by_hash: dict[str, list[EvidenceFile]] = defaultdict(list)
    for ef in evidence_files:
        by_hash[ef.sha256_hash].append(ef)
    for sha, grp in by_hash.items():
        if len(grp) > 1:
            add_finding(
                category="Duplicate Evidence",
                severity="Information",
                title=f"Duplicate file content across {len(grp)} uploads",
                description=f"Files {', '.join(f'{g.original_filename} ({g.evidence_id})' for g in grp)} share the exact same SHA-256 fingerprint ({sha[:14]}...).",
                evidence_ids=[g.evidence_id for g in grp],
                timestamps=[],
                detection_method="sha256_exact_match",
                explanation="Identical files uploaded twice are harmless but noted so events aren't double-counted.",
            )

    geo_events: list[tuple[InvestigationEvent, datetime, datetime | None]] = []
    for ev in events:
        if ev.latitude is not None and ev.longitude is not None:
            dt = _parse_dt(ev.sort_key)
            if dt is not None:
                geo_events.append((ev, dt, _parse_dt(ev.timestamp_normalized)))

    for i in range(len(geo_events)):
        ev_a, dt_a, wall_a = geo_events[i]
        for j in range(i + 1, len(geo_events)):
            ev_b, dt_b, wall_b = geo_events[j]
            if ev_a.source_evidence_id == ev_b.source_evidence_id:
                continue
            delta_min = abs((dt_b - dt_a).total_seconds()) / 60.0
            tz_note = ""
            if delta_min > 30.0 and (ev_a.timezone_info == "UNKNOWN" or ev_b.timezone_info == "UNKNOWN") and wall_a and wall_b:
                wd = abs((wall_b - wall_a).total_seconds()) / 60.0
                if wd <= 30.0:
                    delta_min = wd
                    tz_note = " (compared on local wall-clock time because one file lacks timezone info)"
            if delta_min > 30.0:
                continue
            dist_km = _haversine_km(ev_a.latitude, ev_a.longitude, ev_b.latitude, ev_b.longitude)  # type: ignore[arg-type]
            if dist_km >= 3.0:
                speed = dist_km / max(delta_min / 60.0, 1.0 / 60.0)
                if speed > 100.0 or (delta_min <= 10.0 and dist_km >= 3.0):
                    add_finding(
                        category="Location & Time Conflict",
                        severity="High priority",
                        title=f"Two files show locations {dist_km:.1f} km apart within {delta_min:.1f} min",
                        description=f"{ev_a.source_evidence_id} ({ev_a.source_location}) records '{ev_a.location}' at {ev_a.timestamp_original}, while {ev_b.source_evidence_id} ({ev_b.source_location}) records '{ev_b.location}' at {ev_b.timestamp_original} (~{speed:.0f} km/h required){tz_note}.",
                        evidence_ids=[ev_a.source_evidence_id, ev_b.source_evidence_id],
                        timestamps=[ev_a.timestamp_normalized or "", ev_b.timestamp_normalized or ""],
                        detection_method="haversine_geotemporal_conflict",
                        explanation="Could be caused by clock drift, wrong timezone setting, GPS inaccuracy, or separate devices. Requires human verification.",
                    )

    ent_map = {e.entity_id: e for e in entities}
    timed = [(ev, _parse_dt(ev.sort_key)) for ev in events if not ev.is_missing_timestamp]
    timed = [(ev, dt) for ev, dt in timed if dt is not None]
    for i in range(len(timed)):
        ev_a, dt_a = timed[i]
        if not ev_a.location:
            continue
        ents_a = {eid for eid in json.loads(ev_a.entities_json or "[]") if eid in ent_map and ent_map[eid].entity_type in {"person", "phone", "device_id", "vehicle_reg"}}
        if not ents_a:
            continue
        for j in range(i + 1, len(timed)):
            ev_b, dt_b = timed[j]
            delta_min = abs((dt_b - dt_a).total_seconds()) / 60.0
            if delta_min > 15.0:
                break
            if not ev_b.location or ev_a.source_evidence_id == ev_b.source_evidence_id:
                continue
            shared = ents_a.intersection(set(json.loads(ev_b.entities_json or "[]")))
            if shared and ev_a.location.lower() != ev_b.location.lower():
                lbls = ", ".join(ent_map[eid].display_label for eid in sorted(shared)[:3])
                add_finding(
                    category="Location & Time Conflict",
                    severity="High priority",
                    title=f"Conflicting places for {lbls} within {delta_min:.0f} min",
                    description=f"{lbls} is associated with '{ev_a.location}' in {ev_a.source_evidence_id} and '{ev_b.location}' in {ev_b.source_evidence_id} at nearly the same time.",
                    evidence_ids=[ev_a.source_evidence_id, ev_b.source_evidence_id],
                    timestamps=[ev_a.timestamp_normalized or "", ev_b.timestamp_normalized or ""],
                    detection_method="shared_entity_location_conflict",
                    explanation="Verify device clock synchronization and whether the identifier was shared or moved.",
                )

    tz_groups: dict[str, set[str]] = defaultdict(set)
    for ev in events:
        if not ev.is_missing_timestamp:
            tz_groups[ev.timezone_info].add(ev.source_evidence_id)
    if len(tz_groups) >= 2 and "UNKNOWN" in tz_groups:
        known = sorted({eid for k, s in tz_groups.items() if k != "UNKNOWN" for eid in s})
        unk = sorted(tz_groups["UNKNOWN"])
        add_finding(
            category="Timezone Ambiguity",
            severity="Medium priority",
            title="Some files include timezones while others do not",
            description=f"{', '.join(unk)} lack timezone labels (marked UNKNOWN), whereas {', '.join(known)} specify timezones.",
            evidence_ids=unk + known,
            timestamps=[],
            detection_method="timezone_consistency_check",
            explanation="Without knowing the device's clock zone, naive timestamps may appear hours earlier or later than UTC/local records.",
        )

    missing_ts = [ev for ev in events if ev.is_missing_timestamp]
    if missing_ts:
        srcs = sorted({ev.source_evidence_id for ev in missing_ts})
        add_finding(
            category="Missing Information",
            severity="Requires verification",
            title=f"{len(missing_ts)} record(s) have no timestamp",
            description=f"Records across {', '.join(srcs)} lack valid timestamps and cannot be placed automatically in chronological order.",
            evidence_ids=srcs,
            timestamps=[],
            detection_method="timestamp_completeness_check",
            explanation="Review the source files directly to determine when those records occurred.",
        )

    for ef in evidence_files:
        if ef.detected_format in {"jpeg", "heic", "tiff"} and ef.status == "Successfully analysed":
            meta = json.loads(ef.metadata_json or "{}")
            if not any(k.endswith("DateTimeOriginal") or k.endswith("DateTime") for k in meta):
                add_finding(
                    category="Missing Metadata",
                    severity="Medium priority",
                    title=f"Photo '{ef.original_filename}' has no camera timestamp (EXIF)",
                    description=f"EXIF capture date/camera tags are missing from {ef.original_filename} ({ef.evidence_id}).",
                    evidence_ids=[ef.evidence_id],
                    timestamps=[],
                    detection_method="exif_completeness_check",
                    explanation="Messaging apps (e.g., WhatsApp) and screenshots often strip original EXIF metadata.",
                )
        if ef.status in {"Unsupported format", "Encrypted", "Corrupted", "Processing failed", "Partially analysed"}:
            sev = "Medium priority" if ef.status in {"Encrypted", "Corrupted", "Processing failed"} else "Low priority"
            add_finding(
                category="File Processing Limitation",
                severity=sev,
                title=f"{ef.status}: {ef.original_filename}",
                description=ef.error_message or ef.plain_summary or ef.extraction_summary or f"{ef.original_filename} ended with status {ef.status}.",
                evidence_ids=[ef.evidence_id],
                timestamps=[],
                detection_method="extraction_status_audit",
                explanation="Information inside partially analysed, encrypted, or unsupported files may not appear on the timeline or graph.",
            )

    # Exclude file/filesystem metadata timestamps (e.g. PDF creation date, LNK MAC times)
    # so file generation dates are never mistaken for gaps in incident activity.
    incident_timed = [
        (ev, dt) for ev, dt in timed
        if ev.event_type not in {"document_metadata", "lnk_metadata"} and ev.timestamp_precision != "day"
    ]
    if len(incident_timed) >= 4:
        deltas = [(incident_timed[k][1] - incident_timed[k - 1][1]).total_seconds() for k in range(1, len(incident_timed)) if (incident_timed[k][1] - incident_timed[k - 1][1]).total_seconds() > 0]
        if deltas:
            med = statistics.median(deltas)
            thresh = max(3600.0 * 3, med * 5.0)
            for k in range(1, len(incident_timed)):
                gap = (incident_timed[k][1] - incident_timed[k - 1][1]).total_seconds()
                if thresh <= gap <= 86400 * 30:
                    pa, dt_a = incident_timed[k - 1]
                    pb, dt_b = incident_timed[k]
                    add_finding(
                        category="Unusual Timeline Gap",
                        severity="Medium priority",
                        title=f"Unusual {gap/3600.0:.1f}-hour gap in recorded activity",
                        description=f"No events recorded between {dt_a.isoformat()} ({pa.source_evidence_id}) and {dt_b.isoformat()} ({pb.source_evidence_id}).",
                        evidence_ids=[pa.source_evidence_id, pb.source_evidence_id],
                        timestamps=[dt_a.isoformat(), dt_b.isoformat()],
                        detection_method="timeline_gap_detector",
                        explanation="Could indicate device power-off, missing logs, or normal inactivity.",
                    )

    for ent in entities:
        srcs = json.loads(ent.source_evidence_ids_json or "[]")
        if len(srcs) >= 2 and ent.entity_type in {"phone", "device_id", "vehicle_reg", "email", "ip", "account_id"}:
            add_finding(
                category="Cross-Evidence Identifier Match",
                severity="Information",
                title=f"{ent.entity_type.replace('_', ' ').title()} '{ent.display_label}' appears across {len(srcs)} files",
                description=f"Identifier {ent.display_label} connects {len(srcs)} separate evidence files ({', '.join(srcs[:6])}).",
                evidence_ids=srcs,
                timestamps=[t for t in (ent.first_seen, ent.last_seen) if t],
                detection_method="cross_evidence_entity_match",
                explanation="Shared identifiers across independent evidence files help correlate timelines; recurrence alone does not imply wrongdoing.",
            )

    for prop in [p for p in proposals if p.status == "pending"][:5]:
        add_finding(
            category="Possible Entity Match",
            severity="Requires verification",
            title=f"Verify if '{prop.entity_a_label}' and '{prop.entity_b_label}' are the same",
            description=f"{prop.reason} (Similarity: {prop.similarity_score:.0%}).",
            evidence_ids=[],
            timestamps=[],
            detection_method="entity_resolution_check",
            explanation="CASEWEAVE never merges similar names or phone formats automatically.",
        )

    created = []
    used_ids: set[str] = set()
    for item in buf:
        prev = prior_reviews.get((item["category"], item["title"]))
        fid = prev["finding_id"] if prev else _stable_finding_id(case_id, item["category"], item["title"], used_ids)
        used_ids.add(fid)
        has_prior_review = bool(
            prev
            and (
                prev["reviewed_by"] is not None
                or prev["reviewed_at"] is not None
                or prev["verification_status"] != "Requires verification"
                or (prev["investigator_notes"] or "").strip()
            )
        )
        f = AnomalyFinding(
            finding_id=fid,
            case_id=case_id,
            category=item["category"],
            severity=item["severity"],
            title=item["title"],
            description=item["description"],
            supporting_evidence_ids_json=json.dumps(item["supporting_evidence_ids"]),
            relevant_timestamps_json=json.dumps(item["relevant_timestamps"]),
            detection_method=item["detection_method"],
            explanation=item["explanation"],
            verification_status=prev["verification_status"] if has_prior_review else "Requires verification",
            investigator_notes=(prev["investigator_notes"] or "") if has_prior_review else "",
            reviewed_by=prev["reviewed_by"] if has_prior_review else None,
            reviewed_at=prev["reviewed_at"] if has_prior_review else None,
            is_synthetic=is_demo,
        )
        db.add(f)
        created.append(f)
    db.flush()
    return created
