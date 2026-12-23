"""Audit logging utilities that also write sanitized operational records to the v2 local log."""

from __future__ import annotations

import json
from typing import Any

from sqlalchemy.orm import Session

from ..models import AuditLog
from .logger import get_v2_logger


REDACTED_KEYS = {"raw_text", "extracted_text", "content", "body", "password", "password_hash", "token"}
_log = get_v2_logger()


def _sanitize_details(details: dict[str, Any] | None) -> dict[str, Any]:
    if not details:
        return {}
    safe: dict[str, Any] = {}
    for key, value in details.items():
        if str(key).lower() in REDACTED_KEYS:
            safe[key] = "[REDACTED]"
        elif isinstance(value, str) and len(value) > 240:
            safe[key] = value[:240] + "..."
        else:
            safe[key] = value
    return safe


def record_audit(
    db: Session,
    *,
    actor: str,
    action: str,
    case_id: str | None = None,
    evidence_id: str | None = None,
    details: dict[str, Any] | None = None,
    commit: bool = False,
) -> AuditLog:
    sanitized = _sanitize_details(details)
    entry = AuditLog(
        case_id=case_id,
        evidence_id=evidence_id,
        actor=actor,
        action=action,
        details_json=json.dumps(sanitized, default=str),
    )
    db.add(entry)
    _log.info("action=%s actor=%s case=%s evidence=%s details=%s", action, actor, case_id or "-", evidence_id or "-", sanitized)
    if commit:
        db.commit()
        db.refresh(entry)
    else:
        db.flush()
    return entry
