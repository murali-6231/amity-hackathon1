"""Extractors for Apple Property Lists (PLIST) and Libpcap Packet Captures (PCAP)."""

from __future__ import annotations

import json
import plistlib
import re
import struct
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..config import RuntimeSettings
from ..core.file_identifier import FileIdentificationResult
from ..intelligence.entity_extractor import extract_entities_from_text
from .base import BaseExtractor, DirectLinkRecord, ExtractedEventRecord, ExtractionResult
from .text_structured import _make_event, _merge_entities


def _parse_ipv4_packet(pkt_data: bytes, linktype: int) -> dict[str, Any] | None:
    """Safely extract IPv4 src/dst and TCP/UDP ports from Ethernet (1), Raw IP (101), or Linux SLL (113)."""
    offset = 0
    if linktype == 1:
        if len(pkt_data) < 14:
            return None
        ethertype = struct.unpack(">H", pkt_data[12:14])[0]
        offset = 14
        if ethertype == 0x8100 and len(pkt_data) >= 18:
            ethertype = struct.unpack(">H", pkt_data[16:18])[0]
            offset = 18
        if ethertype != 0x0800:
            return None
    elif linktype == 113:
        if len(pkt_data) < 16:
            return None
        proto_type = struct.unpack(">H", pkt_data[14:16])[0]
        if proto_type != 0x0800:
            return None
        offset = 16
    elif linktype != 101:
        return None

    if len(pkt_data) < offset + 20:
        return None
    ip_hdr = pkt_data[offset : offset + 20]
    ver_ihl = ip_hdr[0]
    if (ver_ihl >> 4) != 4:
        return None
    ihl = (ver_ihl & 0x0F) * 4
    if ihl < 20 or len(pkt_data) < offset + ihl:
        return None

    proto = ip_hdr[9]
    src_ip = ".".join(str(b) for b in ip_hdr[12:16])
    dst_ip = ".".join(str(b) for b in ip_hdr[16:20])
    proto_name = {6: "TCP", 17: "UDP", 1: "ICMP"}.get(proto, f"IP-{proto}")
    src_port: int | None = None
    dst_port: int | None = None
    payload_offset = offset + ihl
    if proto in {6, 17} and len(pkt_data) >= payload_offset + 4:
        src_port, dst_port = struct.unpack(">HH", pkt_data[payload_offset : payload_offset + 4])
    return {
        "src_ip": src_ip,
        "dst_ip": dst_ip,
        "proto": proto_name,
        "src_port": src_port,
        "dst_port": dst_port,
    }


class PlistExtractor(BaseExtractor):
    name = "PlistExtractor"
    supported_formats = {"plist"}

    def extract(self, working_path: Path, ident: FileIdentificationResult, settings: RuntimeSettings) -> ExtractionResult:
        try:
            raw = working_path.read_bytes()
            data = plistlib.loads(raw)
        except Exception as exc:
            return ExtractionResult(
                file_identification=ident,
                status="Corrupted",
                extraction_method="stdlib_plistlib_parser",
                errors=[f"Unable to parse Apple Property List: {exc}"],
                summary="Corrupted PLIST file.",
                plain_summary="Damaged Apple Property List (.plist) file.",
            )

        events: list[ExtractedEventRecord] = []

        def walk(node: Any, path_str: str) -> None:
            if len(events) >= 500:
                return
            if isinstance(node, dict):
                hints = {str(k): str(v) for k, v in node.items() if not isinstance(v, (dict, list, bytes)) and v is not None}
                for k, v in node.items():
                    if isinstance(v, datetime) or (isinstance(v, str) and re.match(r"^\d{4}-\d{2}-\d{2}[T ]", v)):
                        ts_s = v.isoformat() if isinstance(v, datetime) else v
                        events.append(
                            _make_event(
                                ts_s,
                                event_type="plist_record",
                                description=f"PLIST '{path_str}.{k}': {ts_s} ({'; '.join(f'{hk}={hv}' for hk, hv in list(hints.items())[:4])})",
                                source_location=f"plist:{path_str}.{k}",
                                extraction_method="stdlib_plistlib_parser",
                                structured_hints=hints,
                                confidence=0.92,
                            )
                        )
                    elif isinstance(v, (dict, list)):
                        walk(v, f"{path_str}.{k}")
            elif isinstance(node, list):
                for idx, item in enumerate(node[:500]):
                    walk(item, f"{path_str}[{idx}]")

        walk(data, "$")
        pretty = json.dumps(data, indent=2, default=str)[:100_000]
        entities = _merge_entities(events, pretty)
        return ExtractionResult(
            file_identification=ident,
            status="Successfully analysed",
            extraction_method="stdlib_plistlib_parser",
            extracted_text=pretty,
            events=events,
            entities=entities,
            metadata={"root_type": type(data).__name__},
            confidence=0.92,
            summary=f"Parsed Apple Property List ({len(events)} timestamped fields, {len(entities)} entities).",
            plain_summary=f"Apple Property List (.plist): read keys/values, {len(events)} timestamps, and {len(entities)} identifiers.",
        )


