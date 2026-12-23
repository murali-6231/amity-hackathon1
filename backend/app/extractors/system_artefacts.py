"""Pure-Python extractors for Windows Shell Shortcuts (.lnk) and Event Logs (.evtx) with honest limits."""

from __future__ import annotations

import re
import struct
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from ..config import RuntimeSettings
from ..core.file_identifier import FileIdentificationResult
from ..intelligence.entity_extractor import extract_entities_from_text
from .base import BaseExtractor, DirectLinkRecord, ExtractedEventRecord, ExtractionResult
from .text_structured import _make_event, _merge_entities


FILETIME_EPOCH = datetime(1601, 1, 1, tzinfo=timezone.utc)


def _filetime_to_iso(raw_ft: int) -> str | None:
    if raw_ft <= 0 or raw_ft > 2_000_000_000_000_000_000:
        return None
    try:
        dt = FILETIME_EPOCH + timedelta(microseconds=raw_ft / 10.0)
        if 1980 <= dt.year <= 2100:
            return dt.strftime("%Y-%m-%dT%H:%M:%S+00:00")
    except Exception:
        return None
    return None


class WindowsLnkExtractor(BaseExtractor):
    name = "WindowsLnkExtractor"
    supported_formats = {"lnk"}

    def extract(self, working_path: Path, ident: FileIdentificationResult, settings: RuntimeSettings) -> ExtractionResult:
        raw = working_path.read_bytes()
        if len(raw) < 76 or raw[:4] != b"\x4c\x00\x00\x00":
            return ExtractionResult(
                file_identification=ident,
                status="Corrupted",
                extraction_method="ms_shllink_header_parser",
                errors=["Truncated or invalid Windows Shell Link (.lnk) header."],
                summary="Corrupted Windows LNK shortcut.",
                plain_summary="Damaged Windows shortcut (.lnk) file.",
            )

        ctime = _filetime_to_iso(struct.unpack("<Q", raw[28:36])[0])
        atime = _filetime_to_iso(struct.unpack("<Q", raw[36:44])[0])
        wtime = _filetime_to_iso(struct.unpack("<Q", raw[44:52])[0])
        target_size = struct.unpack("<I", raw[52:56])[0]

        ascii_paths = [
            s.decode("ascii", errors="ignore")
            for s in re.findall(rb"(?:[A-Za-z]:\\|\\\\)[ -~]{4,180}", raw[:262_144])
        ]
        utf16_paths = [
            m.decode("utf-16-le", errors="ignore")
            for m in re.findall(rb"(?:[A-Za-z]\x00:\x00\\\x00|(?:[ -~]\x00){5,120})", raw[:262_144])
        ]
        paths = list(dict.fromkeys([p.strip() for p in ascii_paths + utf16_paths if len(p.strip()) >= 5]))[:40]
        meta: dict[str, Any] = {
            "target_creation_time": ctime,
            "target_access_time": atime,
            "target_write_time": wtime,
            "target_file_size": target_size,
            "paths_detected": paths,
        }
        events: list[ExtractedEventRecord] = []
        target_hint = paths[0] if paths else "Unknown target"
        for label, ts_val in (("Target created", ctime), ("Target modified", wtime), ("Target accessed", atime)):
            if ts_val:
                events.append(
                    _make_event(
                        ts_val,
                        event_type="lnk_metadata",
                        description=f"Windows LNK {label}: {target_hint} ({target_size} B)",
                        source_location="MS-SHLLINK ShellLinkHeader",
                        extraction_method="ms_shllink_header_parser",
                        confidence=0.86,
                    )
                )
        text_blob = "\n".join(
            [f"TargetSize: {target_size}", f"Created: {ctime}", f"Modified: {wtime}", f"Accessed: {atime}", "Paths:"] + paths
        )
        entities = _merge_entities(events, text_blob)
        return ExtractionResult(
            file_identification=ident,
            status="Partially analysed",
            extraction_method="ms_shllink_header_parser",
            extracted_text=text_blob[:40_000],
            events=events,
            entities=entities,
            metadata=meta,
            limitations=["Parsed MS-SHLLINK header timestamps and embedded path strings; full Shell IDList parsing requires an external LNK parser."],
            confidence=0.78,
            summary=f"Parsed Windows LNK timestamps ({len(events)} events, {len(paths)} path strings).",
            plain_summary=f"Windows shortcut (.lnk): extracted {len(events)} target timestamp(s) and {len(paths)} path reference(s).",
        )


