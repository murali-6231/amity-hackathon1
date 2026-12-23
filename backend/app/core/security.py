"""Local security, authentication, path-traversal prevention, and archive limits for CASEWEAVE v2."""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
import time
from base64 import urlsafe_b64decode, urlsafe_b64encode
from pathlib import Path, PurePosixPath

from ..config import DATA_DIR
from .errors import ArchiveSecurityError, ValidationError


SECRET_FILE = DATA_DIR / ".local_auth_secret"
SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9._ -]+")


def _get_or_create_local_secret() -> bytes:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if SECRET_FILE.exists():
        raw = SECRET_FILE.read_bytes().strip()
        if raw:
            return raw
    secret = secrets.token_hex(32).encode("utf-8")
    SECRET_FILE.write_bytes(secret)
    return secret


def sanitize_filename(filename: str | None) -> tuple[str, str]:
    """Return (safe_basename, sanitized_relative_path) free of path-traversal."""
    if not filename:
        return "unnamed_evidence.bin", "unnamed_evidence.bin"
    norm = filename.replace("\\", "/").strip()
    parts = [p.strip() for p in norm.split("/") if p.strip() and p.strip() not in {".", ".."}]
    rel_safe = "/".join(SAFE_NAME_RE.sub("_", p) for p in parts[-6:]) if parts else "unnamed_evidence.bin"
    base_raw = parts[-1] if parts else "unnamed_evidence.bin"
    cleaned = SAFE_NAME_RE.sub("_", base_raw).strip(". ") or "unnamed_evidence.bin"
    if len(cleaned) > 180:
        stem, dot, ext = cleaned.rpartition(".")
        cleaned = f"{stem[:160]}.{ext}" if dot and len(ext) <= 12 else cleaned[:180]
    return cleaned, rel_safe[:380]


def ensure_safe_child_path(base_dir: Path, member_path: str) -> Path:
    if not member_path:
        raise ArchiveSecurityError("Archive contains an empty member path.")
    normalized = member_path.replace("\\", "/")
    if normalized.startswith("/") or ":" in normalized.split("/")[0]:
        raise ArchiveSecurityError(f"Blocked unsafe absolute archive path: {member_path}")
    posix_parts = PurePosixPath(normalized).parts
    if any(part == ".." for part in posix_parts):
        raise ArchiveSecurityError(f"Blocked path-traversal attempt in archive: {member_path}")
    base_resolved = base_dir.resolve()
    target_resolved = (base_resolved / Path(*posix_parts)).resolve()
    if target_resolved != base_resolved and base_resolved not in target_resolved.parents:
        raise ArchiveSecurityError(f"Blocked archive path escape outside sandbox: {member_path}")
    return target_resolved


def check_archive_limits(
    file_count: int,
    total_uncompressed: int,
    total_compressed: int,
    max_files: int,
    max_uncompressed_bytes: int,
    max_ratio: int,
) -> None:
    if file_count > max_files:
        raise ArchiveSecurityError(
            f"Archive contains {file_count} entries, exceeding safety limit of {max_files} files."
        )
    if total_uncompressed > max_uncompressed_bytes:
        limit_mb = round(max_uncompressed_bytes / (1024 * 1024), 1)
        actual_mb = round(total_uncompressed / (1024 * 1024), 1)
        raise ArchiveSecurityError(
            f"Archive uncompressed size ({actual_mb} MB) exceeds safety limit ({limit_mb} MB)."
        )
    if total_compressed > 0:
        ratio = total_uncompressed / total_compressed
        if ratio > max_ratio and total_uncompressed > 10 * 1024 * 1024:
            raise ArchiveSecurityError(
                f"Archive compression ratio ({ratio:.1f}:1) exceeds zip-bomb threshold ({max_ratio}:1)."
            )


_DISALLOWED_LOCAL_PASSWORD_SHA256 = frozenset({
    # Legacy development default SHA-256 digest (kept hashed so no plaintext default exists in source)
    "e5b44c96c981cec814065ada90bbd99bfc3f25cfcff6b402832c362604989032",
    "5e884898da28047151d0e56f8dc6292773603d0d6aabbdd62a11ef721d1542d8",  # "password"
    "ef797c8118f02dfb649607dd5d3f8c7623048c9c063d532cc95c5ed7a898a64f",  # "12345678"
    "03ac674216f3e15c761ee1a5e255f067953623c8b388b4459e13f978d7c846f4",  # "1234"
    "91b4d142823f7d20c5f08df69122de43f35f057a988d9619f6d3138485c9a203",  # "changeme"
})


def is_allowed_local_password(password: str) -> bool:
    """Validate an explicitly configured local_login password (rejects blank, short, and known default strings)."""
    normalized = (password or "").strip()
    if len(normalized) < 8:
        return False
    digest = hashlib.sha256(normalized.lower().encode("utf-8")).hexdigest()
    return digest not in _DISALLOWED_LOCAL_PASSWORD_SHA256


def hash_password(password: str, salt: str | None = None) -> tuple[str, str]:
    if not password or len(password) < 4:
        raise ValidationError("Password must be at least 4 characters.")
    salt_val = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt_val.encode("utf-8"), 120_000)
    return digest.hex(), salt_val


def verify_password(password: str, expected_hash: str, salt: str) -> bool:
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 120_000)
    return hmac.compare_digest(digest.hex(), expected_hash)


def issue_local_token(username: str, display_name: str, role: str, ttl_seconds: int = 86400) -> str:
    payload = {"u": username, "n": display_name, "r": role, "exp": int(time.time()) + ttl_seconds}
    raw = urlsafe_b64encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    sig = hmac.new(_get_or_create_local_secret(), raw, hashlib.sha256).hexdigest().encode("utf-8")
    return f"{raw.decode('utf-8')}.{sig.decode('utf-8')}"


def verify_local_token(token: str) -> dict | None:
    try:
        raw_part, sig_part = token.split(".", 1)
        expected_sig = hmac.new(
            _get_or_create_local_secret(), raw_part.encode("utf-8"), hashlib.sha256
        ).hexdigest()
        if not hmac.compare_digest(sig_part, expected_sig):
            return None
        payload = json.loads(urlsafe_b64decode(raw_part.encode("utf-8")).decode("utf-8"))
        if int(payload.get("exp", 0)) < int(time.time()):
            return None
        return payload
    except Exception:
        return None
