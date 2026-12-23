"""Extractors for PDF, DOCX, DOC, XLSX, XLS, PPTX, and RTF documents in CASEWEAVE v2."""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

import msoffcrypto
import olefile
import openpyxl
import pymupdf as fitz
import xlrd
from docx import Document as DocxDocument
from pptx import Presentation
from pypdf import PdfReader
from striprtf.striprtf import rtf_to_text

from ..config import RuntimeSettings
from ..core.file_identifier import FileIdentificationResult
from .base import BaseExtractor, ExtractedEventRecord, ExtractionResult
from .ocr_helper import is_ocr_available, run_local_ocr
from .text_structured import _make_event, _merge_entities, read_text_safely


def _is_msoffice_encrypted(path: Path) -> bool:
    try:
        with path.open("rb") as handle:
            return bool(msoffcrypto.OfficeFile(handle).is_encrypted())
    except Exception:
        return False


def _extract_timestamped_lines_from_text(
    text: str, *, source_prefix: str, method: str, event_type: str = "document_statement"
) -> list[ExtractedEventRecord]:
    events: list[ExtractedEventRecord] = []
    patterns = [
        re.compile(r"\b(\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(?::\d{2})?(?:\s*(?:Z|IST|UTC|[+-]\d{2}:?\d{2}))?)\b"),
        re.compile(r"\b(\d{1,2}/\d{1,2}/\d{2,4}(?:,?\s+\d{1,2}:\d{2}(?::\d{2})?(?:\s*[apAP][mM])?)?)\b"),
    ]
    for line_no, line in enumerate(text.splitlines(), start=1):
        clean = line.strip()
        if len(clean) < 10:
            continue
        found_ts = next((m.group(1) for pat in patterns if (m := pat.search(clean))), None)
        if found_ts:
            loc_match = re.search(r"\b(?:near|at)\s+([A-Z][A-Za-z0-9\s-]{3,40})", clean)
            coord_match = re.search(r"\b(-?\d{1,2}\.\d{3,7})\s*,\s*(-?\d{1,3}\.\d{3,7})\b", clean)
            lat_v = float(coord_match.group(1)) if coord_match else None
            lon_v = float(coord_match.group(2)) if coord_match else None
            loc_str = loc_match.group(1).strip(" .;,") if loc_match else (f"{lat_v:.5f}, {lon_v:.5f}" if lat_v is not None and lon_v is not None else None)
            events.append(
                _make_event(
                    found_ts,
                    event_type=event_type,
                    description=clean[:360],
                    source_location=f"{source_prefix} line {line_no}",
                    extraction_method=method,
                    location=loc_str,
                    latitude=lat_v,
                    longitude=lon_v,
                    confidence=0.82,
                )
            )
        if len(events) >= 250:
            break
    return events


def _parse_pdf_date(raw: str | None) -> str | None:
    if not raw:
        return None
    m = re.match(r"D:(\d{4})(\d{2})(\d{2})(\d{2})?(\d{2})?(\d{2})?([+-Z].*)?", raw.strip())
    if not m:
        return raw
    y, mo, d, hh, mm, ss, tz = m.groups()
    hh, mm, ss = hh or "00", mm or "00", ss or "00"
    tz_clean = ""
    if tz:
        tz_clean = tz.replace("'", "")
        if tz_clean.startswith("Z"):
            tz_clean = "Z"
        elif len(tz_clean) == 5 and tz_clean[0] in "+-":
            tz_clean = f"{tz_clean[:3]}:{tz_clean[3:]}"
    return f"{y}-{mo}-{d}T{hh}:{mm}:{ss}{tz_clean}"


