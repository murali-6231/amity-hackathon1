"""Multi-signal automatic file identification engine for CASEWEAVE v2."""

from __future__ import annotations

import csv
import gzip
import io
import json
import mimetypes
import re
import tarfile
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

import filetype
import olefile
from charset_normalizer import from_bytes


COMPATIBLE_ALIASES: dict[str, set[str]] = {
    "jpeg": {"jpg", "jpeg", "jpe", "jfif"},
    "tiff": {"tif", "tiff"},
    "yaml": {"yml", "yaml"},
    "html": {"html", "htm", "xhtml"},
    "markdown": {"md", "markdown"},
    "txt": {
        "txt", "text", "log", "out", "conf", "cfg", "ini", "env",
        "properties", "reg", "inf", "sql", "ps1", "py", "js", "ts", "sh", "bat",
    },
    "log": {"log", "txt", "out"},
    "csv": {"csv", "txt"},
    "tsv": {"tsv", "tab", "txt"},
    "gz": {"gz", "tgz", "gzip"},
    "tar": {"tar", "tar.gz", "tgz", "tar.bz2", "tbz2"},
    "sqlite": {"sqlite", "sqlite3", "db", "db3"},
    "docx": {"docx", "docm"},
    "xlsx": {"xlsx", "xlsm"},
    "pptx": {"pptx", "pptm"},
    "mp4": {"mp4", "m4v", "m4a"},
    "m4a": {"m4a", "mp4", "aac"},
    "mov": {"mov", "qt"},
    "mkv": {"mkv", "mka"},
    "eml": {"eml", "txt"},
    "mbox": {"mbox", "mbx", "txt"},
    "heic": {"heic", "heif"},
    "json": {"json", "jsonl", "ndjson", "geojson", "har", "webmanifest"},
    "xml": {"xml", "svg", "kml", "gpx", "plist"},
    "plist": {"plist"},
}


@dataclass
class FileIdentificationResult:
    declared_extension: str
    detected_format: str
    detected_mime: str
    magic_signature: str
    detection_signals: list[str] = field(default_factory=list)
    extension_mismatch: bool = False
    mismatch_reason: str | None = None
    is_empty: bool = False
    is_text: bool = False
    detected_encoding: str | None = None


def _hex_prefix(header: bytes, length: int = 12) -> str:
    return " ".join(f"{b:02X}" for b in header[:length])


def _decode_text_sample(sample: bytes) -> tuple[bool, str | None, str]:
    if not sample:
        return True, "utf-8", ""
    if sample.startswith((b"\xff\xfe", b"\xfe\xff", b"\xff\xfe\x00\x00", b"\x00\x00\xfe\xff")):
        best = from_bytes(sample).best()
        if best is not None:
            return True, best.encoding, str(best)
    if b"\x00" in sample[:4096]:
        return False, None, ""
    best = from_bytes(sample).best()
    if best is None:
        try:
            text = sample.decode("utf-8")
            encoding = "utf-8"
        except UnicodeDecodeError:
            return False, None, ""
    else:
        text = str(best)
        encoding = best.encoding
    if not text:
        return True, encoding, ""
    control_count = sum(1 for ch in text if ord(ch) < 32 and ch not in "\r\n\t\f\v")
    if control_count / max(1, len(text)) > 0.05:
        return False, None, ""
    return True, encoding, text


def _inspect_zip_container(path: Path) -> tuple[str, str, str] | None:
    try:
        with zipfile.ZipFile(path, "r") as zf:
            names = set(zf.namelist()[:300])
            if "word/document.xml" in names:
                return (
                    "docx",
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    "ZIP/OOXML (Word DOCX)",
                )
            if "xl/workbook.xml" in names:
                return (
                    "xlsx",
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    "ZIP/OOXML (Excel XLSX)",
                )
            if "ppt/presentation.xml" in names:
                return (
                    "pptx",
                    "application/vnd.openxmlformats-officedocument.presentationml.presentation",
                    "ZIP/OOXML (PowerPoint PPTX)",
                )
            return "zip", "application/zip", "ZIP archive (PK\\x03\\x04)"
    except zipfile.BadZipFile:
        return "zip_corrupted", "application/zip", "Corrupted ZIP header (PK\\x03\\x04)"
    except Exception:
        return "zip", "application/zip", "ZIP signature (PK\\x03\\x04)"


