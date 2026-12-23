"""Timeline Intelligence Layer for CASEWEAVE v2 (Phase 5E Workstream 2).

Pure, deterministic, explainable enrichment over InvestigationEvent records without
mutating raw evidence, altering stored DB rows, fabricating timestamps/timezones, or
conflating uncertainty / filesystem metadata with confirmed incident contradictions.
"""

from __future__ import annotations

import json
import re
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any

from ..models import ContradictionRecord, Entity, EvidenceFile, InvestigationEvent, InvestigatorReview
from .timestamp_normalizer import normalize_timestamp


CERTAINTY_VALUES = (
    "exact_known_tz",
    "exact_unknown_tz",
    "date_only",
    "approximate_or_inferred",
    "conflicting",
    "missing",
)

STRONG_CORR_ENTITY_TYPES = {"phone", "vehicle_reg", "device_id", "email", "ip", "account_id"}
ALL_CORR_ENTITY_TYPES = STRONG_CORR_ENTITY_TYPES | {"person"}
TRANSCRIPT_TYPES = {"audio_transcript_segment", "video_audio_transcript_segment"}
MEDIA_META_TYPES = {"image_capture", "video_recording", "audio_recording"}
SEG_RANGE_RE = re.compile(r"(\d+(?:\.\d+)?)s\s*-\s*(\d+(?:\.\d+)?)s")
FRAME_OFFSET_RE = re.compile(r"@(\d+(?:\.\d+)?)s\b")
OFFSET_ORIG_RE = re.compile(r"\([+-]?\d+(?:\.\d+)?s offset\)")


def _norm_desc(text: str | None) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9\s]", " ", (text or "").lower())).strip()


def _parse_utc_aware(ev: InvestigationEvent) -> datetime | None:
    if ev.is_missing_timestamp or ev.timezone_info == "UNKNOWN" or ev.timestamp_precision == "day":
        return None
    raw = ev.timestamp_normalized
    if not raw:
        return None
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except Exception:
        return None
    if dt.tzinfo is None:
        return None
    return dt.astimezone(timezone.utc)


def _parse_naive_wall(ev: InvestigationEvent) -> datetime | None:
    if ev.is_missing_timestamp or not ev.timestamp_normalized:
        return None
    try:
        return datetime.fromisoformat(ev.timestamp_normalized[:19])
    except Exception:
        return None


def _parse_window_bound(raw: str | None) -> tuple[datetime | None, bool]:
    """Return (datetime, is_tz_aware) for optional timeline window query parameter."""
    if not raw or not raw.strip():
        return None, False
    norm = normalize_timestamp(raw.strip())
    if norm.is_missing or not norm.normalized_iso:
        return None, False
    try:
        dt = datetime.fromisoformat(norm.normalized_iso.replace("Z", "+00:00"))
        if dt.tzinfo is not None:
            return dt.astimezone(timezone.utc), True
        return dt, False
    except Exception:
        return None, False