class PDFExtractor(BaseExtractor):
    name = "PDFExtractor"
    supported_formats = {"pdf"}

    def extract(self, working_path: Path, ident: FileIdentificationResult, settings: RuntimeSettings) -> ExtractionResult:
        warnings: list[str] = []
        limitations: list[str] = []

        try:
            reader = PdfReader(str(working_path))
            if reader.is_encrypted:
                return ExtractionResult(
                    file_identification=ident,
                    status="Encrypted",
                    extraction_method="pypdf_encryption_check",
                    metadata={"encrypted": True},
                    errors=["This PDF is password-protected. CASEWEAVE never attempts to bypass encryption."],
                    limitations=["Provide an authorized unencrypted copy to read text content."],
                    confidence=1.0,
                    summary="Password-protected PDF detected.",
                    plain_summary="Locked PDF: password required. Original file preserved safely.",
                )
        except Exception:
            pass

        try:
            doc = fitz.open(str(working_path))
        except Exception as exc:
            return ExtractionResult(
                file_identification=ident,
                status="Corrupted",
                extraction_method="pymupdf_reader",
                errors=[f"PDF file could not be opened: {exc}"],
                confidence=0.2,
                summary="Corrupted or damaged PDF file.",
                plain_summary="Corrupted PDF: structure could not be read.",
            )

        try:
            if doc.needs_pass or doc.is_encrypted:
                return ExtractionResult(
                    file_identification=ident,
                    status="Encrypted",
                    extraction_method="pymupdf_encryption_check",
                    metadata={"encrypted": True, "page_count": doc.page_count},
                    errors=["This PDF requires a password."],
                    limitations=["CASEWEAVE does not crack or bypass document passwords."],
                    confidence=1.0,
                    summary="Password-protected PDF detected.",
                    plain_summary="Locked PDF: password required.",
                )

            meta = dict(doc.metadata or {})
            pages_text: list[str] = []
            events: list[ExtractedEventRecord] = []
            ocr_used = False
            ocr_ready, ocr_engine_name = is_ocr_available()

            for page_idx in range(min(doc.page_count, 200)):
                page = doc.load_page(page_idx)
                page_text = (page.get_text("text") or "").strip()
                # If scanned image PDF page and local OCR is available, run OCR safely
                if not page_text and ocr_ready and page_idx < 15:
                    try:
                        pix = page.get_pixmap(dpi=180)
                        tmp_img = working_path.parent / f"ocr_page_{page_idx + 1}.png"
                        pix.save(str(tmp_img))
                        ocr_res = run_local_ocr(tmp_img, timeout_seconds=20)
                        if ocr_res.text.strip():
                            page_text = ocr_res.text.strip()
                            ocr_used = True
                    except Exception:
                        pass

                if page_text:
                    pages_text.append(f"--- Page {page_idx + 1} ---\n{page_text}")
                    events.extend(_extract_timestamped_lines_from_text(page_text, source_prefix=f"page {page_idx + 1}", method="pymupdf_text_extractor"))

            creation_ts = _parse_pdf_date(meta.get("creationDate"))
            if creation_ts:
                events.append(
                    _make_event(
                        creation_ts,
                        event_type="document_metadata",
                        description=f"PDF created (Author: {meta.get('author') or 'Unknown'})",
                        source_location="PDF metadata /CreationDate",
                        extraction_method="pymupdf_metadata",
                        structured_hints={"author": meta.get("author") or ""},
                        confidence=0.88,
                    )
                )

            full_text = "\n\n".join(pages_text)
            if not full_text.strip():
                warnings.append("PDF has no selectable text (likely scanned pages).")
                if not ocr_ready:
                    limitations.append("Local OCR engine is not installed; scanned image pages were not OCR-read.")
                status = "Partially analysed"
                plain = f"Scanned PDF ({doc.page_count} page(s)): no text layer present; metadata read."
            else:
                status = "Successfully analysed"
                plain = f"PDF document ({doc.page_count} page(s)): extracted text{' via local OCR' if ocr_used else ''} and {len(events)} timestamped records."

            entities = _merge_entities(events, full_text)
            return ExtractionResult(
                file_identification=ident,
                status=status,
                extraction_method="pymupdf_pdf_extractor",
                extracted_text=full_text[:120_000],
                events=events,
                entities=entities,
                metadata={
                    "page_count": doc.page_count,
                    "author": meta.get("author"),
                    "creator": meta.get("creator"),
                    "producer": meta.get("producer"),
                    "creation_date": meta.get("creationDate"),
                    "mod_date": meta.get("modDate"),
                    "ocr_used": ocr_used,
                    "ocr_engine": ocr_engine_name if ocr_used else None,
                },
                warnings=warnings,
                limitations=limitations,
                confidence=0.92 if status == "Successfully analysed" else 0.55,
                summary=f"Extracted text across {doc.page_count} page(s), {len(events)} events, and {len(entities)} entities.",
                plain_summary=plain,
            )
        finally:
            doc.close()


