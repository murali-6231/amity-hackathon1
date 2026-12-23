"""Generic fallback extractor and modular extractor registry for CASEWEAVE v2."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeoutError
import math
import re
from collections import Counter
from pathlib import Path

from ..config import RuntimeSettings
from ..core.file_identifier import FileIdentificationResult, identify_file
from ..intelligence.entity_extractor import extract_entities_from_text
from .archive_extractor import ArchiveExtractor
from .audio import AudioExtractor
from .base import BaseExtractor, ExtractionResult
from .documents import DOCXExtractor, LegacyDOCExtractor, PDFExtractor, PPTXExtractor, RTFExtractor, XLSExtractor, XLSXExtractor
from .email_extractor import EmailExtractor
from .images import ImageExtractor
from .specialized import PCAPExtractor, PlistExtractor
from .sqlite_extractor import SQLiteExtractor
from .system_artefacts import WindowsEvtxExtractor, WindowsLnkExtractor
from .text_structured import TextStructuredExtractor
from .video import VideoExtractor


def _shannon_entropy(sample: bytes) -> float:
    if not sample:
        return 0.0
    counts = Counter(sample)
    total = len(sample)
    return round(-sum((c / total) * math.log2(c / total) for c in counts.values()), 3)


class GenericMetadataExtractor(BaseExtractor):
    name = "GenericMetadataExtractor"
    supported_formats = {
        "empty", "unknown", "unknown_binary", "pe_executable", "elf_executable",
        "ole2", "ole2_encrypted", "zip_corrupted",
    }

    def extract(self, working_path: Path, ident: FileIdentificationResult, settings: RuntimeSettings) -> ExtractionResult:
        if ident.is_empty or ident.detected_format == "empty":
            return ExtractionResult(
                file_identification=ident,
                status="Partially analysed",
                extraction_method="generic_empty_inspector",
                metadata={"file_size": 0, "magic_signature": ident.magic_signature},
                warnings=["Uploaded file is 0 bytes (empty); original sealed and hashed safely."],
                confidence=1.0,
                summary="Empty file (0 bytes).",
                plain_summary="Empty file (0 bytes): preserved and hashed; no content to extract.",
            )
        if ident.detected_format == "ole2_encrypted":
            return ExtractionResult(
                file_identification=ident,
                status="Encrypted",
                extraction_method="generic_ole2_check",
                metadata={"magic_signature": ident.magic_signature},
                errors=["Password-encrypted container detected. CASEWEAVE does not bypass encryption."],
                summary="Encrypted container detected.",
                plain_summary="Encrypted file: password required. Preserved intact without decryption.",
            )
        if ident.detected_format == "zip_corrupted":
            return ExtractionResult(
                file_identification=ident,
                status="Corrupted",
                extraction_method="generic_zip_check",
                metadata={"magic_signature": ident.magic_signature},
                errors=["ZIP signature detected, but archive central directory is damaged."],
                summary="Corrupted ZIP container.",
                plain_summary="Corrupted ZIP file: structure could not be opened.",
            )

        size = working_path.stat().st_size if working_path.exists() else 0
        with working_path.open("rb") as fh:
            sample = fh.read(262_144)
        entropy = _shannon_entropy(sample)
        strings = [s.decode("ascii", errors="ignore") for s in re.findall(rb"[ -~]{6,120}", sample)[:120]]
        preview = "\n".join(strings)
        entities = extract_entities_from_text(preview)
        limitations = [
            f"Deep content extraction is unavailable for format '{ident.detected_format}'.",
            "Performed safe magic-byte identification, SHA-256 hashing, entropy check, and bounded printable ASCII inspection.",
        ]
        return ExtractionResult(
            file_identification=ident,
            status="Unsupported format",
            extraction_method="GenericMetadataExtractor",
            extracted_text=preview[:20_000],
            entities=entities,
            metadata={"file_size": size, "magic_signature": ident.magic_signature, "sample_entropy_bits": entropy, "ascii_strings_sampled": len(strings)},
            warnings=[f"Unsupported format ({ident.detected_format}). Original file safely hashed and stored."],
            limitations=limitations,
            confidence=0.35,
            summary=f"Unsupported format '{ident.detected_format}'; inspected safe metadata and {len(strings)} ASCII strings.",
            plain_summary=f"Unsupported binary format ({ident.detected_format}): file preserved and hashed, safe metadata inspected.",
        )


EXTRACTOR_CHAIN: list[BaseExtractor] = [
    PDFExtractor(),
    DOCXExtractor(),
    LegacyDOCExtractor(),
    XLSXExtractor(),
    XLSExtractor(),
    PPTXExtractor(),
    RTFExtractor(),
    PlistExtractor(),
    PCAPExtractor(),
    WindowsLnkExtractor(),
    WindowsEvtxExtractor(),
    TextStructuredExtractor(),
    ImageExtractor(),
    AudioExtractor(),
    VideoExtractor(),
    EmailExtractor(),
    ArchiveExtractor(),
    SQLiteExtractor(),
    GenericMetadataExtractor(),
]


def run_modular_extraction(working_path: Path, original_filename: str, settings: RuntimeSettings) -> ExtractionResult:
    ident = identify_file(working_path, original_filename=original_filename)
    base_timeout_s = max(5, int(settings.extraction_timeout_seconds))
    for extractor in EXTRACTOR_CHAIN:
        if extractor.can_handle(ident):
            timeout_s = base_timeout_s
            if isinstance(extractor, (VideoExtractor, AudioExtractor)):
                # Give video/audio extractors enough outer headroom for bounded internal FFmpeg + Whisper stages
                # so Whisper failures or timeouts never discard already-extracted video frames.
                whisper_budget_s = max(5, int(getattr(settings, "whisper_timeout_seconds", 120)))
                timeout_s = base_timeout_s + whisper_budget_s + (30 if isinstance(extractor, VideoExtractor) else 15)
            pre_existing_entries = set()
            parent_dir = working_path.parent
            if parent_dir.exists():
                try:
                    pre_existing_entries = {p.resolve() for p in parent_dir.iterdir()}
                except OSError:
                    pre_existing_entries = set()
            working_resolved = working_path.resolve()

            pool = ThreadPoolExecutor(max_workers=1)
            future = pool.submit(extractor.extract, working_path, ident, settings)
            try:
                result = future.result(timeout=timeout_s)
                pool.shutdown(wait=False)
                if ident.extension_mismatch and ident.mismatch_reason and ident.mismatch_reason not in result.warnings:
                    result.warnings.insert(0, ident.mismatch_reason)
                return result
            except FuturesTimeoutError:
                # Do not block on shutdown(wait=True) when a worker thread hangs (prevents stuck "Processing" state).
                future.cancel()
                pool.shutdown(wait=False, cancel_futures=True)
                removed_temps: list[str] = []
                skipped_temps: list[str] = []
                warnings_out = [ident.mismatch_reason] if ident.mismatch_reason else []
                if parent_dir.exists():
                    try:
                        import shutil

                        for entry in list(parent_dir.iterdir()):
                            entry_res = entry.resolve()
                            if entry_res == working_resolved or entry_res in pre_existing_entries:
                                continue
                            try:
                                if entry.is_dir():
                                    shutil.rmtree(entry)
                                else:
                                    entry.unlink()
                                removed_temps.append(entry.name)
                            except OSError as rm_exc:
                                skipped_temps.append(f"{entry.name} ({type(rm_exc).__name__})")
                    except OSError as list_exc:
                        warnings_out.append(f"Temporary artifact cleanup scan failed: {type(list_exc).__name__}")
                if skipped_temps:
                    warnings_out.append(
                        f"Timed-out temporary artifact(s) left in place (in use or locked): {', '.join(skipped_temps)}"
                    )
                return ExtractionResult(
                    file_identification=ident,
                    status="Processing failed",
                    extraction_method=extractor.name,
                    metadata={
                        "worker_termination_status": "not_terminated_in_process_thread",
                        "worker_may_still_be_running": True,
                        "timeout_seconds": timeout_s,
                        "timeout_cleanup_removed": removed_temps,
                        "timeout_cleanup_skipped": skipped_temps,
                    },
                    errors=[f"Extraction timed out after {timeout_s} seconds while reading this file."],
                    warnings=warnings_out,
                    limitations=[
                        "Original file remains safely preserved in the Evidence Vault.",
                        "The timed-out Python worker thread could not be forcibly terminated in-process and may remain active until it exits; process isolation is recommended for hard termination of native operations.",
                    ],
                    confidence=0.1,
                    summary=f"Extraction timed out in {extractor.name}.",
                    plain_summary=f"File processing exceeded the {timeout_s}s safety timeout; original preserved safely.",
                )
            except Exception as exc:
                pool.shutdown(wait=False)
                return ExtractionResult(
                    file_identification=ident,
                    status="Processing failed",
                    extraction_method=extractor.name,
                    errors=[f"Extractor {extractor.name} encountered an issue: {str(exc)[:240]}"],
                    warnings=[ident.mismatch_reason] if ident.mismatch_reason else [],
                    limitations=["Original file remains safely preserved in the Evidence Vault."],
                    confidence=0.1,
                    summary=f"Extraction halted safely in {extractor.name}.",
                    plain_summary=f"Could not extract contents due to unexpected file structure ({str(exc)[:80]}).",
                )
    fallback = GenericMetadataExtractor().extract(working_path, ident, settings)
    if ident.extension_mismatch and ident.mismatch_reason:
        fallback.warnings.insert(0, ident.mismatch_reason)
    return fallback