def _inspect_ole2_container(path: Path) -> tuple[str, str, str]:
    try:
        if olefile.isOleFile(str(path)):
            with olefile.OleFileIO(str(path)) as ole:
                entries = {"/".join(entry) for entry in ole.listdir(streams=True, storages=True)}
                joined = " ".join(entries)
                if "__substg1.0_" in joined or "__properties_version1.0" in joined:
                    return "msg", "application/vnd.ms-outlook", "OLE2 Compound File (Outlook MSG)"
                if "WordDocument" in entries:
                    return "doc", "application/msword", "OLE2 Compound File (MS Word DOC)"
                if "Workbook" in entries or "Book" in entries:
                    return "xls", "application/vnd.ms-excel", "OLE2 Compound File (MS Excel XLS)"
                if "PowerPoint Document" in entries:
                    return "ppt", "application/vnd.ms-powerpoint", "OLE2 Compound File (MS PowerPoint)"
                if "EncryptedPackage" in entries:
                    return "ole2_encrypted", "application/x-ole-storage", "OLE2 EncryptedPackage"
                return "ole2", "application/x-ole-storage", "OLE2 Compound File"
    except Exception:
        pass
    return "ole2", "application/x-ole-storage", "OLE2 Magic (D0 CF 11 E0)"


def _inspect_isobmff(header: bytes) -> tuple[str, str, str] | None:
    if len(header) < 12 or header[4:8] != b"ftyp":
        return None
    brand = header[8:12].decode("ascii", errors="ignore")
    compatible = header[16:64].decode("ascii", errors="ignore")
    combined = f"{brand} {compatible}".lower()
    if any(b in combined for b in ("heic", "heix", "hevc", "hevx", "mif1", "msf1")):
        return "heic", "image/heic", f"ISO BMFF ftyp:{brand} (HEIC)"
    if any(b in combined for b in ("m4a", "m4b", "m4p")):
        return "m4a", "audio/mp4", f"ISO BMFF ftyp:{brand} (M4A Audio)"
    if "qt" in brand.lower():
        return "mov", "video/quicktime", f"ISO BMFF ftyp:{brand} (QuickTime MOV)"
    return "mp4", "video/mp4", f"ISO BMFF ftyp:{brand} (MP4)"


_WHATSAPP_CHAT_LINE_RE = re.compile(
    r"^(?:\[\d{1,2}/\d{1,2}/\d{2,4},?\s+\d{1,2}:\d{2}(?::\d{2})?(?:\s*[apAP][mM])?\]\s+[^:]{1,80}:|"
    r"\d{1,2}/\d{1,2}/\d{2,4},?\s+\d{1,2}:\d{2}(?::\d{2})?(?:\s*[apAP][mM])?\s+-\s+)"
)


def _looks_like_csv_or_tsv(text: str, ext: str) -> str | None:
    lines = [ln for ln in text.splitlines()[:25] if ln.strip()]
    if len(lines) < 2:
        return None
    # Prevent multi-line WhatsApp/chat exports (which have a comma inside [dd/mm/yyyy, HH:MM:SS])
    # from being misclassified as 2-column CSV tables.
    if ext not in {"csv", "tsv"} and sum(1 for ln in lines[:10] if _WHATSAPP_CHAT_LINE_RE.match(ln.strip())) >= 2:
        return None
    for delimiter, fmt in (("\t", "tsv"), (",", "csv")):
        try:
            rows = list(csv.reader(io.StringIO("\n".join(lines[:15])), delimiter=delimiter))
            counts = [len(r) for r in rows if r]
            if len(counts) >= 2 and counts[0] >= 2 and len(set(counts[:5])) <= 2:
                if ext == "tsv" and delimiter == "\t":
                    return "tsv"
                if delimiter == "\t" and "\t" in lines[0]:
                    return "tsv"
                if delimiter == ",":
                    return "csv"
        except Exception:
            continue
    return None


def _looks_like_email(text: str) -> str | None:
    lines = text.splitlines()[:40]
    if lines and lines[0].startswith("From ") and any(
        ln.lower().startswith(("from:", "subject:", "date:")) for ln in lines[1:20]
    ):
        return "mbox"
    header_hits = sum(
        1
        for ln in lines[:25]
        if re.match(r"^(From|To|Cc|Subject|Date|Message-ID|MIME-Version|Return-Path):\s+", ln, re.I)
    )
    if header_hits >= 3:
        return "eml"
    return None


def _looks_like_yaml(text: str, ext: str) -> bool:
    if ext not in {"yaml", "yml"} and not text.lstrip().startswith("---"):
        return False
    lines = [ln for ln in text.splitlines()[:30] if ln.strip() and not ln.strip().startswith("#")]
    kv_lines = sum(1 for ln in lines if re.match(r"^\s*[-A-Za-z0-9_.\"' ]+:\s*(.*)?$", ln))
    return kv_lines >= 2