def classify_timestamp_source(ev: InvestigationEvent) -> dict[str, Any]:
    """Classify where an event timestamp came from; never assume file metadata = incident time."""
    et = (ev.event_type or "").lower()
    if et in TRANSCRIPT_TYPES:
        provenance = "machine_transcript"
    elif et == "video_frame_ocr":
        provenance = "ocr_derived"
    elif et == "lnk_metadata":
        provenance = "filesystem_metadata"
    elif et == "document_metadata" or et in MEDIA_META_TYPES:
        provenance = "file_metadata"
    else:
        provenance = "direct_record"

    if ev.is_missing_timestamp:
        return {
            "timestamp_source": "missing",
            "provenance": provenance,
            "is_filesystem_or_file_metadata": et in {"lnk_metadata", "document_metadata"} or et in MEDIA_META_TYPES,
            "represents_verified_incident_time": False,
            "timestamp_source_note": "No valid timestamp recorded in source evidence.",
        }
    if et == "lnk_metadata":
        return {
            "timestamp_source": "filesystem_shortcut_metadata",
            "provenance": provenance,
            "is_filesystem_or_file_metadata": True,
            "represents_verified_incident_time": False,
            "timestamp_source_note": "Windows shortcut (MS-SHLLINK) target file MAC timestamp; reflects file metadata, not necessarily when an incident occurred.",
        }
    if et == "document_metadata":
        return {
            "timestamp_source": "document_file_metadata",
            "provenance": provenance,
            "is_filesystem_or_file_metadata": True,
            "represents_verified_incident_time": False,
            "timestamp_source_note": "Embedded document creation/metadata timestamp; reflects file creation, not necessarily incident occurrence.",
        }
    if et in MEDIA_META_TYPES:
        return {
            "timestamp_source": "media_embedded_metadata",
            "provenance": provenance,
            "is_filesystem_or_file_metadata": True,
            "represents_verified_incident_time": False,
            "timestamp_source_note": "Embedded camera/container/tag metadata timestamp; device clock and timezone may be unverified.",
        }
    if et in TRANSCRIPT_TYPES:
        return {
            "timestamp_source": "transcript_segment_offset",
            "provenance": provenance,
            "is_filesystem_or_file_metadata": False,
            "represents_verified_incident_time": False,
            "timestamp_source_note": "Derived from machine-generated transcript segment offset relative to container/tag timestamp; requires human verification.",
        }
    if et == "video_frame_ocr":
        return {
            "timestamp_source": "media_frame_offset",
            "provenance": provenance,
            "is_filesystem_or_file_metadata": False,
            "represents_verified_incident_time": False,
            "timestamp_source_note": "Derived from sampled video frame offset relative to container metadata timestamp; verify video clock.",
        }
    return {
        "timestamp_source": "record_content",
        "provenance": provenance,
        "is_filesystem_or_file_metadata": False,
        "represents_verified_incident_time": ev.timezone_info != "UNKNOWN" and ev.timestamp_precision != "day",
        "timestamp_source_note": "Timestamp extracted directly from structured record or message content.",
    }


def compute_utc_iso(ev: InvestigationEvent) -> str | None:
    """Return normalized UTC ISO-8601 string ONLY when timezone is known and time-of-day exists."""
    dt = _parse_utc_aware(ev)
    return dt.strftime("%Y-%m-%dT%H:%M:%S+00:00") if dt is not None else None


def classify_timestamp_certainty(
    ev: InvestigationEvent,
    warnings: list[str],
    *,
    is_conflicting: bool = False,
) -> str:
    """Map an event deterministically onto the 6 required certainty classes."""
    joined_w = " ".join(warnings).lower()
    if is_conflicting:
        return "conflicting"
    if ev.is_missing_timestamp:
        if "approximate" in joined_w or "approx" in joined_w:
            return "approximate_or_inferred"
        return "missing"
    if (
        "approximate" in joined_w
        or "year inferred" in joined_w
        or "relative media offset" in joined_w
        or bool(OFFSET_ORIG_RE.search(ev.timestamp_original or ""))
    ):
        return "approximate_or_inferred"
    if ev.timestamp_precision == "day":
        return "date_only"
    if ev.timezone_info == "UNKNOWN":
        return "exact_unknown_tz"
    return "exact_known_tz"


