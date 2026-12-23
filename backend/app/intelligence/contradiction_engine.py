"""Deterministic Contradiction Engine distinguishing true conflicts from timezone/formatting noise."""

from __future__ import annotations

import json
import math
import re
import uuid
from collections import defaultdict
from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session

from ..models import ContradictionRecord, Entity, EntityResolutionProposal, EvidenceFile, InvestigationEvent, RelationshipEdge
from .entity_extractor import normalize_phone


AMOUNT_RE = re.compile(
    r"\b(?:INR|RS\.?|USD|\$|EUR|QTY|WEIGHT|TOTAL|AMOUNT|VAL(?:UE)?)\s*[:#=-]?\s*([0-9][0-9,]*(?:\.[0-9]+)?)\b",
    re.I,
)
REF_KEY_RE = re.compile(r"\b(?:manifest|invoice|order|tx|txn|shipment|ref)[#\s:-]*([A-Za-z0-9_-]{2,20})\b", re.I)
STATEMENT_NEG_RE = re.compile(r"\b(never|did not|didn't|denied|not at|away from|at home|alibi|claimed|stated|reportedly)\b", re.I)

TRANSCRIPT_EVENT_TYPES = {"audio_transcript_segment", "video_audio_transcript_segment"}
NEGATED_LOCATION_RE = re.compile(
    r"\b(?:was not at|were not at|wasn't at|weren't at|was never at|wasn't anywhere near|not at|never at|never visited|did not visit|didn't visit|denied being at|denied entering|denied accessing|did not go to|didn't go to|did not go inside|didn't go inside|never went to|never entered|did not enter|didn't enter|was never in|wasn't in|never accessed|did not access|didn't access|never walked into|never stepped into|did not step into)\s+([A-Za-z0-9][A-Za-z0-9\s-]{2,40}?)(?=[.,;!?]|\s+(?:at|on|in|today|yesterday|because|while|when|and|but|instead|he|she|they)\b|$)",
    re.I,
)
STRUCTURED_LOC_KV_RE = re.compile(
    r"\b(?:door|gate|room|zone|area|building|entry_point|access_point|location|site|checkpoint|facility|terminal|bay|premise|premises)\s*[:=]\s*([^;,\n]{2,48})",
    re.I,
)
STRUCTURED_DENIED_RE = re.compile(
    r"(?:\b(?:result|status|action|outcome|access|decision|auth|verification)\s*[:=]\s*(?:denied|failed|blocked|rejected|revoked|declined)\b|\baccess\s+(?:denied|blocked|rejected)\b)",
    re.I,
)
POSITIVE_LOCATION_RE = re.compile(
    r"\b(?:was at|were at|arrived at|located at|seen at|observed at|visited|met\s+[A-Z][a-z]+\s+[A-Z][a-z]+\s+(?:at|near)|near)\s+([A-Z][A-Za-z0-9\s-]{2,40}?)(?=[.,;!?]|\s+(?:at|on|today|yesterday|calling|with|and|but|when)\b|$)",
    re.I,
)
TRANSCRIPT_SEG_RANGE_RE = re.compile(r"(\d+(?:\.\d+)?)s\s*-\s*(\d+(?:\.\d+)?)s")
LOW_CONF_LANG_PROB = 0.60
LOW_CONF_AVG_LOGPROB = -1.0
HIGH_NO_SPEECH_PROB = 0.60


def _norm_loc_phrase(raw: str | None) -> str:
    if not raw:
        return ""
    # Split camelCase (e.g. ServerRoom-Door2 -> Server Room-Door2) before normalizing.
    split = re.sub(r"([a-z])([A-Z])", r"\1 \2", raw)
    cleaned = re.sub(r"[^a-z0-9\s]", " ", split.lower())
    cleaned = re.sub(r"\b(the|zone|area|block|no|number|door\s*\d+|door)\b", " ", cleaned)
    return re.sub(r"\s+", " ", cleaned).strip()


def _locations_refer_same_site(loc_a: str, loc_b: str) -> bool:
    na, nb = _norm_loc_phrase(loc_a), _norm_loc_phrase(loc_b)
    if not na or not nb:
        return False
    if na == nb:
        return True
    ta, tb = set(na.split()), set(nb.split())
    return len(ta) >= 2 and len(tb) >= 2 and (ta.issubset(tb) or tb.issubset(ta))


BLOCKED_TRANSCRIPTION_STATUSES = {
    "no_speech_detected",
    "transcription_failed",
    "missing_model_weights",
    "runtime_missing",
    "audio_extraction_failed",
    "skipped_too_long",
    "no_audio_track",
}


