"""Isolated Evidence Vault and working-copy custody manager for CASEWEAVE v2."""

from __future__ import annotations

import hashlib
import os
import shutil
import stat
from datetime import datetime, timezone
from pathlib import Path
from typing import BinaryIO

from fastapi import UploadFile

from ..config import TEMP_DIR, VAULT_DIR, WORKING_DIR, ensure_directories
from .errors import ResourceLimitError, VaultIntegrityError
from .security import sanitize_filename


CHUNK_SIZE = 1024 * 1024


def compute_sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(CHUNK_SIZE)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def _mark_readonly(path: Path) -> None:
    try:
        current = path.stat().st_mode
        os.chmod(path, current & ~stat.S_IWUSR & ~stat.S_IWGRP & ~stat.S_IWOTH)
    except Exception:
        pass


def _make_writable_for_cleanup(path: Path) -> None:
    try:
        os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
    except Exception:
        pass


class EvidenceVault:
    @staticmethod
    async def ingest_upload_stream(
        upload_file: UploadFile,
        *,
        case_id: str,
        evidence_id: str,
        max_upload_bytes: int,
    ) -> dict[str, object]:
        ensure_directories()
        safe_name, rel_path = sanitize_filename(upload_file.filename)
        temp_path = TEMP_DIR / f"{evidence_id}_{safe_name}.part"
        vault_case_dir = VAULT_DIR / case_id
        working_case_dir = WORKING_DIR / case_id / evidence_id
        vault_case_dir.mkdir(parents=True, exist_ok=True)
        working_case_dir.mkdir(parents=True, exist_ok=True)

        vault_path = vault_case_dir / f"{evidence_id}_{safe_name}"
        working_path = working_case_dir / safe_name

        digest = hashlib.sha256()
        total_bytes = 0

        try:
            with temp_path.open("wb") as out:
                while True:
                    chunk = await upload_file.read(CHUNK_SIZE)
                    if not chunk:
                        break
                    total_bytes += len(chunk)
                    if total_bytes > max_upload_bytes:
                        limit_mb = round(max_upload_bytes / (1024 * 1024), 1)
                        raise ResourceLimitError(
                            f"File '{safe_name}' exceeds configured upload limit ({limit_mb} MB)."
                        )
                    digest.update(chunk)
                    out.write(chunk)

            sha256_hex = digest.hexdigest()
            shutil.move(str(temp_path), str(vault_path))
            shutil.copy2(str(vault_path), str(working_path))
            _mark_readonly(vault_path)
            return {
                "safe_filename": safe_name,
                "original_relative_path": rel_path,
                "stored_vault_path": str(vault_path),
                "working_copy_path": str(working_path),
                "file_size": total_bytes,
                "sha256_hash": sha256_hex,
            }
        except Exception:
            if temp_path.exists():
                temp_path.unlink(missing_ok=True)
            raise

    @staticmethod
    def ingest_local_stream(
        stream: BinaryIO,
        *,
        filename: str,
        case_id: str,
        evidence_id: str,
        max_upload_bytes: int,
    ) -> dict[str, object]:
        ensure_directories()
        safe_name, rel_path = sanitize_filename(filename)
        vault_case_dir = VAULT_DIR / case_id
        working_case_dir = WORKING_DIR / case_id / evidence_id
        vault_case_dir.mkdir(parents=True, exist_ok=True)
        working_case_dir.mkdir(parents=True, exist_ok=True)

        vault_path = vault_case_dir / f"{evidence_id}_{safe_name}"
        working_path = working_case_dir / safe_name

        digest = hashlib.sha256()
        total_bytes = 0
        with vault_path.open("wb") as out:
            while True:
                chunk = stream.read(CHUNK_SIZE)
                if not chunk:
                    break
                total_bytes += len(chunk)
                if total_bytes > max_upload_bytes:
                    raise ResourceLimitError(f"File '{safe_name}' exceeds configured limit.")
                digest.update(chunk)
                out.write(chunk)

        sha256_hex = digest.hexdigest()
        shutil.copy2(str(vault_path), str(working_path))
        _mark_readonly(vault_path)
        return {
            "safe_filename": safe_name,
            "original_relative_path": rel_path,
            "stored_vault_path": str(vault_path),
            "working_copy_path": str(working_path),
            "file_size": total_bytes,
            "sha256_hash": sha256_hex,
        }

    @staticmethod
    def verify_integrity(stored_vault_path: str, recorded_sha256: str) -> dict[str, object]:
        path = Path(stored_vault_path)
        checked_at = datetime.now(timezone.utc).isoformat()
        legal_note = (
            "A matching SHA-256 hash verifies that stored file contents match the recorded upload hash; "
            "it does not independently prove authenticity or lawful collection."
        )
        if not path.exists():
            return {
                "file_exists": False,
                "matches": False,
                "recorded_hash": recorded_sha256,
                "current_hash": None,
                "checked_at": checked_at,
                "warning": "Original evidence file is missing from the Evidence Vault.",
                "legal_note": legal_note,
            }
        current_hash = compute_sha256_file(path)
        matches = current_hash.lower() == recorded_sha256.lower()
        return {
            "file_exists": True,
            "matches": matches,
            "recorded_hash": recorded_sha256,
            "current_hash": current_hash,
            "checked_at": checked_at,
            "warning": None if matches else "INTEGRITY ALERT: File contents differ from the original SHA-256 custody record.",
            "legal_note": legal_note,
        }

    @staticmethod
    def delete_case_files(case_id: str) -> None:
        for root in (VAULT_DIR / case_id, WORKING_DIR / case_id):
            if root.exists():
                for item in root.rglob("*"):
                    if item.is_file():
                        _make_writable_for_cleanup(item)
                shutil.rmtree(root, ignore_errors=True)

    @staticmethod
    def ensure_working_copy(stored_vault_path: str, working_copy_path: str) -> Path:
        vault = Path(stored_vault_path)
        working = Path(working_copy_path)
        if not vault.exists():
            raise VaultIntegrityError("Vault original missing; cannot provision working copy.")
        if not working.exists():
            working.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(str(vault), str(working))
        return working

    @staticmethod
    def verify_pre_and_working(stored_vault_path: str, working_copy_path: str, recorded_sha256: str) -> dict[str, object]:
        vault_check = EvidenceVault.verify_integrity(stored_vault_path, recorded_sha256)
        if not vault_check["matches"]:
            return {**vault_check, "working_matches": False}
        working = EvidenceVault.ensure_working_copy(stored_vault_path, working_copy_path)
        working_hash = compute_sha256_file(working)
        working_matches = working_hash.lower() == recorded_sha256.lower()
        if not working_matches:
            # Refresh isolated working copy from immutable vault original before analysis
            shutil.copy2(str(stored_vault_path), str(working))
            working_hash = compute_sha256_file(working)
            working_matches = working_hash.lower() == recorded_sha256.lower()
        return {
            **vault_check,
            "working_hash": working_hash,
            "working_matches": working_matches,
        }


def record_custody_event(
    db,
    *,
    case_id: str,
    evidence_id: str,
    event_action: str,
    actor: str,
    sha256_observed: str | None = None,
    integrity_matched: bool | None = None,
    notes: str = "",
) -> None:
    from ..models import EvidenceCustodyEvent

    db.add(
        EvidenceCustodyEvent(
            case_id=case_id,
            evidence_id=evidence_id,
            event_action=event_action,
            actor=actor,
            sha256_observed=sha256_observed,
            integrity_matched=integrity_matched,
            notes=notes[:1000],
        )
    )