class DOCXExtractor(BaseExtractor):
    name = "DOCXExtractor"
    supported_formats = {"docx"}

    def extract(self, working_path: Path, ident: FileIdentificationResult, settings: RuntimeSettings) -> ExtractionResult:
        if _is_msoffice_encrypted(working_path):
            return ExtractionResult(file_identification=ident, status="Encrypted", extraction_method="msoffcrypto_check", errors=["DOCX document is password-encrypted."], summary="Encrypted Word document.", plain_summary="Locked Word document (password required).")
        try:
            doc = DocxDocument(str(working_path))
        except Exception as exc:
            return ExtractionResult(file_identification=ident, status="Corrupted", extraction_method="python_docx_reader", errors=[f"Failed to open DOCX: {exc}"], summary="Corrupted DOCX file.", plain_summary="Corrupted Word document.")

        lines = [p.text.strip() for p in doc.paragraphs if p.text.strip()]
        for t_idx, table in enumerate(doc.tables, start=1):
            for row in table.rows:
                vals = [c.text.strip() for c in row.cells if c.text.strip()]
                if vals:
                    lines.append(f"[Table {t_idx}] " + " | ".join(vals))
        full_text = "\n".join(lines)
        props = doc.core_properties
        events = _extract_timestamped_lines_from_text(full_text, source_prefix="docx", method="python_docx_extractor")
        if props.created:
            events.append(_make_event(props.created.isoformat(), event_type="document_metadata", description=f"Word document created by {props.author or 'Unknown'}", source_location="DOCX properties", extraction_method="python_docx_metadata", structured_hints={"author": props.author or ""}, confidence=0.9))
        entities = _merge_entities(events, full_text)
        has_content = bool(full_text.strip())
        warnings = [] if has_content else ["Word document contains 0 readable paragraphs or table cells (may be blank or contain only embedded images)."]
        return ExtractionResult(
            file_identification=ident,
            status="Successfully analysed" if has_content else "Partially analysed",
            extraction_method="python_docx_extractor",
            extracted_text=full_text[:120_000],
            events=events,
            entities=entities,
            metadata={"author": props.author, "created": props.created.isoformat() if props.created else None, "modified": props.modified.isoformat() if props.modified else None, "paragraphs": len(doc.paragraphs), "tables": len(doc.tables)},
            warnings=warnings,
            confidence=0.92 if has_content else 0.55,
            summary=f"Extracted {len(doc.paragraphs)} paragraphs and {len(doc.tables)} tables from DOCX.",
            plain_summary=(
                f"Word document: read {len(doc.paragraphs)} paragraphs and found {len(entities)} identifiers."
                if has_content
                else "Word document had no readable body text (metadata only)."
            ),
        )


