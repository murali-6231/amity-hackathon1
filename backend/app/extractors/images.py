"""Image metadata, EXIF, GPS, and optional Tesseract OCR extractor for CASEWEAVE v2."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from typing import Any

import exifread
from PIL import ExifTags, Image

try:
    import pillow_heif

    pillow_heif.register_heif_opener()
    HEIF_AVAILABLE = True
except Exception:
    HEIF_AVAILABLE = False

from ..config import RuntimeSettings
from ..core.file_identifier import FileIdentificationResult
from .base import BaseExtractor, DirectLinkRecord, ExtractionResult
from .ocr_helper import run_local_ocr
from .text_structured import _make_event, _merge_entities


def _rational_to_float(val: Any) -> float | None:
    try:
        if hasattr(val, "num") and hasattr(val, "den"):
            return float(val.num) / float(val.den) if val.den else None
        if isinstance(val, tuple) and len(val) == 2:
            return float(val[0]) / float(val[1]) if val[1] else None
        return float(val)
    except Exception:
        return None


def _dms_to_decimal(values: list[Any], ref: str) -> float | None:
    if not values or len(values) < 3:
        return None
    d, m, s = _rational_to_float(values[0]), _rational_to_float(values[1]), _rational_to_float(values[2])
    if d is None or m is None or s is None:
        return None
    decimal = d + (m / 60.0) + (s / 3600.0)
    if str(ref).strip().upper() in {"S", "W"}:
        decimal = -abs(decimal)
    return round(decimal, 6)


class ImageExtractor(BaseExtractor):
    name = "ImageExtractor"
    supported_formats = {"jpeg", "jpg", "png", "webp", "tiff", "bmp", "heic", "gif"}

    def extract(self, working_path: Path, ident: FileIdentificationResult, settings: RuntimeSettings) -> ExtractionResult:
        if ident.detected_format == "heic" and not HEIF_AVAILABLE:
            return ExtractionResult(
                file_identification=ident,
                status="Partially analysed",
                extraction_method="image_heif_unavailable",
                limitations=["HEIC decoder (pillow-heif) is unavailable in this installation."],
                confidence=0.3,
                summary="HEIC container detected; pixel/EXIF decoder unavailable.",
                plain_summary="Apple HEIC photo identified, but decoder is missing.",
            )

        warnings: list[str] = []
        limitations: list[str] = []
        meta: dict[str, Any] = {}
        text_chunks: list[str] = []

        try:
            with Image.open(str(working_path)) as vimg:
                vimg.verify()
            with Image.open(str(working_path)) as img:
                meta["width"], meta["height"], meta["mode"] = img.width, img.height, img.mode
                meta["pillow_format"] = img.format
                for k, v in (img.info or {}).items():
                    if k not in {"icc_profile", "exif"} and isinstance(v, (str, int, float)):
                        meta[f"info_{k}"] = str(v)[:300]
                        text_chunks.append(f"{k}: {v}")
                exif_obj = img.getexif()
                if exif_obj:
                    for tid, val in exif_obj.items():
                        if not isinstance(val, bytes):
                            meta[f"exif_{ExifTags.TAGS.get(tid, f'Tag_{tid}')}"] = str(val)[:200]
                    try:
                        for tid, tval in exif_obj.get_ifd(0x8769).items():
                            if not isinstance(tval, bytes):
                                meta[f"exif_{ExifTags.TAGS.get(tid, f'Exif_{tid}')}"] = str(tval)[:200]
                    except Exception:
                        pass
                    try:
                        gps_ifd = exif_obj.get_ifd(0x8825)
                        if gps_ifd:
                            gp = {ExifTags.GPSTAGS.get(k, str(k)): v for k, v in gps_ifd.items()}
                            lat = _dms_to_decimal(list(gp.get("GPSLatitude", [])), str(gp.get("GPSLatitudeRef", "N")))
                            lon = _dms_to_decimal(list(gp.get("GPSLongitude", [])), str(gp.get("GPSLongitudeRef", "E")))
                            if lat is not None and lon is not None:
                                meta["gps_latitude"], meta["gps_longitude"] = lat, lon
                    except Exception:
                        pass
        except Exception as exc:
            return ExtractionResult(
                file_identification=ident,
                status="Corrupted",
                extraction_method="pillow_image_reader",
                errors=[f"Image appears corrupted or unreadable: {exc}"],
                confidence=0.15,
                summary="Corrupted image file.",
                plain_summary="Damaged image file could not be opened.",
            )

        try:
            with working_path.open("rb") as fh:
                tags = exifread.process_file(fh, details=False)
            for tk, tv in tags.items():
                if tk not in {"JPEGThumbnail", "TIFFThumbnail"} and any(k in tk for k in ("DateTime", "Make", "Model", "Software", "GPS", "Artist", "Copyright")):
                    meta[f"tag_{tk.replace(' ', '_')}"] = str(tv)[:200]
            if "gps_latitude" not in meta and "GPS GPSLatitude" in tags and "GPS GPSLongitude" in tags:
                lat = _dms_to_decimal(tags["GPS GPSLatitude"].values, str(tags.get("GPS GPSLatitudeRef", "N")))
                lon = _dms_to_decimal(tags["GPS GPSLongitude"].values, str(tags.get("GPS GPSLongitudeRef", "E")))
                if lat is not None and lon is not None:
                    meta["gps_latitude"], meta["gps_longitude"] = lat, lon
        except Exception:
            pass

        # Local offline OCR (Tesseract if installed, else RapidOCR ONNX)
        ocr_text = ""
        ocr_res = run_local_ocr(working_path, timeout_seconds=min(25, settings.extraction_timeout_seconds))
        if ocr_res.available:
            meta["ocr_engine"] = ocr_res.engine
            if ocr_res.text.strip():
                ocr_text = ocr_res.text.strip()
                text_chunks.append(f"[OCR Text ({ocr_res.engine})]\n{ocr_text}")
                meta["ocr_extracted_chars"] = len(ocr_text)
                meta["ocr_line_count"] = ocr_res.line_count
                if ocr_res.confidence is not None:
                    meta["ocr_confidence"] = ocr_res.confidence
            elif ocr_res.note:
                meta["ocr_note"] = ocr_res.note
        else:
            limitations.append("No local OCR engine (Tesseract or RapidOCR) is installed; visual text inside pixels was not scanned.")

        ts_original = meta.get("exif_DateTimeOriginal") or meta.get("tag_EXIF_DateTimeOriginal") or meta.get("exif_DateTimeDigitized") or meta.get("exif_DateTime") or meta.get("tag_Image_DateTime")
        camera_str = f"{meta.get('exif_Make') or meta.get('tag_Image_Make') or ''} {meta.get('exif_Model') or meta.get('tag_Image_Model') or ''}".strip()
        lat_val, lon_val = meta.get("gps_latitude"), meta.get("gps_longitude")
        loc_str = f"{lat_val:.5f}, {lon_val:.5f}" if isinstance(lat_val, float) and isinstance(lon_val, float) else None

        if not ts_original:
            warnings.append("Image contains no EXIF capture timestamp (may be stripped or screenshot).")
        if not camera_str and ident.detected_format in {"jpeg", "heic", "tiff"}:
            warnings.append("Camera Make/Model EXIF tags are absent.")

        desc_parts = [f"Photo {meta.get('width')}x{meta.get('height')} ({ident.detected_format.upper()})"]
        if camera_str:
            desc_parts.append(f"Camera: {camera_str}")
        if loc_str:
            desc_parts.append(f"GPS: {loc_str}")
        if ocr_text:
            desc_parts.append(f"OCR: {ocr_text[:120]}")

        links: list[DirectLinkRecord] = []
        if camera_str and loc_str:
            links.append(DirectLinkRecord("device_id", camera_str, "CAPTURED_AT", "location", loc_str, "EXIF camera & GPS"))

        hints = {k: v for k, v in (("device_id", camera_str), ("location", loc_str or "")) if v}
        events = [
            _make_event(
                ts_original,
                event_type="image_capture",
                description=" | ".join(desc_parts),
                source_location="EXIF Image Header",
                extraction_method="pillow_exifread_extractor",
                structured_hints=hints,
                location=loc_str,
                latitude=lat_val if isinstance(lat_val, float) else None,
                longitude=lon_val if isinstance(lon_val, float) else None,
                confidence=0.92 if ts_original else 0.72,
                direct_links=links,
            )
        ]

        summary_text = "\n".join([f"{k}: {v}" for k, v in meta.items()] + text_chunks)
        entities = _merge_entities(events, summary_text)
        has_ocr = bool(ocr_text.strip())
        status = "Successfully analysed" if has_ocr else "Partially analysed"
        ocr_label = (
            f", OCR text extracted via {meta.get('ocr_engine')}"
            + (f" ({round(float(meta['ocr_confidence']) * 100)}% conf)" if meta.get("ocr_confidence") is not None else "")
            if has_ocr
            else (" (OCR ran; no readable text in image)" if ocr_res.available else " (metadata only; OCR unavailable)")
        )
        plain = f"Photo ({meta.get('width')}x{meta.get('height')}): " + (
            f"captured {ts_original}" if ts_original else "no camera timestamp found"
        ) + (f", GPS {loc_str}" if loc_str else "") + ocr_label
        return ExtractionResult(
            file_identification=ident,
            status=status,
            extraction_method="pillow_exifread_extractor",
            extracted_text=summary_text[:40_000],
            events=events,
            entities=entities,
            metadata=meta,
            warnings=warnings,
            limitations=limitations,
            confidence=0.9 if has_ocr else (0.78 if ts_original or loc_str else 0.6),
            summary=f"Extracted image metadata ({meta.get('width')}x{meta.get('height')}, EXIF={ts_original or 'None'}, GPS={loc_str or 'None'}).",
            plain_summary=plain,
        )