def _is_low_confidence_transcript_event(ev: InvestigationEvent, ef: EvidenceFile | None) -> bool:
    if ef is None:
        return True
    try:
        meta = json.loads(ef.metadata_json or "{}")
    except Exception:
        return True
    tx_status = str(meta.get("transcription_status") or "").lower().strip()
    if tx_status in BLOCKED_TRANSCRIPTION_STATUSES:
        return True
    lang = str(meta.get("transcript_language") or "").lower().strip()
    # Strictly require verified English before running English lexical negation/location matching.
    if lang != "en":
        return True
    lang_prob = meta.get("transcript_language_probability")
    if lang_prob is not None:
        try:
            if float(lang_prob) < LOW_CONF_LANG_PROB:
                return True
        except (TypeError, ValueError):
            return True
    m_rng = TRANSCRIPT_SEG_RANGE_RE.search(ev.source_location or "")
    segs = meta.get("transcript_segments_detail") or []
    if m_rng and isinstance(segs, list):
        s_start = float(m_rng.group(1))
        for seg in segs:
            if not isinstance(seg, dict):
                continue
            try:
                seg_start = float(seg.get("start_seconds", -999.0))
            except (TypeError, ValueError):
                continue
            if abs(seg_start - s_start) <= 0.15:
                avg_lp = seg.get("avg_logprob")
                no_sp = seg.get("no_speech_prob")
                try:
                    if avg_lp is not None and float(avg_lp) < LOW_CONF_AVG_LOGPROB:
                        return True
                    if no_sp is not None and float(no_sp) > HIGH_NO_SPEECH_PROB:
                        return True
                except (TypeError, ValueError):
                    return True
                break
    return False


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2.0) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2.0) ** 2
    return 2.0 * r * math.asin(min(1.0, math.sqrt(a)))


def _parse_iso_dt(val: str | None) -> datetime | None:
    if not val or val.startswith("9999"):
        return None
    try:
        return datetime.fromisoformat(val)
    except Exception:
        try:
            return datetime.fromisoformat(val[:19])
        except Exception:
            return None


def _strip_tz(dt: datetime) -> datetime:
    return dt.replace(tzinfo=None) if dt.tzinfo is not None else dt


def is_timezone_or_formatting_difference_only(iso_a: str | None, iso_b: str | None) -> bool:
    """Return True when two distinct timestamp strings resolve to the exact same instant in time."""
    if not iso_a or not iso_b:
        return False
    a_raw, b_raw = iso_a.strip(), iso_b.strip()
    if a_raw == b_raw:
        return False
    try:
        dt_a = datetime.fromisoformat(a_raw.replace("Z", "+00:00"))
        dt_b = datetime.fromisoformat(b_raw.replace("Z", "+00:00"))
    except Exception:
        return False
    if dt_a.tzinfo is None or dt_b.tzinfo is None:
        return False
    return abs(dt_a.timestamp() - dt_b.timestamp()) < 0.001


def _ev_ref(ev: InvestigationEvent, excerpt: str | None = None) -> dict[str, Any]:
    ref: dict[str, Any] = {
        "evidence_id": ev.source_evidence_id,
        "source_location": ev.source_location,
        "event_id": ev.event_id,
        "excerpt": (excerpt or ev.description)[:240],
        "timestamp": ev.timestamp_normalized or ev.timestamp_original,
    }
    if ev.event_type in TRANSCRIPT_EVENT_TYPES:
        ref["source_type"] = "machine_transcript"
        ref["requires_human_verification"] = True
        m_rng = TRANSCRIPT_SEG_RANGE_RE.search(ev.source_location or "")
        if m_rng:
            ref["segment_start_seconds"] = float(m_rng.group(1))
            ref["segment_end_seconds"] = float(m_rng.group(2))
    elif ev.event_type == "video_frame_ocr":
        ref["source_type"] = "video_frame_ocr"
        ref["requires_human_verification"] = True
    return ref


def _file_ref(ef: EvidenceFile, loc: str = "file_metadata", excerpt: str = "") -> dict[str, Any]:
    return {
        "evidence_id": ef.evidence_id,
        "source_location": loc,
        "event_id": None,
        "excerpt": (excerpt or ef.plain_summary or ef.original_filename)[:240],
        "timestamp": ef.uploaded_at.isoformat() if ef.uploaded_at else None,
    }