def _check_extension_mismatch(declared_ext: str, detected_format: str) -> tuple[bool, str | None]:
    if not declared_ext or detected_format in {"unknown", "unknown_binary", "empty"}:
        return False, None
    ext = declared_ext.lower().lstrip(".")
    if ext == detected_format:
        return False, None
    aliases = COMPATIBLE_ALIASES.get(detected_format, set())
    if ext in aliases:
        return False, None
    if detected_format == "gz" and ext in {"gz", "tgz", "tar.gz"}:
        return False, None
    if detected_format in {"zip_corrupted", "ole2_encrypted"} and ext in {"zip", "docx", "xlsx", "pptx", "doc", "xls", "msg"}:
        return False, None
    return (
        True,
        f"File extension '.{ext}' does not match its detected content format '{detected_format}'.",
    )


def identify_file(path: Path, original_filename: str | None = None) -> FileIdentificationResult:
    name = original_filename or path.name
    lower_name = name.lower()
    declared_ext = "tar.gz" if lower_name.endswith(".tar.gz") else Path(name).suffix.lower().lstrip(".")
    signals: list[str] = [f"extension:.{declared_ext}"] if declared_ext else []

    file_size = path.stat().st_size if path.exists() else 0
    if file_size == 0:
        return FileIdentificationResult(
            declared_extension=declared_ext,
            detected_format="empty",
            detected_mime="application/x-empty",
            magic_signature="EMPTY (0 bytes)",
            detection_signals=signals + ["size:0_bytes"],
            is_empty=True,
        )

    with path.open("rb") as handle:
        header = handle.read(16384)

    magic_sig = f"HEX[{_hex_prefix(header)}]"
    guessed_mime, _ = mimetypes.guess_type(name)
    if guessed_mime:
        signals.append(f"mimetypes:{guessed_mime}")

    ft_kind = filetype.guess(header)
    if ft_kind is not None:
        signals.append(f"filetype:{ft_kind.extension} ({ft_kind.mime})")

    detected_format = "unknown"
    detected_mime = "application/octet-stream"

    if header.startswith(b"%PDF-"):
        detected_format, detected_mime, magic_sig = "pdf", "application/pdf", "PDF (%PDF-)"
    elif header.startswith(b"\x89PNG\r\n\x1a\n"):
        detected_format, detected_mime, magic_sig = "png", "image/png", "PNG (89 50 4E 47)"
    elif header.startswith(b"\xff\xd8\xff"):
        detected_format, detected_mime, magic_sig = "jpeg", "image/jpeg", "JPEG (FF D8 FF)"
    elif len(header) >= 12 and header[:4] == b"RIFF" and header[8:12] == b"WEBP":
        detected_format, detected_mime, magic_sig = "webp", "image/webp", "RIFF/WEBP"
    elif len(header) >= 12 and header[:4] == b"RIFF" and header[8:12] == b"WAVE":
        detected_format, detected_mime, magic_sig = "wav", "audio/wav", "RIFF/WAVE"
    elif len(header) >= 12 and header[:4] == b"RIFF" and header[8:12] == b"AVI ":
        detected_format, detected_mime, magic_sig = "avi", "video/x-msvideo", "RIFF/AVI"
    elif header.startswith((b"II*\x00", b"MM\x00*")):
        detected_format, detected_mime, magic_sig = "tiff", "image/tiff", "TIFF (II*/MM*)"
    elif header.startswith(b"BM"):
        detected_format, detected_mime, magic_sig = "bmp", "image/bmp", "BMP (42 4D)"
    elif header.startswith((b"GIF87a", b"GIF89a")):
        detected_format, detected_mime, magic_sig = "gif", "image/gif", "GIF87a/89a"
    elif header.startswith(b"SQLite format 3\x00"):
        detected_format, detected_mime, magic_sig = "sqlite", "application/vnd.sqlite3", "SQLite format 3"
    elif header.startswith(b"OggS"):
        detected_format, detected_mime, magic_sig = "ogg", "audio/ogg", "OggS container"
    elif header.startswith(b"fLaC"):
        detected_format, detected_mime, magic_sig = "flac", "audio/flac", "FLAC stream"
    elif header.startswith(b"\x1a\x45\xdf\xa3"):
        if b"webm" in header[:256].lower():
            detected_format, detected_mime, magic_sig = "webm", "video/webm", "EBML/WebM"
        else:
            detected_format, detected_mime, magic_sig = "mkv", "video/x-matroska", "EBML/Matroska"
    elif header.startswith(b"ID3") or (len(header) >= 2 and header[0] == 0xFF and (header[1] & 0xE6) == 0xE2):
        detected_format, detected_mime, magic_sig = "mp3", "audio/mpeg", "MP3 (ID3/MPEG sync)"
    elif len(header) >= 2 and header[0] == 0xFF and (header[1] & 0xF6) == 0xF0:
        detected_format, detected_mime, magic_sig = "aac", "audio/aac", "AAC ADTS sync"
    elif header.startswith(b"\x1f\x8b\x08"):
        detected_format, detected_mime, magic_sig = "gz", "application/gzip", "GZIP (1F 8B 08)"
        try:
            with gzip.open(path, "rb") as gz:
                tar_hdr = gz.read(512)
                if len(tar_hdr) >= 265 and tar_hdr[257:262] == b"ustar":
                    detected_format, detected_mime, magic_sig = "tar", "application/x-tar", "GZIP+TAR (ustar)"
        except Exception:
            pass
    elif len(header) >= 265 and header[257:262] == b"ustar":
        detected_format, detected_mime, magic_sig = "tar", "application/x-tar", "POSIX TAR (ustar)"
    elif header.startswith((b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08")):
        zip_info = _inspect_zip_container(path)
        if zip_info:
            detected_format, detected_mime, magic_sig = zip_info
    elif header.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"):
        detected_format, detected_mime, magic_sig = _inspect_ole2_container(path)
    elif header.lstrip().startswith(b"{\\rtf"):
        detected_format, detected_mime, magic_sig = "rtf", "application/rtf", "RTF ({\\rtf)"
    elif header.startswith(b"MZ"):
        detected_format, detected_mime, magic_sig = "pe_executable", "application/vnd.microsoft.portable-executable", "PE/MZ Executable"
    elif header.startswith(b"\x7fELF"):
        detected_format, detected_mime, magic_sig = "elf_executable", "application/x-elf", "ELF Binary"
    elif header.startswith(b"bplist00"):
        detected_format, detected_mime, magic_sig = "plist", "application/x-plist", "Apple Binary Property List (bplist00)"
    elif header[:4] in {b"\xd4\xc3\xb2\xa1", b"\xa1\xb2\xc3\xd4", b"\x4d\x3c\xb2\xa1", b"\xa1\xb2\x3c\x4d"}:
        detected_format, detected_mime, magic_sig = "pcap", "application/vnd.tcpdump.pcap", "Libpcap Network Capture"
    elif header.startswith(b"\x0a\x0d\x0d\x0a") and len(header) >= 12 and header[8:12] == b"\x4d\x3c\x2b\x1a":
        detected_format, detected_mime, magic_sig = "pcapng", "application/x-pcapng", "PCAP-NG Network Capture"
    elif header.startswith(b"7z\xbc\xaf\x27\x1c"):
        detected_format, detected_mime, magic_sig = "7z", "application/x-7z-compressed", "7-Zip Archive"
    elif header.startswith(b"Rar!\x1a\x07"):
        detected_format, detected_mime, magic_sig = "rar", "application/vnd.rar", "RAR Archive"
    elif header.startswith(b"ElfFile\x00"):
        detected_format, detected_mime, magic_sig = "evtx", "application/x-ms-evtx", "Windows Event Log (EVTX)"
    elif header.startswith(b"\x4c\x00\x00\x00\x01\x14\x02\x00"):
        detected_format, detected_mime, magic_sig = "lnk", "application/x-ms-shortcut", "Windows Shell Shortcut (LNK)"
    else:
        iso_info = _inspect_isobmff(header)
        if iso_info:
            detected_format, detected_mime, magic_sig = iso_info
        elif ft_kind is not None:
            detected_format, detected_mime, magic_sig = ft_kind.extension, ft_kind.mime, f"filetype:{ft_kind.extension}"

    if detected_format != "unknown":
        signals.append(f"magic:{magic_sig}")
        mismatch, mismatch_reason = _check_extension_mismatch(declared_ext, detected_format)
        return FileIdentificationResult(
            declared_extension=declared_ext,
            detected_format=detected_format,
            detected_mime=detected_mime,
            magic_signature=magic_sig,
            detection_signals=signals,
            extension_mismatch=mismatch,
            mismatch_reason=mismatch_reason,
        )

    is_text, encoding, text_sample = _decode_text_sample(header)
    if is_text:
        signals.append(f"encoding:{encoding or 'utf-8'}")
        stripped = text_sample.lstrip()
        lower_sample = stripped.lower()

        if "BEGIN:VCARD" in text_sample:
            detected_format, detected_mime, magic_sig = "vcf", "text/vcard", "vCard (BEGIN:VCARD)"
        elif "BEGIN:VCALENDAR" in text_sample:
            detected_format, detected_mime, magic_sig = "ics", "text/calendar", "iCalendar (BEGIN:VCALENDAR)"
        else:
            email_fmt = _looks_like_email(text_sample)
            if email_fmt == "mbox":
                detected_format, detected_mime, magic_sig = "mbox", "application/mbox", "MBOX spool header"
            elif email_fmt == "eml":
                detected_format, detected_mime, magic_sig = "eml", "message/rfc822", "RFC-822 Email headers"
            elif stripped.startswith(("{", "[")):
                try:
                    full_sample = path.read_bytes()[: 2 * 1024 * 1024]
                    _, _, full_text = _decode_text_sample(full_sample)
                    try:
                        json.loads(full_text)
                        detected_format, detected_mime, magic_sig = "json", "application/json", "Valid JSON payload"
                    except json.JSONDecodeError:
                        # Check JSONL / NDJSON (one valid JSON object per non-empty line)
                        lines_jl = [ln.strip() for ln in full_text.splitlines()[:50] if ln.strip()]
                        if len(lines_jl) >= 1 and all(ln.startswith(("{", "[")) for ln in lines_jl[:10]):
                            parsed_ok = 0
                            for ln in lines_jl[:10]:
                                json.loads(ln)
                                parsed_ok += 1
                            if parsed_ok >= 1:
                                detected_format, detected_mime, magic_sig = "json", "application/x-ndjson", "Valid JSONL / NDJSON stream"
                except Exception:
                    if declared_ext in {"json", "jsonl", "ndjson", "har"}:
                        detected_format, detected_mime, magic_sig = "json", "application/json", "Malformed JSON candidate"
            if detected_format == "unknown":
                if lower_sample.startswith("<!doctype html") or "<html" in lower_sample[:500]:
                    detected_format, detected_mime, magic_sig = "html", "text/html", "HTML markup"
                elif stripped.startswith("<?xml") or lower_sample.startswith("<svg") or (stripped.startswith("<") and ">" in stripped[:200] and declared_ext in {"xml", "kml", "gpx", "svg", "plist"}):
                    detected_format, detected_mime, magic_sig = "xml", "application/xml", "XML markup"
                elif _looks_like_csv_or_tsv(text_sample, declared_ext):
                    tabular = _looks_like_csv_or_tsv(text_sample, declared_ext)
                    detected_format = tabular or "csv"
                    detected_mime = "text/tab-separated-values" if detected_format == "tsv" else "text/csv"
                    magic_sig = f"Delimited tabular ({detected_format.upper()})"
                elif _looks_like_yaml(text_sample, declared_ext):
                    detected_format, detected_mime, magic_sig = "yaml", "application/yaml", "YAML structure"
                elif declared_ext in {"md", "markdown"}:
                    detected_format, detected_mime, magic_sig = "markdown", "text/markdown", "Markdown text"
                elif declared_ext == "log" or re.search(r"^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}", text_sample, re.M):
                    detected_format, detected_mime, magic_sig = "log", "text/plain", "Timestamped log text"
                elif declared_ext in {"csv", "tsv", "json", "xml", "html", "yaml", "yml", "eml", "mbox", "vcf", "ics"}:
                    detected_format = "yaml" if declared_ext == "yml" else declared_ext
                    detected_mime = guessed_mime or "text/plain"
                    magic_sig = f"Text fallback ({declared_ext.upper()})"
                else:
                    detected_format, detected_mime, magic_sig = "txt", "text/plain", "Plain UTF-8/ASCII text"

        signals.append(f"content:{magic_sig}")
        mismatch, mismatch_reason = _check_extension_mismatch(declared_ext, detected_format)
        return FileIdentificationResult(
            declared_extension=declared_ext,
            detected_format=detected_format,
            detected_mime=detected_mime,
            magic_signature=magic_sig,
            detection_signals=signals,
            extension_mismatch=mismatch,
            mismatch_reason=mismatch_reason,
            is_text=True,
            detected_encoding=encoding,
        )

    return FileIdentificationResult(
        declared_extension=declared_ext,
        detected_format="unknown_binary",
        detected_mime=guessed_mime or "application/octet-stream",
        magic_signature=f"Unknown binary ({_hex_prefix(header)})",
        detection_signals=signals + ["binary:unrecognized_magic"],
    )