def build_timeline_intelligence(
    events: list[InvestigationEvent],
    ev_files: dict[str, EvidenceFile],
    ent_map: dict[str, Entity],
    contradictions: list[ContradictionRecord],
    reviews: list[InvestigatorReview],
    *,
    window_start: str | None = None,
    window_end: str | None = None,
) -> dict[str, Any]:
    """Enrich timeline events and compute duplicate groups, correlations, conflicts & uncertainties."""
    win_start_dt, win_start_aware = _parse_window_bound(window_start)
    win_end_dt, win_end_aware = _parse_window_bound(window_end)

    # Index latest investigator review per timeline_event
    rev_by_evt: dict[str, list[InvestigatorReview]] = defaultdict(list)
    for r in sorted(reviews, key=lambda x: x.created_at or datetime.min.replace(tzinfo=timezone.utc)):
        if r.target_type == "timeline_event":
            rev_by_evt[r.target_id].append(r)

    # Separate genuine conflicts from timezone/formatting uncertainty
    event_conflict_ids: dict[str, list[str]] = defaultdict(list)
    timeline_conflicts: list[dict[str, Any]] = []
    tz_fmt_differences: list[dict[str, Any]] = []
    ev_ids_set = {e.event_id for e in events}

    for c in contradictions:
        try:
            refs_a = json.loads(c.side_a_references_json or "[]")
            refs_b = json.loads(c.side_b_references_json or "[]")
        except Exception:
            refs_a, refs_b = [], []
        linked_ev_ids = sorted(
            {
                str(r.get("event_id"))
                for r in refs_a + refs_b
                if isinstance(r, dict) and r.get("event_id") in ev_ids_set
            }
        )
        summary_entry = {
            "contradiction_id": c.contradiction_id,
            "contradiction_type": c.contradiction_type,
            "severity": c.severity,
            "title": c.title,
            "description": c.description,
            "event_ids": linked_ev_ids,
            "side_a_summary": c.side_a_summary,
            "side_b_summary": c.side_b_summary,
            "resolution_status": c.resolution_status,
            "requires_human_verification": c.resolution_status == "unresolved",
        }
        if c.is_formatting_or_tz_only or c.contradiction_type == "timezone_or_formatting_difference":
            tz_fmt_differences.append(summary_entry)
        elif c.contradiction_type in {"timestamp_conflict", "statement_vs_event", "transcript_statement_conflict"}:
            timeline_conflicts.append(summary_entry)
            for eid in linked_ev_ids:
                if c.contradiction_id not in event_conflict_ids[eid]:
                    event_conflict_ids[eid].append(c.contradiction_id)

    # Structural impossible sequence checks (e.g., inverted segment range or offset > media duration)
    impossible_sequences: list[dict[str, Any]] = []
    ev_meta_cache: dict[str, dict[str, Any]] = {}
    for eid, ef in ev_files.items():
        try:
            ev_meta_cache[eid] = json.loads(ef.metadata_json or "{}")
        except Exception:
            ev_meta_cache[eid] = {}

    for ev in events:
        m_rng = SEG_RANGE_RE.search(ev.source_location or "")
        dur = ev_meta_cache.get(ev.source_evidence_id, {}).get("duration_seconds")
        if m_rng:
            s_start, s_end = float(m_rng.group(1)), float(m_rng.group(2))
            if s_end < s_start:
                cid_tag = f"SEQ-INV-{ev.event_id}"
                impossible_sequences.append({
                    "issue_id": cid_tag,
                    "type": "inverted_media_segment",
                    "event_ids": [ev.event_id],
                    "evidence_id": ev.source_evidence_id,
                    "description": f"Transcript segment end ({s_end:.2f}s) precedes start ({s_start:.2f}s) in {ev.source_location}.",
                })
                event_conflict_ids[ev.event_id].append(cid_tag)
            elif isinstance(dur, (int, float)) and dur > 0 and s_end > float(dur) + 0.5:
                cid_tag = f"SEQ-OOB-{ev.event_id}"
                impossible_sequences.append({
                    "issue_id": cid_tag,
                    "type": "segment_exceeds_media_duration",
                    "event_ids": [ev.event_id],
                    "evidence_id": ev.source_evidence_id,
                    "description": f"Transcript segment ends at {s_end:.2f}s, exceeding recorded media duration ({float(dur):.2f}s).",
                })
                event_conflict_ids[ev.event_id].append(cid_tag)
        elif ev.event_type == "video_frame_ocr":
            m_off = FRAME_OFFSET_RE.search(ev.source_location or "")
            if m_off and isinstance(dur, (int, float)) and dur > 0 and float(m_off.group(1)) > float(dur) + 0.5:
                cid_tag = f"SEQ-FOOB-{ev.event_id}"
                impossible_sequences.append({
                    "issue_id": cid_tag,
                    "type": "frame_offset_exceeds_duration",
                    "event_ids": [ev.event_id],
                    "evidence_id": ev.source_evidence_id,
                    "description": f"Sampled frame offset {m_off.group(1)}s exceeds recorded video duration ({float(dur):.2f}s).",
                })
                event_conflict_ids[ev.event_id].append(cid_tag)

    # Duplicate event detection (never deletes or merges events)
    dup_buckets: dict[tuple[str, str, str], list[InvestigationEvent]] = defaultdict(list)
    for ev in events:
        ts_key = ev.timestamp_normalized or (ev.timestamp_original or "").strip()
        ndesc = _norm_desc(ev.description)[:160]
        if not ts_key and len(ndesc) < 16:
            continue
        dup_buckets[(ev.event_type, ts_key, ndesc)].append(ev)

    duplicate_groups: list[dict[str, Any]] = []
    dup_meta_by_evt: dict[str, tuple[str, str | None]] = {}
    grp_idx = 0
    for (etype, ts_key, _ndesc), grp in dup_buckets.items():
        if len(grp) < 2:
            continue
        grp_idx += 1
        gid = f"DUP-EVT-{grp_idx:03d}"
        ordered_grp = sorted(grp, key=lambda x: x.event_id)
        primary_id = ordered_grp[0].event_id
        for idx_g, member in enumerate(ordered_grp):
            dup_meta_by_evt[member.event_id] = (gid, None if idx_g == 0 else primary_id)
        duplicate_groups.append({
            "duplicate_group_id": gid,
            "event_type": etype,
            "timestamp_key": ts_key or None,
            "event_ids": [m.event_id for m in ordered_grp],
            "source_evidence_ids": sorted({m.source_evidence_id for m in ordered_grp}),
            "count": len(ordered_grp),
            "note": "Possible duplicate event across records/files; all original rows are preserved for investigator review.",
        })

    # Timezone ordering ambiguity: UNKNOWN tz vs known tz within global ±14h UTC offset envelope
    tz_ordering_ambiguities: list[dict[str, Any]] = []
    ordering_ambig_by_evt: dict[str, list[str]] = defaultdict(list)
    utc_cache = {ev.event_id: _parse_utc_aware(ev) for ev in events}
    wall_cache = {ev.event_id: _parse_naive_wall(ev) for ev in events}
    known_evts = [ev for ev in events if utc_cache[ev.event_id] is not None]
    unk_evts = [
        ev for ev in events
        if not ev.is_missing_timestamp
        and ev.timezone_info == "UNKNOWN"
        and ev.timestamp_precision != "day"
        and wall_cache[ev.event_id] is not None
    ]
    for uev in unk_evts:
        u_wall = wall_cache[uev.event_id]
        assert u_wall is not None
        for kev in known_evts:
            if uev.source_evidence_id == kev.source_evidence_id:
                continue
            k_utc = utc_cache[kev.event_id]
            assert k_utc is not None
            k_utc_naive = k_utc.replace(tzinfo=None)
            diff_hours = (u_wall - k_utc_naive).total_seconds() / 3600.0
            # Global real-world UTC offsets span -12h..+14h; if u_wall - k_utc is within [-12, +14],
            # some real timezone offset could place uev either before or after kev.
            if -12.0 <= diff_hours <= 14.0:
                note = (
                    f"{uev.event_id} ({uev.timestamp_original}, UNKNOWN TZ) falls within the global UTC offset envelope "
                    f"({diff_hours:+.1f}h naive delta) of {kev.event_id} ({kev.timestamp_original}, {kev.timezone_info}); "
                    "actual ordering could swap depending on device timezone."
                )
                if len(ordering_ambig_by_evt[uev.event_id]) < 3:
                    ordering_ambig_by_evt[uev.event_id].append(note)
                if len(ordering_ambig_by_evt[kev.event_id]) < 3:
                    ordering_ambig_by_evt[kev.event_id].append(note)
                if len(tz_ordering_ambiguities) < 50:
                    tz_ordering_ambiguities.append({
                        "unknown_tz_event_id": uev.event_id,
                        "unknown_tz_evidence_id": uev.source_evidence_id,
                        "unknown_tz_original": uev.timestamp_original,
                        "known_tz_event_id": kev.event_id,
                        "known_tz_evidence_id": kev.source_evidence_id,
                        "known_tz_original": kev.timestamp_original,
                        "known_tz_utc": k_utc.strftime("%Y-%m-%dT%H:%M:%S+00:00"),
                        "naive_minus_utc_hours": round(diff_hours, 2),
                        "classification": "uncertainty_not_contradiction",
                        "note": note,
                    })

    # Cross-evidence event correlation (shared normalized entity across distinct files; NEVER description-only!)
    ent_ids_by_evt = {
        ev.event_id: {
            eid for eid in json.loads(ev.entities_json or "[]")
            if eid in ent_map and ent_map[eid].entity_type in ALL_CORR_ENTITY_TYPES
        }
        for ev in events
    }
    evt_by_entity: dict[str, list[InvestigationEvent]] = defaultdict(list)
    for ev in events:
        for eid in ent_ids_by_evt[ev.event_id]:
            evt_by_entity[eid].append(ev)

    corr_seen: set[tuple[str, str]] = set()
    cross_correlations: list[dict[str, Any]] = []
    for eid in sorted(evt_by_entity.keys()):
        group = evt_by_entity[eid]
        if len(group) < 2:
            continue
        ent_obj = ent_map[eid]
        is_strong = ent_obj.entity_type in STRONG_CORR_ENTITY_TYPES
        # Bound quadratic scan on extremely common entities
        capped = group[:40]
        for i in range(len(capped)):
            ea = capped[i]
            for j in range(i + 1, len(capped)):
                eb = capped[j]
                if ea.source_evidence_id == eb.source_evidence_id:
                    continue
                pair = tuple(sorted((ea.event_id, eb.event_id)))
                if pair in corr_seen:
                    continue
                shared = sorted(ent_ids_by_evt[ea.event_id] & ent_ids_by_evt[eb.event_id])
                if not shared:
                    continue

                ua, ub = utc_cache[ea.event_id], utc_cache[eb.event_id]
                wa, wb = wall_cache[ea.event_id], wall_cache[eb.event_id]
                temp_rel: str | None = None
                delta_min: float | None = None
                if ua is not None and ub is not None:
                    delta_min = round(abs((ub - ua).total_seconds()) / 60.0, 2)
                    if delta_min <= 1.0:
                        temp_rel = "same_instant_known_tz"
                    elif delta_min <= 120.0:
                        temp_rel = "within_window_known_tz"
                elif ea.timestamp_precision == "day" or eb.timestamp_precision == "day":
                    if wa is not None and wb is not None and wa.date() == wb.date():
                        temp_rel = "same_date_time_unknown"
                elif not ea.is_missing_timestamp and not eb.is_missing_timestamp and wa is not None and wb is not None:
                    wd = round(abs((wb - wa).total_seconds()) / 60.0, 2)
                    if wd <= 120.0 or (ua is not None and -720.0 <= (wb - ua.replace(tzinfo=None)).total_seconds() / 60.0 <= 840.0) or (ub is not None and -720.0 <= (wa - ub.replace(tzinfo=None)).total_seconds() / 60.0 <= 840.0):
                        delta_min = wd
                        temp_rel = "uncertain_timezone_overlap"
                elif is_strong:
                    temp_rel = "missing_timestamp_unplaced"

                if temp_rel is None:
                    continue
                corr_seen.add(pair)
                src_a = classify_timestamp_source(ea)
                src_b = classify_timestamp_source(eb)
                shared_labels = [
                    {"entity_id": sid, "entity_type": ent_map[sid].entity_type, "normalized_value": ent_map[sid].normalized_value, "label": ent_map[sid].display_label}
                    for sid in shared[:5]
                ]
                lbl_txt = ", ".join(f"{s['entity_type']}:{s['label']}" for s in shared_labels[:3])
                reason = (
                    f"Distinct files ({ea.source_evidence_id} and {eb.source_evidence_id}) share normalized identifier(s) [{lbl_txt}] "
                    f"with temporal relationship '{temp_rel}'"
                    + (f" ({delta_min:.1f} min delta)." if delta_min is not None else ".")
                )
                cross_correlations.append({
                    "correlation_id": f"TCORR-{pair[0]}-{pair[1]}"[:64],
                    "event_a_id": ea.event_id,
                    "event_b_id": eb.event_id,
                    "evidence_a_id": ea.source_evidence_id,
                    "evidence_b_id": eb.source_evidence_id,
                    "shared_entities": shared_labels,
                    "temporal_relationship": temp_rel,
                    "time_delta_minutes": delta_min,
                    "original_timestamps_preserved": {
                        ea.event_id: ea.timestamp_original,
                        eb.event_id: eb.timestamp_original,
                    },
                    "normalized_utc_timestamps": {
                        ea.event_id: ua.strftime("%Y-%m-%dT%H:%M:%S+00:00") if ua else None,
                        eb.event_id: ub.strftime("%Y-%m-%dT%H:%M:%S+00:00") if ub else None,
                    },
                    "includes_metadata_timestamp": bool(src_a["is_filesystem_or_file_metadata"] or src_b["is_filesystem_or_file_metadata"]),
                    "merged": False,
                    "requires_human_verification": True,
                    "correlation_reason": reason,
                    "disclaimer": "Possible relationship only; events remain separate until verified by an investigator.",
                })
                if len(cross_correlations) >= 100:
                    break
            if len(cross_correlations) >= 100:
                break
        if len(cross_correlations) >= 100:
            break

    order_pri = {
        "same_instant_known_tz": 0,
        "within_window_known_tz": 1,
        "uncertain_timezone_overlap": 2,
        "same_date_time_unknown": 3,
        "missing_timestamp_unplaced": 4,
    }
    cross_correlations.sort(key=lambda c: (order_pri.get(c["temporal_relationship"], 9), c["time_delta_minutes"] if c["time_delta_minutes"] is not None else 99999.0, c["correlation_id"]))

    # Per-event enrichment, certainty summary & optional window evaluation
    certainty_counts = {k: 0 for k in CERTAINTY_VALUES}
    enrichments: dict[str, dict[str, Any]] = {}
    out_of_window: list[dict[str, Any]] = []
    window_unevaluatable: list[str] = []

    for ev in events:
        try:
            warns = json.loads(ev.warnings_json or "[]")
        except Exception:
            warns = []
        src_info = classify_timestamp_source(ev)
        cids = sorted(set(event_conflict_ids.get(ev.event_id, [])))
        is_conf = bool(cids)
        certainty = classify_timestamp_certainty(ev, warns, is_conflicting=is_conf)
        certainty_counts[certainty] += 1
        utc_iso = compute_utc_iso(ev)
        dup_info = dup_meta_by_evt.get(ev.event_id)
        ambig_notes = ordering_ambig_by_evt.get(ev.event_id, [])
        ordering_ambig = bool(ambig_notes)

        uncert_reasons: list[str] = []
        if ev.is_missing_timestamp:
            uncert_reasons.append("missing_timestamp")
        if ev.timezone_info == "UNKNOWN" and not ev.is_missing_timestamp:
            uncert_reasons.append("unknown_timezone")
        if ev.timestamp_precision == "day":
            uncert_reasons.append("date_only_no_time")
        if certainty == "approximate_or_inferred":
            uncert_reasons.append("approximate_or_inferred_timestamp")
        if ordering_ambig:
            uncert_reasons.append("timezone_ordering_ambiguity")
        if src_info["is_filesystem_or_file_metadata"]:
            uncert_reasons.append("file_or_filesystem_metadata_timestamp")
        if warns:
            uncert_reasons.append("extraction_warning")

        revs = rev_by_evt.get(ev.event_id, [])
        latest_rev = revs[-1] if revs else None
        ver_status = latest_rev.new_status if (latest_rev and latest_rev.new_status) else "unverified"

        outside_win: bool | None = None
        if win_start_dt is not None or win_end_dt is not None:
            ev_utc = utc_cache[ev.event_id]
            ev_wall = wall_cache[ev.event_id]
            if ev.is_missing_timestamp or ev.timestamp_precision == "day":
                outside_win = None
                window_unevaluatable.append(ev.event_id)
            elif ev_utc is not None and (win_start_aware or win_start_dt is None) and (win_end_aware or win_end_dt is None):
                outside_win = bool(
                    (win_start_dt is not None and ev_utc < win_start_dt)
                    or (win_end_dt is not None and ev_utc > win_end_dt)
                )
            elif ev_wall is not None and not win_start_aware and not win_end_aware:
                outside_win = bool(
                    (win_start_dt is not None and ev_wall < win_start_dt)
                    or (win_end_dt is not None and ev_wall > win_end_dt)
                )
            else:
                outside_win = None
                window_unevaluatable.append(ev.event_id)
            if outside_win is True:
                out_of_window.append({
                    "event_id": ev.event_id,
                    "source_evidence_id": ev.source_evidence_id,
                    "timestamp_original": ev.timestamp_original,
                    "timestamp_utc": utc_iso,
                    "timezone_info": ev.timezone_info,
                    "window_start": window_start,
                    "window_end": window_end,
                })

        sf = ev_files.get(ev.source_evidence_id)
        enrichments[ev.event_id] = {
            "source_file": sf.original_filename if sf else ev.source_evidence_id,
            "timestamp_utc": utc_iso,
            "utc_offset": ev.timezone_info,
            "timestamp_certainty": certainty,
            "timestamp_source": src_info["timestamp_source"],
            "provenance": src_info["provenance"],
            "is_filesystem_or_file_metadata": src_info["is_filesystem_or_file_metadata"],
            "represents_verified_incident_time": src_info["represents_verified_incident_time"],
            "timestamp_source_note": src_info["timestamp_source_note"],
            "supporting_excerpt": (ev.description or "")[:280],
            "verification_status": ver_status,
            "reviewed_by": latest_rev.reviewer if latest_rev else None,
            "reviewed_at": latest_rev.created_at.isoformat() if (latest_rev and latest_rev.created_at) else None,
            "verification_notes": latest_rev.notes if latest_rev else "",
            "verification_history_count": len(revs),
            "is_conflicting": is_conf,
            "conflict_ids": cids,
            "ordering_ambiguous": ordering_ambig,
            "ordering_uncertainty_note": ambig_notes[0] if ambig_notes else None,
            "is_duplicate_event": dup_info is not None,
            "duplicate_group_id": dup_info[0] if dup_info else None,
            "duplicate_of_event_id": dup_info[1] if dup_info else None,
            "uncertainty_reasons": uncert_reasons,
            "outside_reported_window": outside_win,
        }

    return {
        "enrichments": enrichments,
        "certainty_counts": certainty_counts,
        "duplicate_groups": duplicate_groups,
        "cross_evidence_correlations": cross_correlations,
        "timeline_conflicts": timeline_conflicts + impossible_sequences,
        "timeline_uncertainties": {
            "timezone_ordering_ambiguities": tz_ordering_ambiguities,
            "timezone_or_formatting_differences": tz_fmt_differences,
            "missing_timestamps_count": certainty_counts["missing"],
            "date_only_count": certainty_counts["date_only"],
            "approximate_count": certainty_counts["approximate_or_inferred"],
            "metadata_only_count": sum(1 for v in enrichments.values() if v["is_filesystem_or_file_metadata"]),
            "window_unevaluatable_event_ids": window_unevaluatable,
            "note": "Uncertainty, timezone ambiguity, and metadata-only timestamps are NOT automatically classified as contradictions.",
        },
        "out_of_window_events": out_of_window,
    }
