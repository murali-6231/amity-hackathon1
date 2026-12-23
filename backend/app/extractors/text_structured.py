"""Upgraded text, messaging, log, JSON/Telegram/Takeout, XML/SMS, CSV/TSV, HTML, YAML, VCF, and ICS extractors."""

from __future__ import annotations

import csv
import io
import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

import yaml
from bs4 import BeautifulSoup
from charset_normalizer import from_bytes

from ..config import RuntimeSettings
from ..core.file_identifier import FileIdentificationResult
from ..intelligence.entity_extractor import ExtractedEntityRef, extract_entities_from_text
from ..intelligence.timestamp_normalizer import normalize_timestamp
from .base import BaseExtractor, DirectLinkRecord, ExtractedEventRecord, ExtractionResult


WHATSAPP_PATTERNS = [
    re.compile(r"^\[(?P<ts>[^\]]+)\]\s+(?P<sender>[^:]{1,80}):\s*(?P<body>.*)$"),
    re.compile(
        r"^(?P<ts>\d{1,2}/\d{1,2}/\d{2,4},?\s+\d{1,2}:\d{2}(?::\d{2})?(?:\s*[apAP][mM])?)\s+-\s+(?P<sender>[^:]{1,80}):\s*(?P<body>.*)$"
    ),
    re.compile(
        r"^(?P<ts>\d{1,2}/\d{1,2}/\d{2,4},?\s+\d{1,2}:\d{2}(?::\d{2})?(?:\s*[apAP][mM])?)\s+-\s+(?P<body>.+)$"
    ),
]

LOG_TS_RE = re.compile(
    r"^(?P<ts>(?:\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?)|(?:[A-Z][a-z]{2}\s+\d{1,2}\s+\d{2}:\d{2}:\d{2}))[\s\]|: -]*(?P<body>.*)$"
)
APACHE_LOG_RE = re.compile(
    r'^(?P<ip>\d{1,3}(?:\.\d{1,3}){3})\s+\S+\s+(?P<user>\S+)\s+\[(?P<ts>[^\]]+)\]\s+"(?P<req>[^"]*)"\s+(?P<status>\d{3})'
)
SSH_AUTH_RE = re.compile(
    r"(?P<action>Accepted|Failed)\s+(?:password|publickey)\s+for\s+(?:invalid user\s+)?(?P<user>[A-Za-z0-9._-]+)\s+from\s+(?P<ip>\d{1,3}(?:\.\d{1,3}){3})"
)

TEXT_READ_LIMIT_BYTES = 16 * 1024 * 1024

try:
    csv.field_size_limit(2 * 1024 * 1024)
except Exception:
    pass


def read_text_safely(path: Path, max_bytes: int = TEXT_READ_LIMIT_BYTES) -> tuple[str, str, list[str]]:
    warnings: list[str] = []
    size = path.stat().st_size
    with path.open("rb") as handle:
        raw = handle.read(max_bytes)
    if size > max_bytes:
        warnings.append(f"Preview capped at first {max_bytes // (1024 * 1024)} MB of {size:,} bytes.")
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16", errors="replace"), "utf-16", warnings
    best = from_bytes(raw).best()
    if best is not None:
        return str(best), best.encoding, warnings
    return raw.decode("utf-8", errors="replace"), "utf-8-replace", warnings


def _make_event(
    raw_ts: str | int | float | None,
    *,
    event_type: str,
    description: str,
    source_location: str,
    extraction_method: str,
    structured_hints: dict[str, str] | None = None,
    location: str | None = None,
    latitude: float | None = None,
    longitude: float | None = None,
    confidence: float | None = 0.85,
    direct_links: list[DirectLinkRecord] | None = None,
    extra_warnings: list[str] | None = None,
    cocoa_hint: bool = False,
) -> ExtractedEventRecord:
    norm = normalize_timestamp(raw_ts, cocoa_hint=cocoa_hint)
    entities = extract_entities_from_text(description, structured_hints=structured_hints)
    warnings = list(norm.warnings)
    if extra_warnings:
        warnings.extend(extra_warnings)
    return ExtractedEventRecord(
        timestamp_original=norm.original,
        timestamp_normalized=norm.normalized_iso,
        timezone_info=norm.timezone_info,
        timestamp_precision=norm.precision,
        event_type=event_type,
        description=description,
        source_location=source_location,
        extraction_method=extraction_method,
        entities=entities,
        location=location,
        latitude=latitude,
        longitude=longitude,
        confidence=confidence,
        warnings=warnings,
        is_missing_timestamp=norm.is_missing,
        sort_key=norm.sort_key,
        direct_links=direct_links or [],
    )