class LegacyDOCExtractor(BaseExtractor):
    name = "LegacyDOCExtractor"
    supported_formats = {"doc"}

    def extract(self, working_path: Path, ident: FileIdentificationResult, settings: RuntimeSettings) -> ExtractionResult:
        if _is_msoffice_encrypted(working_path):
            return ExtractionResult(file_identification=ident, status="Encrypted", extraction_method="ole2_encryption_check", errors=["Legacy DOC file is password-encrypted."], summary="Encrypted legacy DOC file.", plain_summary="Locked legacy Word (.doc) file.")
        try:
            with olefile.OleFileIO(str(working_path)) as ole:
                m = ole.get_metadata()
                meta = {
                    "author": (m.author or b"").decode("utf-8", errors="ignore") if isinstance(m.author, bytes) else m.author,
                    "create_time": m.create_time.isoformat() if m.create_time else None,
                    "last_saved_time": m.last_saved_time.isoformat() if m.last_saved_time else None,
                }
                raw_stream = ole.openstream("WordDocument").read(512 * 1024) if ole.exists("WordDocument") else b""
        except Exception as exc:
            return ExtractionResult(file_identification=ident, status="Corrupted", extraction_method="olefile_doc_reader", errors=[f"Corrupted legacy DOC container: {exc}"], summary="Corrupted legacy DOC.", plain_summary="Corrupted legacy Word (.doc) file.")

        ascii_runs = re.findall(rb"[ -~\r\n\t]{5,}", raw_stream)
        utf16_runs = re.findall(rb"(?:[ -~]\x00){5,}", raw_stream)
        extracted = "\n".join([r.decode("ascii", errors="ignore") for r in ascii_runs] + [r.decode("utf-16-le", errors="ignore") for r in utf16_runs])[:80_000]
        events = _extract_timestamped_lines_from_text(extracted, source_prefix="doc_stream", method="olefile_doc_partial")
        if meta.get("create_time"):
            events.append(_make_event(meta["create_time"], event_type="document_metadata", description=f"Legacy DOC created (Author: {meta.get('author') or 'Unknown'})", source_location="OLE2 SummaryInformation", extraction_method="olefile_metadata", structured_hints={"author": str(meta.get("author") or "")}, confidence=0.85))
        entities = _merge_entities(events, extracted)
        return ExtractionResult(
            file_identification=ident,
            status="Partially analysed",
            extraction_method="olefile_doc_partial",
            extracted_text=extracted,
            events=events,
            entities=entities,
            metadata=meta,
            limitations=["Legacy binary .doc files use heuristic text stream extraction; complex formatting or embedded objects are omitted."],
            confidence=0.65,
            summary=f"Extracted metadata and readable text runs from legacy .doc ({len(entities)} entities).",
            plain_summary=f"Legacy Word (.doc): partially extracted text and metadata ({len(entities)} identifiers).",
        )


class XLSXExtractor(BaseExtractor):
    name = "XLSXExtractor"
    supported_formats = {"xlsx"}

    def extract(self, working_path: Path, ident: FileIdentificationResult, settings: RuntimeSettings) -> ExtractionResult:
        if _is_msoffice_encrypted(working_path):
            return ExtractionResult(file_identification=ident, status="Encrypted", extraction_method="msoffcrypto_check", errors=["XLSX workbook is encrypted."], summary="Encrypted XLSX workbook.", plain_summary="Locked Excel workbook (password required).")
        try:
            wb = openpyxl.load_workbook(str(working_path), read_only=True, data_only=True)
        except Exception as exc:
            return ExtractionResult(file_identification=ident, status="Corrupted", extraction_method="openpyxl_reader", errors=[f"Failed to open XLSX: {exc}"], summary="Corrupted XLSX workbook.", plain_summary="Corrupted Excel file.")

        events: list[ExtractedEventRecord] = []
        preview: list[str] = []
        warnings: list[str] = []
        sheets = list(wb.sheetnames)
        try:
            for sname in sheets[:20]:
                ws = wb[sname]
                headers: list[str] = []
                for row_idx, row in enumerate(ws.iter_rows(values_only=True), start=1):
                    vals = [str(c).strip() if c is not None else "" for c in row]
                    if not any(vals):
                        continue
                    if row_idx == 1 or not headers:
                        headers = [v or f"col_{i}" for i, v in enumerate(vals, start=1)]
                        preview.append(f"[{sname}] Headers: {', '.join(headers)}")
                        continue
                    if row_idx > 1200:
                        warnings.append(f"Sheet '{sname}' exceeded 1,200 rows; extraction capped at 1,200 rows.")
                        break
                    rd = {headers[i]: vals[i] for i in range(min(len(headers), len(vals))) if vals[i]}
                    preview.append(f"[{sname}:{row_idx}] " + "; ".join(f"{k}={v}" for k, v in list(rd.items())[:8]))
                    ts = next((v for k, v in rd.items() if any(tk in k.lower() for tk in ("time", "date", "created", "timestamp"))), None)
                    loc = next((v for k, v in rd.items() if any(lk in k.lower() for lk in ("loc", "tower", "addr", "place"))), None)
                    events.append(_make_event(ts, event_type="spreadsheet_row", description="; ".join(f"{k}={v}" for k, v in list(rd.items())[:6]), source_location=f"sheet '{sname}' row {row_idx}", extraction_method="openpyxl_streaming_reader", structured_hints=rd, location=loc, confidence=0.88))
        finally:
            wb.close()

        full_text = "\n".join(preview)[:120_000]
        entities = _merge_entities(events, full_text)
        has_rows = len(events) > 0
        if not has_rows:
            warnings.append("Workbook contained no data rows.")
        return ExtractionResult(
            file_identification=ident,
            status="Successfully analysed" if has_rows else "Partially analysed",
            extraction_method="openpyxl_streaming_reader",
            extracted_text=full_text,
            events=events,
            entities=entities,
            metadata={"sheet_names": sheets, "sheet_count": len(sheets)},
            warnings=warnings,
            confidence=0.9 if has_rows else 0.5,
            summary=f"Extracted {len(events)} rows across {len(sheets)} Excel sheets.",
            plain_summary=f"Excel workbook ({len(sheets)} sheet(s)): extracted {len(events)} rows and {len(entities)} identifiers.",
        )


