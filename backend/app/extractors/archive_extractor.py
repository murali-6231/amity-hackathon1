"""Archive extractors (ZIP, TAR, GZ, 7Z, RAR) with nested recursion & strict security guards."""

from __future__ import annotations

import gzip
import re
import shutil
import stat
import subprocess
import tarfile
import zipfile
from datetime import datetime
from pathlib import Path

from ..config import RuntimeSettings, resolve_tool_binary
from ..core.errors import ArchiveSecurityError
from ..core.file_identifier import FileIdentificationResult, identify_file
from ..core.security import check_archive_limits, ensure_safe_child_path
from .audio import AudioExtractor
from .base import BaseExtractor, ExtractedEventRecord, ExtractionResult
from .documents import DOCXExtractor, LegacyDOCExtractor, PDFExtractor, PPTXExtractor, RTFExtractor, XLSExtractor, XLSXExtractor
from .email_extractor import EmailExtractor
from .images import ImageExtractor
from .specialized import PCAPExtractor, PlistExtractor
from .sqlite_extractor import SQLiteExtractor
from .system_artefacts import WindowsEvtxExtractor, WindowsLnkExtractor
from .text_structured import TextStructuredExtractor, _make_event, _merge_entities, read_text_safely
from .video import VideoExtractor


class ArchiveExtractor(BaseExtractor):
    name = "ArchiveExtractor"
    supported_formats = {"zip", "tar", "gz", "7z", "rar"}

    def extract(self, working_path: Path, ident: FileIdentificationResult, settings: RuntimeSettings) -> ExtractionResult:
        return self._extract_with_depth(working_path, ident, settings, depth=0)

    def _extract_with_depth(
        self, working_path: Path, ident: FileIdentificationResult, settings: RuntimeSettings, depth: int
    ) -> ExtractionResult:
        if depth > settings.archive_max_depth:
            return ExtractionResult(
                file_identification=ident,
                status="Partially analysed",
                extraction_method="archive_depth_guard",
                warnings=[f"Nested archive recursion stopped cleanly at configured max depth {settings.archive_max_depth}."],
                limitations=[f"Files nested deeper than {settings.archive_max_depth} levels were not unpacked."],
                summary="Nested archive limit reached.",
                plain_summary="Nested archive depth cap reached safely.",
            )

        extract_dir = working_path.parent / f"extracted_d{depth}_{working_path.stem[:20]}"
        extract_dir.mkdir(parents=True, exist_ok=True)
        fmt = ident.detected_format
        if fmt == "zip":
            return self._extract_zip(working_path, extract_dir, ident, settings, depth)
        if fmt == "tar":
            return self._extract_tar(working_path, extract_dir, ident, settings, depth)
        if fmt == "gz":
            return self._extract_gzip(working_path, extract_dir, ident, settings, depth)
        return self._extract_bsdtar_or_external(working_path, extract_dir, ident, settings, depth)

    def _inspect_extracted_children(
        self,
        extracted_files: list[tuple[str, Path]],
        settings: RuntimeSettings,
        depth: int,
    ) -> tuple[list[ExtractedEventRecord], list[str], list[str]]:
        events: list[ExtractedEventRecord] = []
        snippets: list[str] = []
        warnings: list[str] = []

        inner_extractors: list[BaseExtractor] = [
            TextStructuredExtractor(),
            PDFExtractor(),
            DOCXExtractor(),
            LegacyDOCExtractor(),
            XLSXExtractor(),
            XLSExtractor(),
            PPTXExtractor(),
            RTFExtractor(),
            ImageExtractor(),
            AudioExtractor(),
            VideoExtractor(),
            EmailExtractor(),
            SQLiteExtractor(),
            PlistExtractor(),
            PCAPExtractor(),
            WindowsLnkExtractor(),
            WindowsEvtxExtractor(),
        ]

        cap = min(80, max(50, int(settings.archive_max_files)))
        for member_name, child_path in extracted_files[:cap]:
            try:
                if not child_path.exists() or not child_path.is_file():
                    continue
                if child_path.stat().st_size > 15 * 1024 * 1024:
                    warnings.append(f"Skipped large archive entry '{member_name}' (>15 MB inner cap).")
                    continue
                child_ident = identify_file(child_path, original_filename=member_name)
                if child_ident.detected_format in {"zip", "tar", "gz", "7z", "rar"}:
                    res = self._extract_with_depth(child_path, child_ident, settings, depth + 1)
                else:
                    handler = next((ex for ex in inner_extractors if ex.can_handle(child_ident)), None)
                    if handler is None:
                        continue
                    res = handler.extract(child_path, child_ident, settings)
                for ev in res.events[:150]:
                    ev.source_location = f"archive:{member_name} ({ev.source_location})"
                    events.append(ev)
                if res.extracted_text:
                    snippets.append(f"=== {member_name} ({child_ident.detected_format}) ===\n{res.extracted_text[:4000]}")
                warnings.extend(res.warnings[:5])
            except Exception as exc:
                warnings.append(f"Archive entry '{member_name}' could not be decoded: {exc}")
        return events, snippets, warnings

    def _extract_bsdtar_or_external(
        self, working_path: Path, extract_dir: Path, ident: FileIdentificationResult, settings: RuntimeSettings, depth: int
    ) -> ExtractionResult:
        fmt = ident.detected_format
        size = working_path.stat().st_size if working_path.exists() else 0
        if size < 32:
            return ExtractionResult(
                file_identification=ident,
                status="Unsupported format",
                extraction_method=f"{fmt}_magic_check",
                warnings=[f"{fmt.upper()} header detected ({size} bytes), but archive payload is stub/incomplete."],
                limitations=[f"Cannot extract incomplete or unsupported {fmt.upper()} container; original preserved and hashed."],
                confidence=0.35,
                summary=f"Unsupported or stub {fmt.upper()} container.",
                plain_summary=f"Unsupported {fmt.upper()} file ({size} bytes): original preserved safely.",
            )

        tar_bin = resolve_tool_binary("bsdtar") or resolve_tool_binary("tar")
        if not tar_bin:
            return ExtractionResult(
                file_identification=ident,
                status="Unsupported format",
                extraction_method=f"{fmt}_header_inspector",
                limitations=[f"Local archive extractor for {fmt.upper()} is unavailable on this host."],
                confidence=0.35,
                summary=f"{fmt.upper()} extraction unavailable on host.",
                plain_summary=f"Unsupported archive ({fmt.upper()}): original preserved safely.",
            )

        # Step 1: Pre-flight inspect archive listing BEFORE extracting any files
        try:
            list_proc = subprocess.run(
                [tar_bin, "-tvf", str(working_path)],
                capture_output=True,
                text=True,
                timeout=min(20, settings.extraction_timeout_seconds),
                check=False,
            )
            stderr_low = (list_proc.stderr or "").lower()
            if "passphrase" in stderr_low or "password" in stderr_low or "encrypted" in stderr_low:
                return ExtractionResult(
                    file_identification=ident,
                    status="Encrypted",
                    extraction_method=f"bsdtar_{fmt}_encryption_check",
                    errors=[f"Password-protected {fmt.upper()} archive detected. CASEWEAVE does not bypass encryption."],
                    confidence=1.0,
                    summary=f"Encrypted {fmt.upper()} archive.",
                    plain_summary=f"Locked {fmt.upper()} archive: password required.",
                )
            if list_proc.returncode != 0:
                return ExtractionResult(
                    file_identification=ident,
                    status="Unsupported format",
                    extraction_method=f"bsdtar_{fmt}_list",
                    warnings=[f"{fmt.upper()} archive could not be unpacked by host extractor ({(list_proc.stderr or '').strip()[:140]})."],
                    limitations=[f"Complex or proprietary {fmt.upper()} compression requires an external extractor binary."],
                    confidence=0.35,
                    summary=f"Unsupported {fmt.upper()} variant.",
                    plain_summary=f"Unsupported {fmt.upper()} compression or incomplete archive: preserved safely.",
                )

            entries: list[dict] = []
            total_uncomp = 0
            file_count = 0
            for raw_ln in (list_proc.stdout or "").splitlines():
                ln = raw_ln.strip()
                if not ln:
                    continue
                # bsdtar -tvf format: perms links user group size date time/year name
                m = re.match(r"^([drwxstlpbc-]+)\s+\d+\s+\S+\s+\S+\s+(\d+)\s+\S+\s+\S+\s+\S+\s+(.+)$", ln)
                if not m:
                    continue
                perms, sz_str, member = m.groups()
                if perms.startswith("l"):
                    raise ArchiveSecurityError(f"Blocked symlink inside {fmt.upper()} archive: {member}")
                ensure_safe_child_path(extract_dir, member)
                is_dir = perms.startswith("d")
                sz_val = int(sz_str)
                if not is_dir:
                    file_count += 1
                    total_uncomp += sz_val
                entries.append({"name": member, "size": sz_val, "is_dir": is_dir})

            check_archive_limits(
                file_count,
                total_uncomp,
                max(1, size),
                settings.archive_max_files,
                settings.archive_max_uncompressed_bytes,
                settings.archive_max_compression_ratio,
            )

            # Step 2: Safe sandboxed extraction after security validation passed
            ext_proc = subprocess.run(
                [tar_bin, "-xf", str(working_path), "-C", str(extract_dir)],
                capture_output=True,
                text=True,
                timeout=min(30, settings.extraction_timeout_seconds),
                check=False,
            )
            if ext_proc.returncode != 0:
                err_txt = (ext_proc.stderr or "").lower()
                if "passphrase" in err_txt or "password" in err_txt or "encrypted" in err_txt:
                    return ExtractionResult(
                        file_identification=ident,
                        status="Encrypted",
                        extraction_method=f"bsdtar_{fmt}_encryption_check",
                        errors=[f"Password-protected {fmt.upper()} archive detected."],
                        summary=f"Encrypted {fmt.upper()} archive.",
                        plain_summary=f"Locked {fmt.upper()} archive.",
                    )
                return ExtractionResult(
                    file_identification=ident,
                    status="Unsupported format" if fmt == "rar" else "Corrupted",
                    extraction_method=f"bsdtar_{fmt}_extractor",
                    errors=[f"{fmt.upper()} extraction halted safely: {(ext_proc.stderr or '').strip()[:200]}"],
                    summary=f"{fmt.upper()} extraction failed.",
                    plain_summary=f"Could not decompress {fmt.upper()} archive safely.",
                )

            extracted_files = [
                (p.relative_to(extract_dir).as_posix(), p)
                for p in sorted(extract_dir.rglob("*"))
                if p.is_file() and not p.is_symlink()
            ]
        except ArchiveSecurityError as exc:
            return ExtractionResult(
                file_identification=ident,
                status="Processing failed",
                extraction_method=f"{fmt}_security_gate",
                errors=[str(exc)],
                limitations=["Blocked automatically by path-traversal or zip-bomb security guardrails."],
                summary=f"Unsafe {fmt.upper()} archive blocked: {exc}",
                plain_summary=f"Unsafe {fmt.upper()} archive blocked: {exc}",
            )
        except Exception as exc:
            return ExtractionResult(
                file_identification=ident,
                status="Unsupported format",
                extraction_method=f"{fmt}_fallback",
                warnings=[str(exc)[:200]],
                summary=f"{fmt.upper()} inspection note.",
                plain_summary=f"{fmt.upper()} file preserved safely.",
            )

        events, snippets, child_w = self._inspect_extracted_children(extracted_files, settings, depth)
        inv_text = "\n".join(f"{it['name']} | {it['size']} bytes | is_dir={it['is_dir']}" for it in entries[:300])
        full_text = f"{fmt.upper()} Inventory ({len(entries)} entries):\n{inv_text}\n\n" + "\n\n".join(snippets)
        entities = _merge_entities(events, full_text)
        return ExtractionResult(
            file_identification=ident,
            status="Partially analysed" if child_w else "Successfully analysed",
            extraction_method=f"bsdtar_{fmt}_sandboxed_extractor",
            extracted_text=full_text[:120_000],
            events=events,
            entities=entities,
            metadata={"entry_count": len(entries), "entries": entries[:100]},
            warnings=child_w,
            confidence=0.86,
            summary=f"Inspected {fmt.upper()} ({len(extracted_files)} files, {len(events)} inner events).",
            plain_summary=f"{fmt.upper()} archive containing {len(extracted_files)} file(s): extracted {len(events)} events and {len(entities)} identifiers.",
        )

    def _extract_zip(
        self, working_path: Path, extract_dir: Path, ident: FileIdentificationResult, settings: RuntimeSettings, depth: int
    ) -> ExtractionResult:
        try:
            with zipfile.ZipFile(working_path, "r") as zf:
                infos = zf.infolist()
                file_infos = [i for i in infos if not i.is_dir()]
                check_archive_limits(
                    len(file_infos),
                    sum(max(0, i.file_size) for i in file_infos),
                    sum(max(1, i.compress_size) for i in file_infos),
                    settings.archive_max_files,
                    settings.archive_max_uncompressed_bytes,
                    settings.archive_max_compression_ratio,
                )
                encrypted_entries: list[str] = []
                symlink_entries: list[str] = []
                extracted_files: list[tuple[str, Path]] = []
                inventory: list[dict] = []

                for info in infos:
                    target = ensure_safe_child_path(extract_dir, info.filename)
                    ts_str = datetime(*info.date_time).isoformat() if info.date_time else None
                    is_enc = bool(info.flag_bits & 0x1)
                    posix_mode = (info.external_attr >> 16) & 0o170000
                    is_symlink = stat.S_ISLNK(posix_mode)
                    inventory.append({
                        "name": info.filename,
                        "size": info.file_size,
                        "modified": ts_str,
                        "encrypted": is_enc,
                        "is_dir": info.is_dir(),
                        "is_symlink": is_symlink,
                    })
                    if is_symlink:
                        symlink_entries.append(info.filename)
                        continue
                    if info.is_dir():
                        target.mkdir(parents=True, exist_ok=True)
                        continue
                    if is_enc:
                        encrypted_entries.append(info.filename)
                        continue
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with zf.open(info, "r") as src, target.open("wb") as dst:
                        shutil.copyfileobj(src, dst, length=65536)
                    extracted_files.append((info.filename, target))
        except ArchiveSecurityError as exc:
            return ExtractionResult(
                file_identification=ident,
                status="Processing failed",
                extraction_method="zip_security_gate",
                errors=[str(exc)],
                limitations=["Blocked automatically by path-traversal or zip-bomb security guardrails."],
                summary=f"Archive blocked safely: {exc}",
                plain_summary=f"Unsafe archive blocked: {exc}",
            )
        except zipfile.BadZipFile as exc:
            return ExtractionResult(file_identification=ident, status="Corrupted", extraction_method="zipfile_reader", errors=[f"Corrupted ZIP archive: {exc}"], summary="Corrupted ZIP archive.", plain_summary="Damaged ZIP archive.")

        warnings: list[str] = []
        if symlink_entries:
            warnings.append(f"{len(symlink_entries)} symlink entry/entries skipped for safety: {', '.join(symlink_entries[:5])}")
        if encrypted_entries:
            warnings.append(f"{len(encrypted_entries)} password-protected entry/entries skipped without cracking: {', '.join(encrypted_entries[:5])}")

        events, snippets, child_w = self._inspect_extracted_children(extracted_files, settings, depth)
        warnings.extend(child_w)
        inv_text = "\n".join(f"{it['name']} | {it['size']} bytes | modified={it['modified']} | encrypted={it['encrypted']}" for it in inventory[:300])
        full_text = f"ZIP Inventory ({len(inventory)} entries):\n{inv_text}\n\n" + "\n\n".join(snippets)
        entities = _merge_entities(events, full_text)

        status = "Encrypted" if (encrypted_entries and not extracted_files) else ("Partially analysed" if (encrypted_entries or warnings) else "Successfully analysed")
        return ExtractionResult(
            file_identification=ident,
            status=status,
            extraction_method="zipfile_sandboxed_extractor",
            extracted_text=full_text[:120_000],
            events=events,
            entities=entities,
            metadata={"entry_count": len(inventory), "encrypted_count": len(encrypted_entries), "entries": inventory[:100]},
            warnings=warnings,
            confidence=0.88 if not encrypted_entries else 0.65,
            summary=f"Inspected ZIP ({len(file_infos)} files, {len(events)} inner events).",
            plain_summary=f"ZIP archive containing {len(file_infos)} files: extracted {len(events)} events and {len(entities)} identifiers.",
        )

    def _extract_tar(
        self, working_path: Path, extract_dir: Path, ident: FileIdentificationResult, settings: RuntimeSettings, depth: int
    ) -> ExtractionResult:
        try:
            with tarfile.open(working_path, "r:*") as tf:
                members = tf.getmembers()
                file_members = [m for m in members if m.isfile()]
                check_archive_limits(
                    len(file_members),
                    sum(max(0, m.size) for m in file_members),
                    max(1, working_path.stat().st_size),
                    settings.archive_max_files,
                    settings.archive_max_uncompressed_bytes,
                    settings.archive_max_compression_ratio,
                )
                extracted_files, inventory, warnings = [], [], []
                for m in members:
                    if m.issym() or m.islnk():
                        warnings.append(f"Skipped symbolic/hard link inside TAR for safety: {m.name}")
                        continue
                    target = ensure_safe_child_path(extract_dir, m.name)
                    mtime_iso = datetime.fromtimestamp(m.mtime).isoformat() if m.mtime else None
                    inventory.append({"name": m.name, "size": m.size, "modified": mtime_iso, "is_dir": m.isdir()})
                    if m.isdir():
                        target.mkdir(parents=True, exist_ok=True)
                    elif m.isfile():
                        target.parent.mkdir(parents=True, exist_ok=True)
                        src = tf.extractfile(m)
                        if src is not None:
                            with src, target.open("wb") as dst:
                                shutil.copyfileobj(src, dst, length=65536)
                            extracted_files.append((m.name, target))
        except ArchiveSecurityError as exc:
            return ExtractionResult(file_identification=ident, status="Processing failed", extraction_method="tar_security_gate", errors=[str(exc)], summary=f"TAR blocked: {exc}", plain_summary=f"Unsafe TAR archive blocked: {exc}")
        except Exception as exc:
            return ExtractionResult(file_identification=ident, status="Corrupted", extraction_method="tarfile_reader", errors=[f"Failed to read TAR: {exc}"], summary="Corrupted TAR.", plain_summary="Damaged TAR archive.")

        events, snippets, child_w = self._inspect_extracted_children(extracted_files, settings, depth)
        warnings.extend(child_w)
        inv_text = "\n".join(f"{it['name']} | {it['size']} bytes | modified={it['modified']}" for it in inventory[:300])
        full_text = f"TAR Inventory ({len(inventory)} entries):\n{inv_text}\n\n" + "\n\n".join(snippets)
        entities = _merge_entities(events, full_text)
        return ExtractionResult(
            file_identification=ident,
            status="Successfully analysed",
            extraction_method="tarfile_sandboxed_extractor",
            extracted_text=full_text[:120_000],
            events=events,
            entities=entities,
            metadata={"entry_count": len(inventory), "entries": inventory[:100]},
            warnings=warnings,
            confidence=0.88,
            summary=f"Inspected TAR ({len(extracted_files)} files, {len(events)} inner events).",
            plain_summary=f"TAR archive ({len(extracted_files)} file(s)): extracted {len(events)} events and {len(entities)} identifiers.",
        )

    def _extract_gzip(
        self, working_path: Path, extract_dir: Path, ident: FileIdentificationResult, settings: RuntimeSettings, depth: int
    ) -> ExtractionResult:
        out_path = extract_dir / "decompressed_payload"
        limit = settings.archive_max_uncompressed_bytes
        written = 0
        try:
            with gzip.open(working_path, "rb") as src, out_path.open("wb") as dst:
                while True:
                    chunk = src.read(65536)
                    if not chunk:
                        break
                    written += len(chunk)
                    if written > limit:
                        return ExtractionResult(file_identification=ident, status="Processing failed", extraction_method="gzip_security_gate", errors=["GZIP stream exceeds decompression size limit."], summary="GZIP blocked by size cap.", plain_summary="GZIP archive blocked by decompression size limit.")
                    dst.write(chunk)
        except Exception as exc:
            return ExtractionResult(file_identification=ident, status="Corrupted", extraction_method="gzip_reader", errors=[f"Corrupted GZIP stream: {exc}"], summary="Corrupted GZIP.", plain_summary="Damaged GZIP file.")

        child_ident = identify_file(out_path, original_filename=working_path.stem)
        if child_ident.detected_format in {"zip", "tar", "gz", "7z", "rar"}:
            return self._extract_with_depth(out_path, child_ident, settings, depth + 1)
        if child_ident.detected_format in {"txt", "csv", "tsv", "json", "xml", "html", "yaml", "log", "markdown", "vcf", "ics", "eml"}:
            res = TextStructuredExtractor().extract(out_path, child_ident, settings)
            res.file_identification = ident
            res.extraction_method = f"gzip+{res.extraction_method}"
            res.metadata["inner_format"] = child_ident.detected_format
            return res

        text_preview, _, _ = read_text_safely(out_path, max_bytes=65536)
        return ExtractionResult(
            file_identification=ident,
            status="Partially analysed",
            extraction_method="gzip_stream_inspector",
            extracted_text=text_preview[:20_000],
            events=[_make_event(None, event_type="archive_payload", description=f"Decompressed GZIP payload ({written} bytes, inner format: {child_ident.detected_format})", source_location="gzip:payload", extraction_method="gzip_stream_inspector", confidence=0.7)],
            metadata={"decompressed_bytes": written, "inner_format": child_ident.detected_format},
            confidence=0.75,
            summary=f"Decompressed GZIP ({written} bytes, inner: {child_ident.detected_format}).",
            plain_summary=f"GZIP file decompressed ({written:,} bytes); contains {child_ident.detected_format}.",
        )