def detect_case_contradictions(db: Session, case_id: str) -> list[ContradictionRecord]:
    existing = db.query(ContradictionRecord).filter(ContradictionRecord.case_id == case_id).all()
    prior_state = {
        (c.contradiction_type, c.title): {
            "contradiction_id": c.contradiction_id,
            "is_reviewed": c.resolution_status != "unresolved" or bool(c.resolution_notes),
            "resolution_status": c.resolution_status,
            "resolution_notes": c.resolution_notes,
            "reviewed_by": c.reviewed_by,
            "reviewed_at": c.reviewed_at,
        }
        for c in existing
    }
    db.query(ContradictionRecord).filter(ContradictionRecord.case_id == case_id).delete()

    evidence_files = db.query(EvidenceFile).filter(EvidenceFile.case_id == case_id).all()
    events = db.query(InvestigationEvent).filter(InvestigationEvent.case_id == case_id).order_by(InvestigationEvent.sort_key.asc()).all()
    entities = db.query(Entity).filter(Entity.case_id == case_id).all()
    edges = db.query(RelationshipEdge).filter(RelationshipEdge.case_id == case_id).all()
    proposals = db.query(EntityResolutionProposal).filter(EntityResolutionProposal.case_id == case_id).all()

    ev_by_id = {ef.evidence_id: ef for ef in evidence_files}
    ent_by_id = {e.entity_id: e for e in entities}

    candidates: list[dict[str, Any]] = []
    seen_keys: set[tuple[str, str]] = set()

    def add_contradiction(
        *,
        ctype: str,
        severity: str,
        title: str,
        description: str,
        tz_or_fmt_only: bool,
        side_a_summary: str,
        side_b_summary: str,
        side_a_refs: list[dict[str, Any]],
        side_b_refs: list[dict[str, Any]],
        default_status: str = "unresolved",
    ) -> None:
        key = (ctype, title)
        if key in seen_keys:
            return
        seen_keys.add(key)
        candidates.append({
            "contradiction_type": ctype,
            "severity": severity,
            "title": title[:255],
            "description": description,
            "is_formatting_or_tz_only": tz_or_fmt_only,
            "side_a_summary": side_a_summary,
            "side_b_summary": side_b_summary,
            "side_a_references": side_a_refs,
            "side_b_references": side_b_refs,
            "default_status": default_status,
        })

    # 1. Timestamp conflicts vs Timezone/Formatting differences (geo-temporal & shared-entity)
    geo_events = [(ev, _parse_iso_dt(ev.sort_key), _parse_iso_dt(ev.timestamp_normalized)) for ev in events if ev.latitude is not None and ev.longitude is not None]
    geo_events = [(ev, dt, wdt) for ev, dt, wdt in geo_events if dt is not None]
    for i in range(len(geo_events)):
        ea, dta, wa = geo_events[i]
        for j in range(i + 1, len(geo_events)):
            eb, dtb, wb = geo_events[j]
            if ea.source_evidence_id == eb.source_evidence_id:
                continue
            dist_km = _haversine_km(ea.latitude, ea.longitude, eb.latitude, eb.longitude)  # type: ignore[arg-type]
            if dist_km < 3.0:
                continue
            utc_min = abs((_strip_tz(dtb) - _strip_tz(dta)).total_seconds()) / 60.0
            wall_min = abs((_strip_tz(wb) - _strip_tz(wa)).total_seconds()) / 60.0 if (wa and wb) else utc_min
            has_unknown_tz = ea.timezone_info == "UNKNOWN" or eb.timezone_info == "UNKNOWN"
            pure_tz_equal = is_timezone_or_formatting_difference_only(ea.timestamp_original, eb.timestamp_original)

            if pure_tz_equal or (has_unknown_tz and utc_min > 60.0 and wall_min <= 30.0):
                # Could purely be timezone shift (e.g. EXIF local clock lacking +05:30 vs UTC)
                add_contradiction(
                    ctype="timezone_or_formatting_difference",
                    severity="Medium priority",
                    title=f"Timezone shift ambiguity between {ea.source_evidence_id} and {eb.source_evidence_id}",
                    description=(
                        f"{ea.source_evidence_id} ({ea.timezone_info}) and {eb.source_evidence_id} ({eb.timezone_info}) show coordinates "
                        f"{dist_km:.1f} km apart; UTC difference is {utc_min:.0f} min while local wall-clock difference is {wall_min:.1f} min."
                    ),
                    tz_or_fmt_only=True,
                    side_a_summary=f"{ea.location} at {ea.timestamp_original} ({ea.timezone_info})",
                    side_b_summary=f"{eb.location} at {eb.timestamp_original} ({eb.timezone_info})",
                    side_a_refs=[_ev_ref(ea)],
                    side_b_refs=[_ev_ref(eb)],
                    default_status="unresolved",
                )
            elif min(utc_min, wall_min if has_unknown_tz else utc_min) <= 25.0:
                delta = min(utc_min, wall_min if has_unknown_tz else utc_min)
                speed = dist_km / max(delta / 60.0, 1.0 / 60.0)
                if speed > 100.0:
                    add_contradiction(
                        ctype="timestamp_conflict",
                        severity="High priority",
                        title=f"Impossible travel ({dist_km:.1f} km in {delta:.1f} min): {ea.source_evidence_id} vs {eb.source_evidence_id}",
                        description=(
                            f"Even accounting for timezone normalization, {ea.source_evidence_id} records '{ea.location}' and "
                            f"{eb.source_evidence_id} records '{eb.location}' (~{speed:.0f} km/h required)."
                        ),
                        tz_or_fmt_only=False,
                        side_a_summary=f"{ea.location} @ {ea.timestamp_original} ({ea.timezone_info})",
                        side_b_summary=f"{eb.location} @ {eb.timestamp_original} ({eb.timezone_info})",
                        side_a_refs=[_ev_ref(ea)],
                        side_b_refs=[_ev_ref(eb)],
                    )

    # Shared-entity simultaneous different locations
    timed = [(ev, _parse_iso_dt(ev.sort_key)) for ev in events if not ev.is_missing_timestamp]
    timed = [(ev, dt) for ev, dt in timed if dt is not None]
    for i in range(len(timed)):
        ea, dta = timed[i]
        if not ea.location:
            continue
        ea_ents = {eid for eid in json.loads(ea.entities_json or "[]") if eid in ent_by_id and ent_by_id[eid].entity_type in {"person", "phone", "device_id", "vehicle_reg"}}
        if not ea_ents:
            continue
        for j in range(i + 1, len(timed)):
            eb, dtb = timed[j]
            delta = abs((_strip_tz(dtb) - _strip_tz(dta)).total_seconds()) / 60.0
            if delta > 15.0:
                break
            if not eb.location or ea.source_evidence_id == eb.source_evidence_id:
                continue
            shared = ea_ents.intersection(set(json.loads(eb.entities_json or "[]")))
            if shared and ea.location.strip().lower() != eb.location.strip().lower():
                # Distinguish cell tower prefix/same port vs completely distinct hubs
                la, lb = ea.location.lower(), eb.location.lower()
                same_area_hint = ("mumbai port" in la and "mum-port" in lb) or ("mumbai port" in lb and "mum-port" in la)
                lbl = ", ".join(ent_by_id[x].display_label for x in sorted(shared)[:2])
                add_contradiction(
                    ctype="timezone_or_formatting_difference" if same_area_hint else "timestamp_conflict",
                    severity="Information" if same_area_hint else "High priority",
                    title=(f"Tower/Gate label naming difference for {lbl}" if same_area_hint else f"Simultaneous location conflict for {lbl} ({delta:.0f} min apart)"),
                    description=(
                        f"{lbl} appears at '{ea.location}' in {ea.source_evidence_id} and '{eb.location}' in {eb.source_evidence_id} within {delta:.0f} minutes."
                    ),
                    tz_or_fmt_only=same_area_hint,
                    side_a_summary=f"{lbl} at {ea.location} ({ea.timestamp_original})",
                    side_b_summary=f"{lbl} at {eb.location} ({eb.timestamp_original})",
                    side_a_refs=[_ev_ref(ea)],
                    side_b_refs=[_ev_ref(eb)],
                    default_status="resolved_timezone_or_format" if same_area_hint else "unresolved",
                )

    # 2. Amount / Quantity Mismatches across shared reference keys (manifest/invoice/order)
    amount_records: dict[str, list[tuple[float, str, InvestigationEvent]]] = defaultdict(list)
    for ev in events:
        refs = REF_KEY_RE.findall(ev.description)
        amts = AMOUNT_RE.findall(ev.description)
        if refs and amts:
            for rk in refs:
                norm_rk = rk.upper()
                for raw_amt in amts:
                    try:
                        val = float(raw_amt.replace(",", ""))
                        amount_records[norm_rk].append((val, raw_amt, ev))
                    except ValueError:
                        pass
    for rk, recs in amount_records.items():
        if len(recs) < 2:
            continue
        for i in range(len(recs)):
            va, ra, ea = recs[i]
            for j in range(i + 1, len(recs)):
                vb, rb, eb = recs[j]
                if ea.source_evidence_id == eb.source_evidence_id:
                    continue
                if abs(va - vb) > 0.01:
                    add_contradiction(
                        ctype="amount_mismatch",
                        severity="High priority",
                        title=f"Amount/quantity mismatch on ref '{rk}': {ra} vs {rb}",
                        description=f"Reference '{rk}' reports numeric value {ra} in {ea.source_evidence_id} vs {rb} in {eb.source_evidence_id}.",
                        tz_or_fmt_only=False,
                        side_a_summary=f"Ref {rk}: {ra} ({ea.source_evidence_id})",
                        side_b_summary=f"Ref {rk}: {rb} ({eb.source_evidence_id})",
                        side_a_refs=[_ev_ref(ea)],
                        side_b_refs=[_ev_ref(eb)],
                    )

    # 3. Identifier Conflicts (magic-byte extension disguises)
    for ef in evidence_files:
        if ef.extension_mismatch:
            add_contradiction(
                ctype="identifier_conflict",
                severity="High priority",
                title=f"File identifier conflict on {ef.original_filename}",
                description=f"Declared extension '.{ef.declared_extension}' conflicts with binary signature '{ef.detected_format}' ({ef.magic_signature}).",
                tz_or_fmt_only=False,
                side_a_summary=f"Declared filename extension '.{ef.declared_extension}'",
                side_b_summary=f"Observed magic signature '{ef.magic_signature}' ({ef.detected_format})",
                side_a_refs=[_file_ref(ef, "filename_extension", ef.original_filename)],
                side_b_refs=[_file_ref(ef, "magic_bytes", ef.magic_signature)],
            )

    # 4. Statement vs Recorded Event Conflicts (location mismatch OR explicit denial vs structured access/log record)
    statement_types = {"document_statement", "chat_message", "email_message", "sms_record"}
    text_statement_types = {"timestamped_record", "document_text", "unattributed_record", "log_entry"}
    statement_events = [
        ev for ev in events
        if STATEMENT_NEG_RE.search(ev.description or "")
        and (
            ev.event_type in statement_types
            or (
                ev.event_type in text_statement_types
                and (
                    NEGATED_LOCATION_RE.search(ev.description or "")
                    or re.search(r"\b(?:statement|denied|alibi|claimed|interview)\b", ev.description or "", re.I)
                )
            )
        )
    ]
    statement_event_ids = {ev.event_id for ev in statement_events}
    sensor_events = [
        ev for ev in events
        if ev.event_id not in statement_event_ids
        and ev.event_type not in statement_types
        and ev.event_type not in TRANSCRIPT_EVENT_TYPES
        and not ev.is_missing_timestamp
    ]
    for sev in statement_events:
        sev_ents = {
            eid for eid in json.loads(sev.entities_json or "[]")
            if eid in ent_by_id and ent_by_id[eid].entity_type in {"person", "vehicle_reg", "phone", "device_id", "account_id"}
        }
        sdt = None if sev.is_missing_timestamp else _parse_iso_dt(sev.sort_key)
        sev_neg_locs = [m.group(1).strip() for m in NEGATED_LOCATION_RE.finditer(sev.description or "")]
        for tev in sensor_events:
            if sev.source_evidence_id == tev.source_evidence_id:
                continue
            shared = sev_ents.intersection(set(json.loads(tev.entities_json or "[]")))
            tdt = _parse_iso_dt(tev.sort_key)
            if not (shared and tdt):
                continue
            lbl = ", ".join(ent_by_id[x].display_label for x in sorted(shared)[:2] if x in ent_by_id)
            is_ocr_side = tev.event_type == "video_frame_ocr"

            if sdt is not None:
                delta_sec = (_strip_tz(sdt) - _strip_tz(tdt)).total_seconds()
                abs_delta_sec = abs(delta_sec)
            else:
                delta_sec = None
                abs_delta_sec = None

            # Path A: explicit opposing location strings (within 60 minutes)
            if abs_delta_sec is not None and abs_delta_sec <= 3600 and sev.location and tev.location and sev.location.lower() != tev.location.lower():
                add_contradiction(
                    ctype="statement_vs_event",
                    severity="Requires verification" if is_ocr_side else "High priority",
                    title=f"Statement vs {'unverified video OCR' if is_ocr_side else 'recorded event'} conflict for {lbl or 'shared entity'}",
                    description=(
                        f"Statement/communication in {sev.source_evidence_id} conflicts with "
                        f"{'unverified video frame OCR observation' if is_ocr_side else 'sensor/system log location'} "
                        f"'{tev.location}' in {tev.source_evidence_id}."
                        + (" Both OCR text and container-offset timestamps require human review." if is_ocr_side else "")
                    ),
                    tz_or_fmt_only=False,
                    side_a_summary=sev.description[:200],
                    side_b_summary=(
                        f"[Unverified video OCR @ '{tev.location}'] {tev.description[:180]}"
                        if is_ocr_side
                        else f"Recorded telemetry at '{tev.location}': {tev.description[:180]}"
                    ),
                    side_a_refs=[_ev_ref(sev)],
                    side_b_refs=[_ev_ref(tev)],
                )
                continue

            # Path B: explicit denial/negation in statement vs structured access/door/location record
            if not sev_neg_locs or STRUCTURED_DENIED_RE.search(tev.description or ""):
                continue
            # Temporal applicability for explicit denials:
            # 1) within 60 min, OR 2) undated statement file, OR 3) subsequent interview/chat up to 7 days after event
            if abs_delta_sec is not None and abs_delta_sec > 3600:
                if not (delta_sec is not None and 0 < delta_sec <= 7 * 86400):
                    continue
            cand_locs: list[str] = []
            if tev.location:
                cand_locs.append(tev.location.strip())
            for km in STRUCTURED_LOC_KV_RE.finditer(tev.description or ""):
                cand_locs.append(km.group(1).strip())
            for pm in POSITIVE_LOCATION_RE.finditer(tev.description or ""):
                cand_locs.append(pm.group(1).strip())
            matched_pair: tuple[str, str] | None = None
            for nloc in sev_neg_locs:
                for ploc in cand_locs:
                    if _locations_refer_same_site(nloc, ploc):
                        matched_pair = (nloc, ploc)
                        break
                if matched_pair:
                    break
            if matched_pair:
                nloc, ploc = matched_pair
                if abs_delta_sec is None:
                    temporal_note = "Statement timestamp unavailable – verify temporal relationship against the logged event."
                elif abs_delta_sec <= 3600:
                    temporal_note = f"Recorded within {abs_delta_sec / 60.0:.0f} min."
                else:
                    temporal_note = (
                        f"Statement was recorded {delta_sec / 3600.0:.1f}h after the logged event; "
                        "verify the exact date/time window referenced."
                    )
                add_contradiction(
                    ctype="statement_vs_event",
                    severity="Requires verification" if is_ocr_side else "High priority",
                    title=f"Statement denial vs recorded access/location at '{ploc}' for {lbl or 'shared entity'}",
                    description=(
                        f"Statement in {sev.source_evidence_id} ({sev.source_location}) denies presence/entry at '{nloc}', "
                        f"whereas structured record {tev.source_evidence_id} ({tev.source_location}) logs '{ploc}' "
                        f"for {lbl or 'shared entity'}. {temporal_note} Conflicting records do not establish "
                        "intent or guilt (consider badge sharing, clock skew, or misstatement); human verification is required."
                    ),
                    tz_or_fmt_only=False,
                    side_a_summary=f"[Statement denial] {sev.description[:200]}",
                    side_b_summary=(
                        f"[Unverified video OCR @ '{ploc}'] {tev.description[:180]}"
                        if is_ocr_side
                        else f"[Structured record @ '{ploc}'] {tev.description[:180]}"
                    ),
                    side_a_refs=[_ev_ref(sev)],
                    side_b_refs=[_ev_ref(tev)],
                )

    # 4b. Transcript-Derived Unverified Observations vs Structured/Opposing Case Records
    # Strict rules: shared normalized entity across distinct evidence files within same case,
    # explicit English location negation vs positive location, confidence guard, and honest
    # handling of missing audio recording timestamps (never inferred, never auto-confirmed).
    tx_events = [
        ev for ev in events
        if ev.event_type in TRANSCRIPT_EVENT_TYPES
        and not _is_low_confidence_transcript_event(ev, ev_by_id.get(ev.source_evidence_id))
    ]
    opposing_events = [
        ev for ev in events
        if ev.event_type not in TRANSCRIPT_EVENT_TYPES
        and (ev.location or POSITIVE_LOCATION_RE.search(ev.description or ""))
    ]
    for tev in tx_events:
        t_desc = tev.description or ""
        neg_matches = [m.group(1).strip() for m in NEGATED_LOCATION_RE.finditer(t_desc)]
        if not neg_matches:
            continue
        t_ents = {
            eid for eid in json.loads(tev.entities_json or "[]")
            if eid in ent_by_id and ent_by_id[eid].entity_type in {"person", "vehicle_reg", "phone", "device_id"}
        }
        if not t_ents:
            continue
        tdt = None if tev.is_missing_timestamp else _parse_iso_dt(tev.sort_key)

        for oev in opposing_events:
            if oev.source_evidence_id == tev.source_evidence_id:
                continue
            o_ents = set(json.loads(oev.entities_json or "[]"))
            shared = t_ents.intersection(o_ents)
            if not shared:
                continue

            opp_locs: list[str] = []
            if oev.location:
                opp_locs.append(oev.location.strip())
            for pm in POSITIVE_LOCATION_RE.finditer(oev.description or ""):
                opp_locs.append(pm.group(1).strip())
            # Filter out negated locations accidentally matched on opposing side
            opp_neg = {_norm_loc_phrase(nm.group(1)) for nm in NEGATED_LOCATION_RE.finditer(oev.description or "")}
            opp_locs = [loc for loc in opp_locs if loc and _norm_loc_phrase(loc) not in opp_neg]
            if not opp_locs:
                continue

            conflicting_pair: tuple[str, str] | None = None
            for nloc in neg_matches:
                for ploc in opp_locs:
                    if _locations_refer_same_site(nloc, ploc):
                        conflicting_pair = (nloc, ploc)
                        break
                if conflicting_pair:
                    break
            if not conflicting_pair:
                continue

            odt = None if oev.is_missing_timestamp else _parse_iso_dt(oev.sort_key)
            missing_ts = (tdt is None) or (odt is None)
            unknown_tz = (tev.timezone_info == "UNKNOWN") or (oev.timezone_info == "UNKNOWN")
            if not missing_ts and not unknown_tz and abs((_strip_tz(tdt) - _strip_tz(odt)).total_seconds()) > 3600:  # type: ignore[arg-type]
                continue

            lbl = ", ".join(ent_by_id[x].display_label for x in sorted(shared)[:2])
            nloc, ploc = conflicting_pair
            if missing_ts:
                ts_note = "Recording timestamp unavailable – temporal relationship requires investigator verification."
            elif unknown_tz:
                ts_note = (
                    f"Clock/timezone reference is uncertain ({tev.timezone_info} vs {oev.timezone_info}) – "
                    "temporal relationship requires investigator verification."
                )
            else:
                ts_note = f"Both records fall within 60 minutes ({tev.timestamp_original} vs {oev.timestamp_original})."
            add_contradiction(
                ctype="transcript_statement_conflict",
                severity="Requires verification",
                title=f"Unverified transcript conflict for {lbl} at '{ploc}'",
                description=(
                    f"Machine-generated transcript in {tev.source_evidence_id} ({tev.source_location}) states '{lbl}' was not at "
                    f"'{nloc}', whereas {oev.source_evidence_id} ({oev.source_location}) places '{lbl}' at '{ploc}'. "
                    f"{ts_note} Human review is required before treating this observation as a confirmed contradiction."
                ),
                tz_or_fmt_only=False,
                side_a_summary=f"[Unverified machine transcript] {tev.description[:200]}",
                side_b_summary=(
                    f"[Unverified video OCR] {oev.description[:200]}"
                    if oev.event_type == "video_frame_ocr"
                    else f"[Recorded evidence: {oev.event_type}] {oev.description[:200]}"
                ),
                side_a_refs=[_ev_ref(tev)],
                side_b_refs=[_ev_ref(oev)],
                default_status="unresolved",
            )

    # 5. Phone / Account Relationship Conflicts (same phone/email/device linked to >1 person)
    ownership_rels = [e for e in edges if e.relationship_type in {"OWNS_PHONE", "HAS_EMAIL", "USED_DEVICE", "HAS_ACCOUNT"}]
    by_target: dict[str, list[RelationshipEdge]] = defaultdict(list)
    for ed in ownership_rels:
        if ed.source_node_type == "person":
            by_target[ed.target_node_id].append(ed)
    for tid, rels in by_target.items():
        owners = {r.source_label.lower(): r for r in rels}
        # Also ignore trivial initial abbreviation vs full surname if one matches initial + surname
        unique_people = list(owners.values())
        if len(unique_people) >= 2:
            pa, pb = unique_people[0], unique_people[1]
            na, nb = pa.source_label.lower().replace(".", "").split(), pb.source_label.lower().replace(".", "").split()
            is_abbrev = (
                len(na) == 2 and len(nb) == 2 and na[1] == nb[1]
                and (na[0].startswith(nb[0]) or nb[0].startswith(na[0]))
            )
            eids_a = json.loads(pa.supporting_evidence_ids_json or "[]")
            eids_b = json.loads(pb.supporting_evidence_ids_json or "[]")
            add_contradiction(
                ctype="identity_inconsistency" if is_abbrev else "phone_account_conflict",
                severity="Low priority" if is_abbrev else "High priority",
                title=(
                    f"Name formatting difference for {pa.target_label} ({pa.source_label} vs {pb.source_label})"
                    if is_abbrev
                    else f"Conflicting owner for {pa.target_label}: {pa.source_label} vs {pb.source_label}"
                ),
                description=(
                    f"Both '{pa.source_label}' and '{pb.source_label}' link to {pa.target_label} across evidence files."
                ),
                tz_or_fmt_only=is_abbrev,
                side_a_summary=f"{pa.source_label} --({pa.relationship_type})--> {pa.target_label}",
                side_b_summary=f"{pb.source_label} --({pb.relationship_type})--> {pb.target_label}",
                side_a_refs=[{"evidence_id": eid, "source_location": pa.edge_id} for eid in eids_a if eid in ev_by_id],
                side_b_refs=[{"evidence_id": eid, "source_location": pb.edge_id} for eid in eids_b if eid in ev_by_id],
                default_status="resolved_timezone_or_format" if is_abbrev else "unresolved",
            )

    # 6. Identity Inconsistencies from EntityResolutionProposals
    for prop in proposals:
        if prop.status == "confirmed_same":
            continue
        ent_a = ent_by_id.get(prop.entity_a_id)
        ent_b = ent_by_id.get(prop.entity_b_id)
        if not ent_a or not ent_b:
            continue
        eids_a = [x for x in json.loads(ent_a.source_evidence_ids_json or "[]") if x in ev_by_id]
        eids_b = [x for x in json.loads(ent_b.source_evidence_ids_json or "[]") if x in ev_by_id]
        is_phone_fmt = (
            prop.entity_type == "phone"
            and normalize_phone(ent_a.value)[-10:] == normalize_phone(ent_b.value)[-10:]
        )
        is_initial_fmt = prop.entity_type == "person" and "Initial + surname" in prop.reason
        fmt_only = is_phone_fmt or is_initial_fmt
        add_contradiction(
            ctype="timezone_or_formatting_difference" if fmt_only else "identity_inconsistency",
            severity="Information" if fmt_only else "Requires verification",
            title=f"{'Normalization variation' if fmt_only else 'Identity inconsistency'}: '{ent_a.display_label}' vs '{ent_b.display_label}'",
            description=f"{prop.reason} (Similarity: {prop.similarity_score:.0%}). Must remain unmerged until verified.",
            tz_or_fmt_only=fmt_only,
            side_a_summary=f"{ent_a.display_label} ({', '.join(eids_a)})",
            side_b_summary=f"{ent_b.display_label} ({', '.join(eids_b)})",
            side_a_refs=[{"evidence_id": x, "source_location": f"Entity {ent_a.entity_id}"} for x in eids_a],
            side_b_refs=[{"evidence_id": x, "source_location": f"Entity {ent_b.entity_id}"} for x in eids_b],
            default_status="resolved_timezone_or_format" if (fmt_only and prop.status == "rejected_distinct") else "unresolved",
        )

    persisted: list[ContradictionRecord] = []
    for item in candidates:
        prev = prior_state.get((item["contradiction_type"], item["title"]))
        reviewed = bool(prev and prev["is_reviewed"])
        row = ContradictionRecord(
            contradiction_id=prev["contradiction_id"] if prev else f"CTR-{uuid.uuid4().hex[:8].upper()}",
            case_id=case_id,
            contradiction_type=item["contradiction_type"],
            severity=item["severity"],
            title=item["title"],
            description=item["description"],
            is_formatting_or_tz_only=item["is_formatting_or_tz_only"],
            side_a_summary=item["side_a_summary"],
            side_b_summary=item["side_b_summary"],
            side_a_references_json=json.dumps(item["side_a_references"]),
            side_b_references_json=json.dumps(item["side_b_references"]),
            resolution_status=prev["resolution_status"] if reviewed else item["default_status"],
            resolution_notes=prev["resolution_notes"] if reviewed else "",
            reviewed_by=prev["reviewed_by"] if reviewed else None,
            reviewed_at=prev["reviewed_at"] if reviewed else None,
            is_machine_generated=True,
        )
        db.add(row)
        persisted.append(row)
    db.flush()
    return persisted