class XLSExtractor(BaseExtractor):
    name = "XLSExtractor"
    supported_formats = {"xls"}

    def extract(self, working_path: Path, ident: FileIdentificationResult, settings: RuntimeSettings) -> ExtractionResult:
        if _is_msoffice_encrypted(working_path):
            return ExtractionResult(file_identification=ident, status="Encrypted", extraction_method="xlrd_encryption_check", errors=["Legacy XLS workbook is encrypted."], summary="Encrypted XLS.", plain_summary="Locked legacy Excel (.xls) workbook.")
        try:
            wb = xlrd.open_workbook(str(working_path))
        except Exception as exc:
            status = "Encrypted" if "encrypt" in str(exc).lower() else "Corrupted"
            return ExtractionResult(file_identification=ident, status=status, extraction_method="xlrd_reader", errors=[f"Unable to read XLS: {exc}"], summary=f"{status} XLS file.", plain_summary=f"{status} legacy Excel (.xls) file.")

        events: list[ExtractedEventRecord] = []
        lines: list[str] = []
        for sname in wb.sheet_names()[:15]:
            sheet = wb.sheet_by_name(sname)
            if sheet.nrows == 0:
                continue
            headers = [str(sheet.cell_value(0, c)).strip() or f"col_{c}" for c in range(sheet.ncols)]
            for r in range(1, min(sheet.nrows, 1000)):
                vals = [str(sheet.cell_value(r, c)).strip() for c in range(sheet.ncols)]
                if not any(vals):
                    continue
                rd = {headers[i]: vals[i] for i in range(len(headers)) if vals[i]}
                lines.append(f"[{sname}:{r+1}] " + "; ".join(f"{k}={v}" for k, v in list(rd.items())[:6]))
                ts = next((v for k, v in rd.items() if any(tk in k.lower() for tk in ("time", "date"))), None)
                events.append(_make_event(ts, event_type="spreadsheet_row", description="; ".join(f"{k}={v}" for k, v in list(rd.items())[:6]), source_location=f"sheet '{sname}' row {r+1}", extraction_method="xlrd_reader", structured_hints=rd, confidence=0.88))
        full_text = "\n".join(lines)[:100_000]
        entities = _merge_entities(events, full_text)
        return ExtractionResult(
            file_identification=ident,
            status="Successfully analysed",
            extraction_method="xlrd_reader",
            extracted_text=full_text,
            events=events,
            entities=entities,
            metadata={"sheet_names": wb.sheet_names()},
            confidence=0.88,
            summary=f"Extracted {len(events)} rows from legacy XLS.",
            plain_summary=f"Legacy Excel (.xls): extracted {len(events)} rows and {len(entities)} identifiers.",
        )