def _merge_entities(events: list[ExtractedEventRecord], extra_text: str) -> list[ExtractedEntityRef]:
    pool: dict[tuple[str, str], ExtractedEntityRef] = {}
    for ev in events:
        for ent in ev.entities:
            pool.setdefault((ent.entity_type, ent.normalized_value), ent)
    for ent in extract_entities_from_text(extra_text):
        pool.setdefault((ent.entity_type, ent.normalized_value), ent)
    return list(pool.values())


class TextStructuredExtractor(BaseExtractor):
    name = "TextStructuredExtractor"
    supported_formats = {"txt", "markdown", "log", "csv", "tsv", "json", "xml", "html", "yaml", "vcf", "ics"}

    def extract(
        self,
        working_path: Path,
        ident: FileIdentificationResult,
        settings: RuntimeSettings,
    ) -> ExtractionResult:
        fmt = ident.detected_format
        text, encoding, warnings = read_text_safely(working_path)
        if not text.strip():
            return ExtractionResult(
                file_identification=ident,
                status="Partially analysed",
                extraction_method="text_reader",
                extracted_text="",
                warnings=["File contains only whitespace; no events or entities could be extracted."],
                metadata={"encoding": encoding, "line_count": 0},
                confidence=0.5,
                summary="Whitespace-only text file.",
                plain_summary="Text file appears blank (whitespace only).",
            )

        if fmt in {"csv", "tsv"}:
            return self._extract_tabular(text, encoding, ident, warnings)
        if fmt == "json":
            return self._extract_json(text, encoding, ident, warnings)
        if fmt == "xml":
            return self._extract_xml(text, encoding, ident, warnings)
        if fmt == "html":
            return self._extract_html(text, encoding, ident, warnings)
        if fmt == "yaml":
            return self._extract_yaml(text, encoding, ident, warnings)
        if fmt == "vcf":
            return self._extract_vcf(text, encoding, ident, warnings)
        if fmt == "ics":
            return self._extract_ics(text, encoding, ident, warnings)
        return self._extract_plain_or_chat(text, encoding, ident, warnings)

    def _extract_plain_or_chat(
        self,
        text: str,
        encoding: str,
        ident: FileIdentificationResult,
        warnings: list[str],
    ) -> ExtractionResult:
        lines = text.splitlines()
        events: list[ExtractedEventRecord] = []
        whatsapp_hits = 0
        omitted_media_count = 0

        max_events = 2500
        for idx, line in enumerate(lines, start=1):
            if len(events) >= max_events:
                warnings.append(f"Line-level event extraction capped at {max_events} events of {len(lines)} lines for responsiveness.")
                break
            stripped = line.strip()
            if not stripped:
                continue

            matched_wa = False
            for pat in WHATSAPP_PATTERNS:
                m = pat.match(stripped)
                if m:
                    matched_wa = True
                    whatsapp_hits += 1
                    gd = m.groupdict()
                    sender = gd.get("sender", "").strip()
                    body = gd.get("body", "").strip()
                    extra_w = []
                    if "<media omitted>" in body.lower() or "image omitted" in body.lower():
                        omitted_media_count += 1
                        extra_w.append("Referenced media attachment was omitted from chat text export.")
                    hints = {"sender": sender} if sender else {}
                    ev = _make_event(
                        gd.get("ts"),
                        event_type="chat_message" if sender else "chat_notice",
                        description=f"{sender}: {body}" if sender else body,
                        source_location=f"line {idx}",
                        extraction_method="whatsapp_chat_parser",
                        structured_hints=hints,
                        confidence=0.92,
                        extra_warnings=extra_w,
                    )
                    if sender:
                        for ent in ev.entities:
                            if ent.entity_type in {"phone", "location", "vehicle_reg", "device_id", "url"}:
                                ev.direct_links.append(
                                    DirectLinkRecord("person", sender, "REFERENCED_IN_MESSAGE", ent.entity_type, ent.display_label, f"Line {idx}")
                                )
                    events.append(ev)
                    break
            if matched_wa:
                continue

            m_apache = APACHE_LOG_RE.match(stripped)
            if m_apache:
                gd = m_apache.groupdict()
                links = []
                if gd["user"] != "-":
                    links.append(DirectLinkRecord("account_id", gd["user"], "ACCESSED_FROM", "ip", gd["ip"], f"HTTP {gd['status']} line {idx}"))
                events.append(
                    _make_event(
                        gd["ts"],
                        event_type="web_access_log",
                        description=f"HTTP {gd['status']} from {gd['ip']}: {gd['req']}",
                        source_location=f"line {idx}",
                        extraction_method="apache_access_log_parser",
                        structured_hints={"ip": gd["ip"], "account_id": gd["user"] if gd["user"] != "-" else ""},
                        confidence=0.9,
                        direct_links=links,
                    )
                )
                continue

            m_log = LOG_TS_RE.match(stripped)
            if m_log:
                body = m_log.group("body").strip()
                ssh_m = SSH_AUTH_RE.search(body)
                links = []
                hints: dict[str, str] = {}
                if ssh_m:
                    u, ip_s, act = ssh_m.group("user"), ssh_m.group("ip"), ssh_m.group("action").upper()
                    hints = {"account_id": u, "ip": ip_s}
                    links.append(DirectLinkRecord("account_id", u, f"SSH_{act}_FROM", "ip", ip_s, f"Auth log line {idx}"))
                events.append(
                    _make_event(
                        m_log.group("ts"),
                        event_type="auth_log_entry" if ssh_m else ("log_entry" if ident.detected_format == "log" else "timestamped_record"),
                        description=body or stripped,
                        source_location=f"line {idx}",
                        extraction_method="linux_auth_log_parser" if ssh_m else "timestamp_line_parser",
                        structured_hints=hints or None,
                        confidence=0.88 if ssh_m else 0.84,
                        direct_links=links,
                    )
                )
            elif re.search(r"\b(missing|unknown\s+time|no\s+timestamp|unverified|note)\b", stripped, re.I) and len(stripped) > 12:
                events.append(
                    _make_event(
                        None,
                        event_type="unattributed_record",
                        description=stripped,
                        source_location=f"line {idx}",
                        extraction_method="text_record_parser",
                        confidence=0.6,
                        extra_warnings=["Line lacks an explicit timestamp."],
                    )
                )

        if omitted_media_count:
            warnings.append(f"{omitted_media_count} chat message(s) mention '<Media omitted>' (attachments were not included in the chat export).")

        if not events:
            entities = extract_entities_from_text(text)
            events.append(
                _make_event(
                    None,
                    event_type="document_text",
                    description=text[:400].strip(),
                    source_location="lines 1-end",
                    extraction_method="plain_text_parser",
                    confidence=0.72,
                    extra_warnings=["No line-level timestamps were detected in this text file."],
                )
            )
        else:
            entities = _merge_entities(events, text)

        mode = "whatsapp_chat_parser" if whatsapp_hits >= 1 else f"{ident.detected_format}_text_parser"
        plain = (
            f"WhatsApp/chat export: read {whatsapp_hits} message(s) and {len(entities)} people/identifiers."
            if whatsapp_hits >= 1
            else f"Text document: read {len(lines)} lines, {len(events)} events, and {len(entities)} identifiers."
        )
        return ExtractionResult(
            file_identification=ident,
            status="Successfully analysed",
            extraction_method=mode,
            extracted_text=text[:120_000],
            events=events,
            entities=entities,
            metadata={"encoding": encoding, "line_count": len(lines), "whatsapp_messages": whatsapp_hits},
            warnings=warnings,
            confidence=0.9 if whatsapp_hits else 0.78,
            summary=f"Extracted {len(events)} records and {len(entities)} entities across {len(lines)} lines.",
            plain_summary=plain,
        )

    def _extract_tabular(self, text: str, encoding: str, ident: FileIdentificationResult, warnings: list[str]) -> ExtractionResult:
        delimiter = "\t" if ident.detected_format == "tsv" else ","
        if delimiter == "," and ";" in text.splitlines()[0] and "," not in text.splitlines()[0]:
            delimiter = ";"

        rows: list[list[str]] = []
        malformed_rows = 0
        try:
            reader = csv.reader(io.StringIO(text), delimiter=delimiter)
            for r in reader:
                if any(cell.strip() for cell in r):
                    rows.append(r)
        except csv.Error as exc:
            entities = extract_entities_from_text(text)
            return ExtractionResult(
                file_identification=ident,
                status="Partially analysed",
                extraction_method="csv_parser_fallback",
                extracted_text=text[:50_000],
                entities=entities,
                warnings=warnings + [f"Spreadsheet CSV syntax error: {exc}"],
                errors=[f"Malformed CSV syntax: {exc}"],
                confidence=0.4,
                summary="Malformed CSV; recovered text identifiers only.",
                plain_summary=f"CSV format error encountered; salvaged {len(entities)} identifiers via plain text scan.",
            )

        if len(rows) < 2:
            entities = extract_entities_from_text(text)
            return ExtractionResult(
                file_identification=ident,
                status="Partially analysed",
                extraction_method="csv_parser",
                extracted_text=text[:50_000],
                entities=entities,
                warnings=warnings + ["Tabular file contains fewer than 2 non-empty rows."],
                metadata={"encoding": encoding, "row_count": len(rows)},
                confidence=0.55,
                summary=f"Parsed {len(rows)} row(s); insufficient structured data.",
                plain_summary="Spreadsheet header only or single row; minimal data found.",
            )

        headers = [h.strip() for h in rows[0]]
        lower_headers = [h.lower() for h in headers]

        def find_col(*keywords: str) -> int | None:
            for i, h in enumerate(lower_headers):
                if any(k in h for k in keywords):
                    return i
            return None

        ts_col = find_col("timestamp", "datetime", "date_time", "time", "date", "created", "visited")
        lat_col = find_col("latitude", "lat")
        lon_col = find_col("longitude", "lon", "lng")
        loc_col = find_col("location", "tower", "cell", "address", "place", "site", "city")
        caller_col = find_col("caller", "from", "sender", "source", "origin", "a_party")
        callee_col = find_col("callee", "to", "receiver", "recipient", "target", "dest", "b_party")
        device_col = find_col("imei", "device", "mac", "serial", "handset")
        plate_col = find_col("plate", "vehicle", "reg")
        desc_col = find_col("description", "message", "notes", "summary", "event", "activity", "call_type", "type")

        is_cdr = any("cdr" in h or "caller" in h or "callee" in h or "tower" in h or "imei" in h for h in lower_headers)
        is_gps = lat_col is not None and lon_col is not None

        events: list[ExtractedEventRecord] = []
        max_rows = 3000
        for row_idx, row in enumerate(rows[1 : max_rows + 1], start=2):
            if len(row) != len(headers):
                malformed_rows += 1
            padded = row + [""] * max(0, len(headers) - len(row))
            record = {headers[i]: padded[i].strip() for i in range(len(headers)) if headers[i]}

            raw_ts = padded[ts_col].strip() if ts_col is not None and ts_col < len(padded) else None
            loc_val = padded[loc_col].strip() if loc_col is not None and loc_col < len(padded) else None
            lat_val = None
            lon_val = None
            if is_gps:
                try:
                    lat_s = padded[lat_col].strip()  # type: ignore[index]
                    lon_s = padded[lon_col].strip()  # type: ignore[index]
                    if lat_s and lon_s:
                        lat_val, lon_val = float(lat_s), float(lon_s)
                        if not loc_val:
                            loc_val = f"{lat_val:.5f}, {lon_val:.5f}"
                except ValueError:
                    malformed_rows += 1

            parts = [f"{k}={v}" for k, v in record.items() if v]
            desc = padded[desc_col].strip() if desc_col is not None and padded[desc_col].strip() else "; ".join(parts[:6])
            if is_cdr:
                c_from = padded[caller_col].strip() if caller_col is not None else ""
                c_to = padded[callee_col].strip() if callee_col is not None else ""
                if c_from or c_to:
                    desc = f"Call Record {c_from or '?'} -> {c_to or '?'} ({desc})"
                ev_type = "call_record"
            elif is_gps:
                ev_type = "gps_location"
                if loc_val and loc_val not in desc:
                    desc = f"GPS point at {loc_val} ({desc})"
            else:
                ev_type = "tabular_record"

            links: list[DirectLinkRecord] = []
            if caller_col is not None and callee_col is not None:
                cf, ct = padded[caller_col].strip(), padded[callee_col].strip()
                if cf and ct:
                    links.append(
                        DirectLinkRecord(
                            "phone" if re.search(r"\d{7,}", cf) else "person",
                            cf,
                            "COMMUNICATED_WITH" if is_cdr else "LINKED_TO",
                            "phone" if re.search(r"\d{7,}", ct) else "person",
                            ct,
                            f"Row {row_idx}",
                        )
                    )
            if caller_col is not None and device_col is not None and padded[caller_col].strip() and padded[device_col].strip():
                cf, dev = padded[caller_col].strip(), padded[device_col].strip()
                links.append(DirectLinkRecord("phone" if re.search(r"\d{7,}", cf) else "person", cf, "USED_DEVICE", "device_id", dev, f"Row {row_idx}"))
            if (caller_col is not None or device_col is not None) and loc_val:
                anchor = padded[caller_col].strip() if caller_col is not None and padded[caller_col].strip() else padded[device_col].strip()  # type: ignore[index]
                if anchor:
                    at = "phone" if caller_col is not None and padded[caller_col].strip() and re.search(r"\d{7,}", anchor) else ("device_id" if device_col is not None and anchor == padded[device_col].strip() else "person")
                    links.append(DirectLinkRecord(at, anchor, "LOCATED_AT", "location", loc_val, f"Row {row_idx}"))
            if plate_col is not None and loc_val and padded[plate_col].strip():
                links.append(DirectLinkRecord("vehicle_reg", padded[plate_col].strip(), "LOCATED_AT", "location", loc_val, f"Row {row_idx}"))

            row_warn = [f"Row {row_idx} column mismatch ({len(row)} vs {len(headers)} headers)."] if len(row) != len(headers) else []
            events.append(
                _make_event(
                    raw_ts,
                    event_type=ev_type,
                    description=desc,
                    source_location=f"row {row_idx}",
                    extraction_method=f"{ident.detected_format}_tabular_parser",
                    structured_hints=record,
                    location=loc_val or None,
                    latitude=lat_val,
                    longitude=lon_val,
                    confidence=0.92 if not row_warn else 0.72,
                    direct_links=links,
                    extra_warnings=row_warn,
                )
            )

        if malformed_rows:
            warnings.append(f"{malformed_rows} row(s) had missing or mismatched columns and were handled safely.")
        entities = _merge_entities(events, text[:50_000])
        schema_label = "Call Detail Records (CDR)" if is_cdr else ("GPS Location Log" if is_gps else "Spreadsheet Table")
        status = "Partially analysed" if malformed_rows > 0 else "Successfully analysed"
        return ExtractionResult(
            file_identification=ident,
            status=status,
            extraction_method=f"{ident.detected_format}_tabular_parser",
            extracted_text=text[:120_000],
            events=events,
            entities=entities,
            metadata={"encoding": encoding, "headers": headers, "row_count": len(rows) - 1, "malformed_rows": malformed_rows, "detected_schema": schema_label},
            warnings=warnings,
            confidence=0.82 if malformed_rows else 0.94,
            summary=f"Parsed {len(events)} rows ({schema_label}).",
            plain_summary=f"{schema_label}: extracted {len(events)} rows and {len(entities)} identifiers.",
        )

    def _extract_json(self, text: str, encoding: str, ident: FileIdentificationResult, warnings: list[str]) -> ExtractionResult:
        is_jsonl = False
        try:
            payload = json.loads(text)
        except json.JSONDecodeError as exc:
            # Attempt JSONL / NDJSON parsing before falling back
            parsed_lines: list[Any] = []
            lines_raw = [ln.strip() for ln in text.splitlines() if ln.strip()]
            truncated_jsonl_tail = False
            if len(lines_raw) >= 1 and all(ln.startswith(("{", "[")) for ln in lines_raw[:15]):
                for idx_ln, ln in enumerate(lines_raw[:2500]):
                    try:
                        parsed_lines.append(json.loads(ln))
                    except json.JSONDecodeError:
                        if idx_ln == len(lines_raw) - 1 and len(parsed_lines) >= 1:
                            truncated_jsonl_tail = True
                        else:
                            parsed_lines = []
                        break
            if parsed_lines and (len(parsed_lines) == min(len(lines_raw), 2500) or truncated_jsonl_tail):
                payload = parsed_lines
                is_jsonl = True
                if truncated_jsonl_tail:
                    warnings.append("Final JSONL line at preview boundary was truncated and skipped.")
            else:
                entities = extract_entities_from_text(text)
                return ExtractionResult(
                    file_identification=ident,
                    status="Partially analysed",
                    extraction_method="json_parser_fallback",
                    extracted_text=text[:50_000],
                    entities=entities,
                    warnings=warnings + [f"Invalid JSON syntax near line {exc.lineno}, column {exc.colno}: {exc.msg}"],
                    errors=[f"Malformed JSON at line {exc.lineno}: {exc.msg}"],
                    confidence=0.35,
                    summary=f"Malformed JSON at line {exc.lineno}; recovered {len(entities)} text entities.",
                    plain_summary=f"JSON file appears damaged near line {exc.lineno}; salvaged {len(entities)} identifiers from text.",
                )

        events: list[ExtractedEventRecord] = []

        def walk_records(node: Any, path_str: str) -> None:
            if len(events) >= 2000:
                return
            if isinstance(node, list):
                for idx, item in enumerate(node[:2000]):
                    walk_records(item, f"{path_str}[{idx}]")
            elif isinstance(node, dict):
                lower_map = {str(k).lower(): v for k, v in node.items()}
                # HAR HTTP archive entry
                if "starteddatetime" in lower_map and isinstance(lower_map.get("request"), dict):
                    req = lower_map["request"]
                    url_s = str(req.get("url") or "")
                    method_s = str(req.get("method") or "GET")
                    srv_ip = str(lower_map.get("serveripaddress") or "")
                    links = [DirectLinkRecord("ip", srv_ip, "SERVED_URL", "url", url_s, f"HAR {path_str}")] if srv_ip and url_s else []
                    events.append(
                        _make_event(
                            lower_map.get("starteddatetime"),
                            event_type="http_request",
                            description=f"HTTP {method_s} {url_s}" + (f" (Server IP: {srv_ip})" if srv_ip else ""),
                            source_location=f"har:{path_str}",
                            extraction_method="json_har_parser",
                            structured_hints={"ip": srv_ip} if srv_ip else None,
                            confidence=0.92,
                            direct_links=links,
                        )
                    )
                # Google Takeout location record (latitudeE7/longitudeE7)
                elif "latitudee7" in lower_map and "longitudee7" in lower_map:
                    try:
                        lat_f = float(lower_map["latitudee7"]) / 1e7
                        lon_f = float(lower_map["longitudee7"]) / 1e7
                        ts_val = lower_map.get("timestamp") or lower_map.get("timestampms")
                        events.append(
                            _make_event(
                                ts_val,
                                event_type="gps_location",
                                description=f"Takeout GPS record ({lat_f:.5f}, {lon_f:.5f})",
                                source_location=f"json:{path_str}",
                                extraction_method="json_takeout_gps_parser",
                                location=f"{lat_f:.5f}, {lon_f:.5f}",
                                latitude=lat_f,
                                longitude=lon_f,
                                confidence=0.92,
                            )
                        )
                    except Exception:
                        pass
                else:
                    ts_val = next((lower_map[k] for k in ("@timestamp", "timestamp", "eventtime", "utctime", "timecreated", "ts", "time", "date", "created_at", "datetime", "visit_time", "time_usec") if k in lower_map and not isinstance(lower_map[k], (dict, list))), None)
                    msg_val = lower_map.get("message") or lower_map.get("text") or lower_map.get("body") or lower_map.get("description") or lower_map.get("title") or lower_map.get("url") or lower_map.get("event") or (f"EventID {lower_map.get('eventid')} ({lower_map.get('channel') or 'log'})" if "eventid" in lower_map else None)
                    if isinstance(msg_val, list):
                        msg_val = "".join(item.get("text", "") if isinstance(item, dict) else str(item) for item in msg_val)
                    elif isinstance(msg_val, dict):
                        msg_val = None
                    if ts_val is not None or msg_val is not None:
                        hints = {str(k): str(v) for k, v in node.items() if not isinstance(v, (dict, list)) and v is not None}
                        loc = next((lower_map[k] for k in ("location", "place", "address", "tower", "city") if k in lower_map and isinstance(lower_map[k], str)), None)
                        lat, lon = lower_map.get("latitude") or lower_map.get("lat"), lower_map.get("longitude") or lower_map.get("lon") or lower_map.get("lng")
                        try:
                            lat_f = float(lat) if lat is not None else None
                            lon_f = float(lon) if lon is not None else None
                        except Exception:
                            lat_f, lon_f = None, None
                        desc = str(msg_val) if msg_val is not None else "; ".join(f"{k}={v}" for k, v in list(hints.items())[:5])
                        events.append(
                            _make_event(
                                ts_val,
                                event_type="json_record",
                                description=desc,
                                source_location=f"json:{path_str}",
                                extraction_method="jsonl_stream_parser" if is_jsonl else "json_tree_parser",
                                structured_hints=hints,
                                location=loc,
                                latitude=lat_f,
                                longitude=lon_f,
                                confidence=0.9,
                            )
                        )
                for k, v in node.items():
                    if isinstance(v, (dict, list)):
                        walk_records(v, f"{path_str}.{k}")

        walk_records(payload, "$")
        pretty = json.dumps(payload, indent=2, ensure_ascii=False)[:120_000]
        entities = _merge_entities(events, pretty)
        return ExtractionResult(
            file_identification=ident,
            status="Successfully analysed",
            extraction_method="jsonl_stream_parser" if is_jsonl else "json_tree_parser",
            extracted_text=pretty,
            events=events,
            entities=entities,
            metadata={"encoding": encoding, "root_type": "jsonl" if is_jsonl else type(payload).__name__},
            warnings=warnings,
            confidence=0.92,
            summary=f"Parsed {'JSONL' if is_jsonl else 'JSON'} structure with {len(events)} records and {len(entities)} entities.",
            plain_summary=f"Structured {'JSONL' if is_jsonl else 'JSON'} export: extracted {len(events)} timeline records and {len(entities)} identifiers.",
        )

    def _extract_xml(self, text: str, encoding: str, ident: FileIdentificationResult, warnings: list[str]) -> ExtractionResult:
        try:
            root = ET.fromstring(text)
        except ET.ParseError as exc:
            entities = extract_entities_from_text(text)
            return ExtractionResult(
                file_identification=ident,
                status="Partially analysed",
                extraction_method="xml_parser_fallback",
                extracted_text=text[:50_000],
                entities=entities,
                warnings=warnings + [f"XML parse error: {exc}"],
                errors=[f"Malformed XML: {exc}"],
                confidence=0.4,
                summary="Malformed XML; extracted text entities only.",
                plain_summary=f"Damaged XML file; salvaged {len(entities)} identifiers.",
            )

        events: list[ExtractedEventRecord] = []
        snippets: list[str] = []
        for idx, elem in enumerate(root.iter()):
            tag = elem.tag.split("}")[-1]
            elem_text = (elem.text or "").strip()
            if elem_text:
                snippets.append(f"{tag}: {elem_text}")
            if tag.lower() in {"trkpt", "placemark", "event", "message", "sms", "call", "record", "item"}:
                lat, lon = elem.attrib.get("lat"), elem.attrib.get("lon")
                ts = elem.attrib.get("date") or elem.attrib.get("timestamp")
                child_hints = {c.tag.split("}")[-1]: (c.text or "").strip() for c in elem if (c.text or "").strip()}
                attrib_hints = {k: str(v) for k, v in elem.attrib.items()}
                merged_hints = {**attrib_hints, **child_hints}
                if not ts:
                    ts = next((child_hints[k] for k in ("time", "timestamp", "date", "when", "pubDate") if k in child_hints), None)
                try:
                    lat_f = float(lat) if lat else None
                    lon_f = float(lon) if lon else None
                except ValueError:
                    lat_f, lon_f = None, None
                desc = merged_hints.get("body") or merged_hints.get("description") or merged_hints.get("name") or elem_text or tag
                if tag.lower() == "sms" and merged_hints.get("address"):
                    desc = f"SMS ({merged_hints['address']}): {desc}"
                events.append(
                    _make_event(
                        ts,
                        event_type="sms_record" if tag.lower() == "sms" else f"xml_{tag.lower()}",
                        description=desc,
                        source_location=f"xml:{tag}#{idx}",
                        extraction_method="xml_element_parser",
                        structured_hints=merged_hints,
                        location=f"{lat_f}, {lon_f}" if lat_f is not None and lon_f is not None else merged_hints.get("location"),
                        latitude=lat_f,
                        longitude=lon_f,
                        confidence=0.88,
                    )
                )

        joined = "\n".join(snippets)[:120_000]
        entities = _merge_entities(events, joined)
        return ExtractionResult(
            file_identification=ident,
            status="Successfully analysed",
            extraction_method="xml_element_parser",
            extracted_text=joined,
            events=events,
            entities=entities,
            metadata={"encoding": encoding, "root_tag": root.tag.split("}")[-1]},
            warnings=warnings,
            confidence=0.88,
            summary=f"Parsed XML root <{root.tag.split('}')[-1]}> with {len(events)} structured events.",
            plain_summary=f"XML/Export file: extracted {len(events)} records and {len(entities)} identifiers.",
        )

    def _extract_html(self, text: str, encoding: str, ident: FileIdentificationResult, warnings: list[str]) -> ExtractionResult:
        soup = BeautifulSoup(text, "html.parser")
        title = soup.title.string.strip() if soup.title and soup.title.string else ""
        links = [a.get("href", "").strip() for a in soup.find_all("a", href=True) if a.get("href")]
        visible = soup.get_text("\n", strip=True)
        combined = f"Title: {title}\n{visible}\nLinks:\n" + "\n".join(links[:200])
        entities = extract_entities_from_text(combined)
        events = [
            _make_event(
                None,
                event_type="html_document",
                description=f"Webpage '{title or 'Untitled'}' containing {len(links)} link(s)",
                source_location="html:body",
                extraction_method="html_bs4_parser",
                confidence=0.75,
                extra_warnings=["HTML document parsed; page timestamp unavailable unless embedded in text."],
            )
        ]
        return ExtractionResult(
            file_identification=ident,
            status="Successfully analysed",
            extraction_method="html_bs4_parser",
            extracted_text=combined[:120_000],
            events=events,
            entities=entities,
            metadata={"encoding": encoding, "title": title, "link_count": len(links)},
            warnings=warnings,
            confidence=0.82,
            summary=f"Extracted HTML text, title '{title[:60]}', and {len(links)} hyperlinks.",
            plain_summary=f"Webpage '{title or 'Untitled'}': extracted text, {len(links)} links, and {len(entities)} identifiers.",
        )

    def _extract_yaml(self, text: str, encoding: str, ident: FileIdentificationResult, warnings: list[str]) -> ExtractionResult:
        try:
            data = yaml.safe_load(text)
        except yaml.YAMLError as exc:
            entities = extract_entities_from_text(text)
            return ExtractionResult(
                file_identification=ident,
                status="Partially analysed",
                extraction_method="yaml_parser_fallback",
                extracted_text=text[:50_000],
                entities=entities,
                warnings=warnings + [f"Malformed YAML syntax: {exc}"],
                errors=[f"YAML error: {exc}"],
                confidence=0.4,
                summary="YAML syntax error; extracted raw text entities only.",
                plain_summary=f"Malformed YAML file; salvaged {len(entities)} identifiers.",
            )
        dumped = json.dumps(data, indent=2, default=str)[:120_000]
        entities = extract_entities_from_text(dumped)
        return ExtractionResult(
            file_identification=ident,
            status="Successfully analysed",
            extraction_method="yaml_safe_loader",
            extracted_text=dumped,
            entities=entities,
            metadata={"encoding": encoding, "root_type": type(data).__name__},
            warnings=warnings,
            confidence=0.88,
            summary=f"Parsed YAML config/export ({len(entities)} entities).",
            plain_summary=f"YAML configuration/data file: extracted {len(entities)} identifiers.",
        )

    def _extract_vcf(self, text: str, encoding: str, ident: FileIdentificationResult, warnings: list[str]) -> ExtractionResult:
        cards = re.split(r"BEGIN:VCARD", text, flags=re.I)
        events: list[ExtractedEventRecord] = []
        for idx, card in enumerate(cards[1:], start=1):
            lines = [ln.strip() for ln in card.splitlines() if ln.strip() and not ln.upper().startswith("END:VCARD")]
            fn, tel, email_val, org, rev = "", [], [], "", None
            for ln in lines:
                upper = ln.upper()
                if upper.startswith("FN"):
                    fn = ln.split(":", 1)[-1].strip()
                elif upper.startswith("TEL"):
                    tel.append(ln.split(":", 1)[-1].strip())
                elif upper.startswith("EMAIL"):
                    email_val.append(ln.split(":", 1)[-1].strip())
                elif upper.startswith("ORG"):
                    org = ln.split(":", 1)[-1].strip()
                elif upper.startswith("REV"):
                    rev = ln.split(":", 1)[-1].strip()
            links: list[DirectLinkRecord] = []
            if fn:
                for ph in tel:
                    links.append(DirectLinkRecord("person", fn, "OWNS_PHONE", "phone", ph, f"vCard #{idx}"))
                for em in email_val:
                    links.append(DirectLinkRecord("person", fn, "HAS_EMAIL", "email", em, f"vCard #{idx}"))
            events.append(
                _make_event(
                    rev,
                    event_type="contact_card",
                    description=f"Contact: {fn or 'Unnamed'} | Phone: {', '.join(tel) or 'None'} | Email: {', '.join(email_val) or 'None'} | Org: {org or '-'}",
                    source_location=f"vcard #{idx}",
                    extraction_method="vcf_contact_parser",
                    structured_hints={"person": fn, "phone": ", ".join(tel), "email": ", ".join(email_val)},
                    confidence=0.92,
                    direct_links=links,
                )
            )
        entities = _merge_entities(events, text)
        return ExtractionResult(
            file_identification=ident,
            status="Successfully analysed",
            extraction_method="vcf_contact_parser",
            extracted_text=text[:80_000],
            events=events,
            entities=entities,
            metadata={"encoding": encoding, "contact_count": len(events)},
            warnings=warnings,
            confidence=0.92,
            summary=f"Extracted {len(events)} contact card(s) from vCard file.",
            plain_summary=f"Address book export: extracted {len(events)} contacts.",
        )

    def _extract_ics(self, text: str, encoding: str, ident: FileIdentificationResult, warnings: list[str]) -> ExtractionResult:
        unfolded = re.sub(r"\r?\n[ \t]", "", text)
        blocks = re.findall(r"BEGIN:VEVENT(.*?)END:VEVENT", unfolded, flags=re.S | re.I)
        events: list[ExtractedEventRecord] = []
        for idx, block in enumerate(blocks, start=1):
            fields: dict[str, str] = {}
            attendees: list[str] = []
            for ln in block.splitlines():
                if ":" not in ln:
                    continue
                k_raw, val = ln.split(":", 1)
                k = k_raw.split(";")[0].upper().strip()
                if k == "ATTENDEE":
                    attendees.append(val.replace("mailto:", "").strip())
                else:
                    fields[k] = val.strip()
            dtstart = fields.get("DTSTART")
            if dtstart and re.fullmatch(r"\d{8}T\d{6}Z?", dtstart):
                dtstart = f"{dtstart[0:4]}-{dtstart[4:6]}-{dtstart[6:8]}T{dtstart[9:11]}:{dtstart[11:13]}:{dtstart[13:15]}" + ("Z" if dtstart.endswith("Z") else "")
            summary = fields.get("SUMMARY", "Calendar Event")
            location = fields.get("LOCATION")
            organizer = fields.get("ORGANIZER", "").replace("mailto:", "").strip()
            events.append(
                _make_event(
                    dtstart,
                    event_type="calendar_event",
                    description=f"Calendar Event: {summary} | Organizer: {organizer or '-'} | Attendees: {', '.join(attendees) or '-'}",
                    source_location=f"vevent #{idx}",
                    extraction_method="ics_calendar_parser",
                    structured_hints={"from": organizer, "location": location or ""},
                    location=location,
                    confidence=0.92,
                )
            )
        entities = _merge_entities(events, text)
        return ExtractionResult(
            file_identification=ident,
            status="Successfully analysed",
            extraction_method="ics_calendar_parser",
            extracted_text=text[:80_000],
            events=events,
            entities=entities,
            metadata={"encoding": encoding, "vevent_count": len(events)},
            warnings=warnings,
            confidence=0.92,
            summary=f"Extracted {len(events)} calendar events from ICS file.",
            plain_summary=f"Calendar file: extracted {len(events)} scheduled events.",
        )