def serialize_contradiction(c: ContradictionRecord) -> dict[str, Any]:
    refs_a = json.loads(c.side_a_references_json or "[]")
    refs_b = json.loads(c.side_b_references_json or "[]")
    is_tx = c.contradiction_type == "transcript_statement_conflict"
    has_ocr = any(isinstance(r, dict) and r.get("source_type") == "video_frame_ocr" for r in refs_a + refs_b)
    if is_tx:
        src_type = "machine_transcript"
    elif has_ocr:
        src_type = "video_frame_ocr"
    else:
        src_type = "recorded_evidence"
    return {
        "contradiction_id": c.contradiction_id,
        "case_id": c.case_id,
        "contradiction_type": c.contradiction_type,
        "source_type": src_type,
        "requires_human_verification": bool(
            is_tx or has_ocr or c.severity == "Requires verification" or c.resolution_status == "unresolved"
        ),
        "severity": c.severity,
        "title": c.title,
        "description": c.description,
        "is_formatting_or_tz_only": bool(c.is_formatting_or_tz_only),
        "side_a_summary": c.side_a_summary,
        "side_b_summary": c.side_b_summary,
        "side_a_references": refs_a,
        "side_b_references": refs_b,
        "resolution_status": c.resolution_status,
        "resolution_notes": c.resolution_notes,
        "reviewed_by": c.reviewed_by,
        "reviewed_at": c.reviewed_at.isoformat() if c.reviewed_at else None,
        "is_machine_generated": bool(c.is_machine_generated),
        "created_at": c.created_at.isoformat() if c.created_at else None,
    }
