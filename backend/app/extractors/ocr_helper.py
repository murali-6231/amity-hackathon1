"""Shared local offline OCR helper supporting Tesseract OCR and RapidOCR (ONNX)."""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from ..config import resolve_tool_binary


@dataclass
class OCRResult:
    available: bool
    engine: str | None
    text: str
    confidence: float | None = None
    line_count: int = 0
    note: str = ""


@lru_cache(maxsize=1)
def _get_rapidocr_engine():
    try:
        from rapidocr_onnxruntime import RapidOCR  # type: ignore

        return RapidOCR()
    except Exception:
        return None


def is_ocr_available() -> tuple[bool, str | None]:
    if resolve_tool_binary("tesseract"):
        return True, "tesseract"
    if _get_rapidocr_engine() is not None:
        return True, "rapidocr_onnxruntime"
    return False, None


def run_local_ocr(image_path: Path, *, timeout_seconds: int = 20) -> OCRResult:
    """Run local offline OCR on an image file without modifying the input file."""
    if not image_path.exists() or not image_path.is_file() or image_path.stat().st_size == 0:
        return OCRResult(
            available=True,
            engine=None,
            text="",
            confidence=None,
            line_count=0,
            note="OCR skipped: image file is missing or empty (0 bytes).",
        )
    tess_bin = resolve_tool_binary("tesseract")
    if tess_bin:
        try:
            proc = subprocess.run(
                [tess_bin, str(image_path), "stdout", "--psm", "6"],
                capture_output=True,
                text=True,
                timeout=timeout_seconds,
                check=False,
            )
            if proc.returncode == 0:
                txt = proc.stdout.strip()
                lines = [ln for ln in txt.splitlines() if ln.strip()]
                return OCRResult(
                    available=True,
                    engine="tesseract",
                    text=txt,
                    confidence=None,
                    line_count=len(lines),
                )
        except Exception as exc:
            tess_err = str(exc)
        else:
            tess_err = ""
    else:
        tess_err = "Tesseract binary not installed."

    rapid = _get_rapidocr_engine()
    if rapid is not None:
        try:
            res, _elapse = rapid(str(image_path))
            if not res:
                return OCRResult(
                    available=True,
                    engine="rapidocr_onnxruntime",
                    text="",
                    confidence=None,
                    line_count=0,
                    note="OCR ran cleanly; no readable text detected in image.",
                )
            lines: list[str] = []
            scores: list[float] = []
            for item in res:
                # RapidOCR returns [box, text, score]
                if isinstance(item, (list, tuple)) and len(item) >= 3:
                    txt = str(item[1]).strip()
                    if txt:
                        lines.append(txt)
                        try:
                            scores.append(float(item[2]))
                        except Exception:
                            pass
            mean_conf = round(sum(scores) / len(scores), 4) if scores else None
            return OCRResult(
                available=True,
                engine="rapidocr_onnxruntime",
                text="\n".join(lines),
                confidence=mean_conf,
                line_count=len(lines),
            )
        except Exception as exc:
            return OCRResult(
                available=True,
                engine="rapidocr_onnxruntime",
                text="",
                confidence=None,
                line_count=0,
                note=f"RapidOCR error: {exc}",
            )

    return OCRResult(
        available=False,
        engine=None,
        text="",
        confidence=None,
        line_count=0,
        note=f"No local OCR engine available ({tess_err}).",
    )