class WindowsEvtxExtractor(BaseExtractor):
    name = "WindowsEvtxExtractor"
    supported_formats = {"evtx"}

    @staticmethod
    def _parse_evtx_chunks(data: bytes) -> tuple[int, list[dict[str, Any]]]:
        """Scan ElfChnk 64KB blocks and extract **\\x00\\x00 event records (RecordID, FILETIME, strings)."""
        chunks_found = 0
        parsed_records: list[dict[str, Any]] = []
        search_pos = 4096 if len(data) > 4096 else 0
        while search_pos < len(data) and chunks_found < 32 and len(parsed_records) < 250:
            idx = data.find(b"ElfChnk\x00", search_pos)
            if idx == -1 or idx + 512 > len(data):
                break
            chunks_found += 1
            chunk = data[idx : idx + 65536]
            pos = 512
            while pos + 28 <= len(chunk) and len(parsed_records) < 250:
                if chunk[pos : pos + 4] != b"\x2a\x2a\x00\x00":
                    break
                rec_size = struct.unpack("<I", chunk[pos + 4 : pos + 8])[0]
                if rec_size < 28 or pos + rec_size > len(chunk):
                    break
                rec_id, raw_ft = struct.unpack("<QQ", chunk[pos + 8 : pos + 24])
                rec_body = chunk[pos + 24 : pos + rec_size]
                u16_strs = [
                    b.decode("utf-16-le", errors="ignore").strip()
                    for b in re.findall(rb"(?:[ -~]\x00){3,120}", rec_body)
                ]
                asc_strs = [
                    b.decode("ascii", errors="ignore").strip()
                    for b in re.findall(rb"[ -~]{4,120}", rec_body)
                ]
                strings = list(dict.fromkeys([s for s in u16_strs + asc_strs if s]))
                parsed_records.append({
                    "chunk_index": chunks_found,
                    "record_id": rec_id,
                    "timestamp_iso": _filetime_to_iso(raw_ft),
                    "strings": strings[:30],
                })
                pos += rec_size
            search_pos = idx + 65536
        return chunks_found, parsed_records

    def extract(self, working_path: Path, ident: FileIdentificationResult, settings: RuntimeSettings) -> ExtractionResult:
        with working_path.open("rb") as fh:
            hdr = fh.read(128)
            sample = hdr + fh.read(2 * 1024 * 1024)
        if len(hdr) < 48 or not hdr.startswith(b"ElfFile\x00"):
            return ExtractionResult(
                file_identification=ident,
                status="Corrupted",
                extraction_method="evtx_header_inspector",
                errors=["Invalid Windows EVTX ElfFile header."],
                summary="Corrupted EVTX file.",
                plain_summary="Damaged Windows Event Log (.evtx) file.",
            )

        oldest_chunk, current_chunk, next_rec_id, hdr_size, minor_ver, major_ver, hdr_blk, chunk_cnt = (
            struct.unpack("<QQQIHHHH", hdr[8:44]) if len(hdr) >= 44 else (0, 0, 0, 0, 0, 0, 0, 0)
        )
        flags = struct.unpack("<I", hdr[120:124])[0] if len(hdr) >= 124 else 0

        chunks_parsed, chunk_records = self._parse_evtx_chunks(sample)
        events: list[ExtractedEventRecord] = []
        record_lines: list[str] = []

        for rec in chunk_records:
            rec_text = " | ".join(rec["strings"])
            rec_ents = extract_entities_from_text(rec_text)
            ips = [e for e in rec_ents if e.entity_type == "ip"]
            accounts = [e for e in rec_ents if e.entity_type in {"account_id", "person"}]
            links: list[DirectLinkRecord] = []
            if accounts and ips:
                links.append(DirectLinkRecord(accounts[0].entity_type, accounts[0].display_label, "OBSERVED_WITH_IP", "ip", ips[0].display_label, f"EVTX record #{rec['record_id']}"))
            record_lines.append(f"[Chunk {rec['chunk_index']} | Record #{rec['record_id']} | {rec['timestamp_iso'] or 'NO_TS'}] {rec_text[:240]}")
            events.append(
                _make_event(
                    rec["timestamp_iso"],
                    event_type="evtx_event_record",
                    description=f"EVTX Record #{rec['record_id']}: {rec_text[:260] or 'Binary XML payload'}",
                    source_location=f"EVTX chunk {rec['chunk_index']} record #{rec['record_id']}",
                    extraction_method="evtx_elfchnk_record_parser",
                    confidence=0.82 if rec["timestamp_iso"] else 0.68,
                    direct_links=links,
                )
            )

        # Also inspect general bounded UTF-16LE/ASCII strings inside stub/small EVTX files
        utf16_strings = [
            b.decode("utf-16-le", errors="ignore").strip()
            for b in re.findall(rb"(?:[ -~]\x00){5,120}", sample[:512 * 1024])
        ]
        ascii_strings = [
            b.decode("ascii", errors="ignore").strip()
            for b in re.findall(rb"[ -~]{6,120}", sample[:512 * 1024])
        ]
        preview_lines = record_lines + list(dict.fromkeys([s for s in utf16_strings + ascii_strings if s and "ElfFile" not in s and "ElfChnk" not in s]))[:180]
        preview = "\n".join(preview_lines)
        entities = _merge_entities(events, preview) if events else extract_entities_from_text(preview)

        if not events:
            ips = [e for e in entities if e.entity_type == "ip"]
            accounts = [e for e in entities if e.entity_type in {"account_id", "person"}]
            links = []
            if accounts and ips:
                links.append(DirectLinkRecord(accounts[0].entity_type, accounts[0].display_label, "OBSERVED_WITH_IP", "ip", ips[0].display_label, "EVTX sampled strings"))
            events.append(
                _make_event(
                    None,
                    event_type="evtx_log_summary",
                    description=f"Windows EVTX v{major_ver}.{minor_ver}: {chunk_cnt} chunk(s), next_record_id={next_rec_id}, sampled {len(entities)} identifier(s)",
                    source_location="EVTX ElfFile Header",
                    extraction_method="evtx_header_inspector",
                    confidence=0.62,
                    direct_links=links,
                    extra_warnings=["Full Windows Event Log binary XML (BinXml) record decoding is partial; header & embedded strings extracted."],
                )
            )

        return ExtractionResult(
            file_identification=ident,
            status="Partially analysed",
            extraction_method="evtx_elfchnk_record_parser" if chunk_records else "evtx_header_inspector",
            extracted_text=preview[:60_000],
            events=events,
            entities=entities,
            metadata={
                "evtx_version": f"{major_ver}.{minor_ver}",
                "chunk_count": chunk_cnt,
                "chunks_parsed": chunks_parsed,
                "records_parsed": len(chunk_records),
                "next_record_id": next_rec_id,
                "oldest_chunk": oldest_chunk,
                "current_chunk": current_chunk,
                "flags": flags,
            },
            limitations=[
                "Parsed ElfFile header, ElfChnk records with FILETIME timestamps, and embedded UTF-16LE/ASCII BinXml strings; full Windows provider message-table rendering remains partial.",
            ],
            confidence=0.78 if chunk_records else 0.6,
            summary=f"EVTX v{major_ver}.{minor_ver} ({chunk_cnt} chunks, {len(chunk_records)} records parsed, {len(entities)} identifiers).",
            plain_summary=f"Windows Event Log (.evtx): parsed header ({chunk_cnt} chunks), {len(chunk_records)} timestamped record(s), and {len(entities)} embedded identifiers.",
        )