class PCAPExtractor(BaseExtractor):
    name = "PCAPExtractor"
    supported_formats = {"pcap", "pcapng"}

    def extract(self, working_path: Path, ident: FileIdentificationResult, settings: RuntimeSettings) -> ExtractionResult:
        if ident.detected_format == "pcapng":
            with working_path.open("rb") as fh:
                sample = fh.read(512 * 1024)
            strings = [s.decode("ascii", errors="ignore") for s in re.findall(rb"[ -~]{6,160}", sample)[:200]]
            preview = "\n".join(strings)
            entities = extract_entities_from_text(preview)
            return ExtractionResult(
                file_identification=ident,
                status="Partially analysed",
                extraction_method="pcapng_header_inspector",
                extracted_text=preview[:40_000],
                entities=entities,
                metadata={"container": "PCAP-NG"},
                limitations=["Full PCAP-NG stream dissection requires Wireshark/tshark; inspected bounded printable payloads only."],
                confidence=0.5,
                summary=f"PCAP-NG capture identified; sampled {len(entities)} network identifiers.",
                plain_summary=f"Network capture (PCAP-NG): extracted {len(entities)} visible network identifiers; deep packet decoding requires Wireshark/tshark.",
            )

        # Standard Libpcap streaming parser (no full RAM load)
        file_size = working_path.stat().st_size
        events: list[ExtractedEventRecord] = []
        printable_chunks: list[str] = []
        pkt_count = 0
        ipv4_count = 0
        unique_ips: set[str] = set()
        protocols: dict[str, int] = {}
        first_ts: str | None = None
        last_ts: str | None = None

        try:
            with working_path.open("rb") as fh:
                ghdr = fh.read(24)
                if len(ghdr) < 24:
                    raise ValueError("Truncated PCAP global header.")
                magic = ghdr[:4]
                endian = "<" if magic in {b"\xd4\xc3\xb2\xa1", b"\x4d\x3c\xb2\xa1"} else ">"
                linktype = struct.unpack(f"{endian}I", ghdr[20:24])[0]
                while pkt_count < 5000 and fh.tell() + 16 <= file_size:
                    phdr = fh.read(16)
                    if len(phdr) < 16:
                        break
                    ts_sec, _ts_usec, incl_len, _orig_len = struct.unpack(f"{endian}IIII", phdr)
                    if incl_len > 262_144:
                        raise ValueError(f"Invalid PCAP packet length ({incl_len} bytes).")
                    pkt_data = fh.read(incl_len)
                    pkt_count += 1
                    ts_iso = datetime.fromtimestamp(ts_sec, tz=timezone.utc).isoformat()
                    if first_ts is None:
                        first_ts = ts_iso
                    last_ts = ts_iso
                    ip_info = _parse_ipv4_packet(pkt_data, linktype)
                    ascii_parts = [s.decode("ascii", errors="ignore") for s in re.findall(rb"[ -~]{6,140}", pkt_data)]
                    joined = " | ".join(ascii_parts[:6]) if ascii_parts else ""

                    if ip_info:
                        ipv4_count += 1
                        s_ip, d_ip, p_name = ip_info["src_ip"], ip_info["dst_ip"], ip_info["proto"]
                        unique_ips.update((s_ip, d_ip))
                        protocols[p_name] = protocols.get(p_name, 0) + 1
                        port_s = f":{ip_info['src_port']} -> {d_ip}:{ip_info['dst_port']}" if ip_info["src_port"] is not None else f" -> {d_ip}"
                        summary_line = f"[{ts_iso}] {p_name} {s_ip}{port_s}" + (f" | {joined[:120]}" if joined else "")
                        printable_chunks.append(summary_line)
                        if len(events) < 300:
                            events.append(
                                _make_event(
                                    ts_iso,
                                    event_type="network_packet",
                                    description=f"Packet #{pkt_count} ({p_name}): {s_ip}{port_s}" + (f" [{joined[:140]}]" if joined else ""),
                                    source_location=f"pcap packet #{pkt_count}",
                                    extraction_method="pcap_ipv4_stream_parser",
                                    structured_hints={"src_ip": s_ip, "dst_ip": d_ip},
                                    confidence=0.88,
                                    direct_links=[
                                        DirectLinkRecord(
                                            "ip",
                                            s_ip,
                                            "CONNECTED_TO",
                                            "ip",
                                            d_ip,
                                            f"{p_name} packet #{pkt_count}",
                                        )
                                    ],
                                )
                            )
                    elif joined:
                        printable_chunks.append(f"[{ts_iso}] {joined}")
                        if len(events) < 200 and any(k in joined for k in ("HTTP", "GET ", "POST ", "Host:", "DNS", "http://", "https://")):
                            events.append(
                                _make_event(
                                    ts_iso,
                                    event_type="network_packet_ascii",
                                    description=f"Packet #{pkt_count}: {joined[:260]}",
                                    source_location=f"pcap packet #{pkt_count}",
                                    extraction_method="pcap_header_stream_parser",
                                    confidence=0.78,
                                )
                            )
        except Exception as exc:
            return ExtractionResult(
                file_identification=ident,
                status="Corrupted",
                extraction_method="pcap_header_stream_parser",
                errors=[f"Corrupted PCAP capture: {exc}"],
                summary="Corrupted PCAP file.",
                plain_summary="Damaged PCAP network capture.",
            )

        if not events and first_ts:
            events.append(
                _make_event(
                    first_ts,
                    event_type="network_capture",
                    description=f"PCAP capture with {pkt_count} packet(s) from {first_ts} to {last_ts}",
                    source_location="pcap:packets",
                    extraction_method="pcap_header_stream_parser",
                    confidence=0.75,
                )
            )
        full_text = "\n".join(printable_chunks)[:80_000]
        entities = _merge_entities(events, full_text)
        return ExtractionResult(
            file_identification=ident,
            status="Partially analysed",
            extraction_method="pcap_ipv4_stream_parser" if ipv4_count else "pcap_header_stream_parser",
            extracted_text=full_text,
            events=events,
            entities=entities,
            metadata={
                "packet_count_sampled": pkt_count,
                "ipv4_packets": ipv4_count,
                "unique_ip_count": len(unique_ips),
                "protocols": protocols,
                "first_packet": first_ts,
                "last_packet": last_ts,
            },
            limitations=["Extracted packet timestamps, IPv4/TCP/UDP flow endpoints, and cleartext ASCII payloads; encrypted TLS/deep protocol dissection requires Wireshark/tshark."],
            confidence=0.78 if ipv4_count else 0.7,
            summary=f"Parsed {pkt_count} PCAP packets ({ipv4_count} IPv4 flows, {len(entities)} network identifiers).",
            plain_summary=f"Network capture (PCAP, {pkt_count} packets): extracted timestamps, {ipv4_count} IPv4 connections, and cleartext network identifiers.",
        )