class PPTXExtractor(BaseExtractor):
    name = "PPTXExtractor"
    supported_formats = {"pptx"}

    def extract(self, working_path: Path, ident: FileIdentificationResult, settings: RuntimeSettings) -> ExtractionResult:
        if _is_msoffice_encrypted(working_path):
            return ExtractionResult(file_identification=ident, status="Encrypted", extraction_method="msoffcrypto_check", errors=["PPTX presentation is encrypted."], summary="Encrypted PowerPoint.", plain_summary="Locked PowerPoint presentation.")
        try:
            prs = Presentation(str(working_path))
        except Exception as exc:
            return ExtractionResult(file_identification=ident, status="Corrupted", extraction_method="python_pptx_reader", errors=[f"Failed to open PPTX: {exc}"], summary="Corrupted PPTX.", plain_summary="Corrupted PowerPoint file.")

        slides_text: list[str] = []
        for idx, slide in enumerate(prs.slides, start=1):
            parts = [shape.text_frame.text.strip() for shape in slide.shapes if getattr(shape, "has_text_frame", False) and shape.text_frame.text.strip()]
            if slide.has_notes_slide and slide.notes_slide.notes_text_frame:
                notes = slide.notes_slide.notes_text_frame.text.strip()
                if notes:
                    parts.append(f"[Notes] {notes}")
            if parts:
                slides_text.append(f"--- Slide {idx} ---\n" + "\n".join(parts))

        full_text = "\n\n".join(slides_text)[:100_000]
        events = _extract_timestamped_lines_from_text(full_text, source_prefix="pptx", method="python_pptx_reader")
        entities = _merge_entities(events, full_text)
        has_content = bool(full_text.strip())
        return ExtractionResult(
            file_identification=ident,
            status="Successfully analysed" if has_content else "Partially analysed",
            extraction_method="python_pptx_reader",
            extracted_text=full_text,
            events=events,
            entities=entities,
            metadata={"slide_count": len(prs.slides)},
            warnings=[] if has_content else ["Presentation contains no readable slide text (may contain images only)."],
            confidence=0.9 if has_content else 0.5,
            summary=f"Extracted {len(prs.slides)} slides from PPTX.",
            plain_summary=(
                f"PowerPoint presentation ({len(prs.slides)} slides): extracted text and {len(entities)} identifiers."
                if has_content
                else f"PowerPoint presentation ({len(prs.slides)} slides) had no readable text."
            ),
        )


class RTFExtractor(BaseExtractor):
    name = "RTFExtractor"
    supported_formats = {"rtf"}

    def extract(self, working_path: Path, ident: FileIdentificationResult, settings: RuntimeSettings) -> ExtractionResult:
        raw_text, encoding, warnings = read_text_safely(working_path)
        try:
            plain = rtf_to_text(raw_text)
        except Exception as exc:
            return ExtractionResult(file_identification=ident, status="Corrupted", extraction_method="striprtf_parser", errors=[f"Malformed RTF: {exc}"], summary="Corrupted RTF document.", plain_summary="Corrupted RTF file.")
        events = _extract_timestamped_lines_from_text(plain, source_prefix="rtf", method="striprtf_parser")
        entities = _merge_entities(events, plain)
        return ExtractionResult(
            file_identification=ident,
            status="Successfully analysed",
            extraction_method="striprtf_parser",
            extracted_text=plain[:100_000],
            events=events,
            entities=entities,
            metadata={"encoding": encoding},
            warnings=warnings,
            confidence=0.88,
            summary=f"Extracted plain text ({len(plain)} chars) from RTF.",
            plain_summary=f"Rich Text document: read {len(events)} timestamped lines and {len(entities)} identifiers.",
        )
