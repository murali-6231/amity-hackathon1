"""Shared extraction, feature, JSON, and active-policy helpers for Approach 3."""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from ...models import Case, Entity, EvidenceFile, FeedbackStatusEvent, InvestigationEvent, LearningPolicyVersion
from ..assistant import QUESTION_SCAFFOLDING


DEFAULT_POLICY_VERSION = "pol-v1.0-baseline"
PAIRWISE_SCORER_ALGORITHM_ID = "offline_pairwise_preference_linear_v1"
PAIRWISE_SCORER_ALGORITHM_LABEL = "Offline Pairwise Preference Linear Scorer"

BASELINE_FEATURE_ORDER: list[str] = [
    "tfidf_relevance",
    "entity_overlap",
    "cross_file_corroboration",
    "finding_and_conflict_signal",
    "extraction_completeness",
    "integrity_verified",
    "temporal_match",
    "device_record_match",
]

DEFAULT_POLICY_WEIGHTS: dict[str, float] = {
    "tfidf_relevance": 2.1,
    "entity_overlap": 1.6,
    "cross_file_corroboration": 1.35,
    "finding_and_conflict_signal": 1.45,
    "extraction_completeness": 0.9,
    "integrity_verified": 0.45,
    "temporal_match": 0.75,
    "device_record_match": 0.55,
    "bias": -1.25,
    "selection_threshold": 0.42,
}

CASE_ID_RE = re.compile(r"\b(?:CW|CASE|BENCH)-[A-Za-z0-9_-]{1,32}\b", re.I)
EVD_ID_RE = re.compile(r"\bEVD-[A-Za-z0-9_-]{2,36}\b", re.I)
PHONE_RE = re.compile(r"(?:\+?\d[\d\s()-]{6,16}\d)")
IPV4_RE = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")
EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
PLATE_RE = re.compile(r"\b[A-Z]{2}[- ]?\d{1,2}[- ]?[A-Z]{1,3}[- ]?\d{3,4}\b")
ISO_TS_RE = re.compile(r"\b(20\d{2}[-/]\d{1,2}[-/]\d{1,2}(?:[T\s]\d{1,2}:\d{2}(?::\d{2})?(?:Z|[+-]\d{2}:?\d{2})?)?)\b")

DOMAIN_CONCEPT_HINTS: dict[str, tuple[str, ...]] = {
    "external_storage": ("external storage", "usb", "thumb drive", "pendrive", "removable", "copied confidential", "confidential project"),
    "data_exfiltration": ("confidential", "project files", "copied", "theft", "exfiltrat", "pallet", "cargo"),
    "network_intrusion": ("router", "firewall", "intrusion", "ssh", "pcap", "packet", "authentication", "subnet", "port scan"),
    "communications": ("call", "chat", "sms", "email", "message", "cdr", "voice", "transcript"),
    "location_tracking": ("gps", "tower", "latitude", "longitude", "gate", "cctv", "bay"),
}


def loads_json(raw: str | None, default: Any) -> Any:
    if not raw:
        return default
    try:
        val = json.loads(raw)
        return val if isinstance(val, type(default)) else default
    except Exception:
        return default


def canonical_case_ids(text: str) -> list[str]:
    return list(dict.fromkeys(m.upper() for m in CASE_ID_RE.findall(text or "")))


def canonical_evidence_ids(text: str) -> list[str]:
    return list(dict.fromkeys(m.upper() for m in EVD_ID_RE.findall(text or "")))


def tokenize_meaningful(text: str) -> list[str]:
    raw_tokens = re.findall(r"[A-Za-z0-9_+.-]{3,}", (text or "").lower())
    out: list[str] = []
    seen: set[str] = set()
    for tok in raw_tokens:
        clean = tok.strip(".,:;!?()[]{}\"'")
        if len(clean) < 3 or clean in QUESTION_SCAFFOLDING:
            continue
        if clean not in seen:
            seen.add(clean)
            out.append(clean)
    return out


def extract_domain_concepts(text: str) -> list[str]:
    lower = (text or "").lower()
    found = [concept for concept, terms in DOMAIN_CONCEPT_HINTS.items() if any(term in lower for term in terms)]
    return sorted(found)


def extract_structured_signals(text: str) -> dict[str, Any]:
    """Deterministically extract case IDs, evidence IDs, identifiers, timestamps, concepts, and tokens."""
    content = text or ""
    case_ids = canonical_case_ids(content)
    evidence_ids = canonical_evidence_ids(content)
    phones = list(dict.fromkeys(re.sub(r"\s+", "", p) for p in PHONE_RE.findall(content)))
    ips = list(dict.fromkeys(IPV4_RE.findall(content)))
    emails = list(dict.fromkeys(m.lower() for m in EMAIL_RE.findall(content)))
    plates = list(dict.fromkeys(p.upper().replace(" ", "-") for p in PLATE_RE.findall(content)))
    timestamps = list(dict.fromkeys(ISO_TS_RE.findall(content)))
    concepts = extract_domain_concepts(content)
    tokens = tokenize_meaningful(content)
    return {
        "case_ids": case_ids,
        "evidence_ids": evidence_ids,
        "phones": phones,
        "ips": ips,
        "emails": emails,
        "plates": plates,
        "timestamps": timestamps,
        "concepts": concepts,
        "tokens": tokens,
    }


def extract_source_device_label(ef: EvidenceFile) -> str:
    meta = loads_json(ef.metadata_json, {})
    for key in ("device_name", "source_device", "camera_model", "make_model", "Make", "Model", "sender", "host"):
        val = meta.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()[:120]
    rel = ef.original_relative_path or ef.original_filename
    if "/" in rel:
        parent = rel.rsplit("/", 1)[0]
        return f"{ef.detected_format.upper()} ({parent})"
    return f"{ef.detected_format.upper()} exhibit ({ef.original_filename})"


def parse_iso_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    txt = value.strip().replace("/", "-")
    if txt.endswith("Z"):
        txt = txt[:-1] + "+00:00"
    for cand in (txt, txt[:19], txt[:10]):
        try:
            dt = datetime.fromisoformat(cand)
            return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
        except Exception:
            continue
    return None


def stable_hash_id(prefix: str, *parts: str, length: int = 8) -> str:
    digest = hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()[:length].upper()
    return f"{prefix}-{digest}"


def append_feedback_status_event(
    db: Session,
    *,
    feedback_id: str,
    from_status: str | None,
    to_status: str,
    actor: str,
    validation_outcome: str | None = None,
    reason: str = "",
    details: dict[str, Any] | None = None,
) -> FeedbackStatusEvent:
    """Append an immutable lifecycle transition event for an investigator feedback entry."""
    ev = FeedbackStatusEvent(
        feedback_id=feedback_id,
        from_status=from_status,
        to_status=to_status,
        validation_outcome=validation_outcome,
        actor=actor,
        reason=(reason or "")[:1000],
        details_json=json.dumps(details or {}, default=str),
    )
    db.add(ev)
    db.flush()
    return ev


def ensure_baseline_policy(db: Session) -> LearningPolicyVersion:
    existing = db.query(LearningPolicyVersion).filter(LearningPolicyVersion.policy_version == DEFAULT_POLICY_VERSION).first()
    if existing:
        return existing
    has_active = db.query(LearningPolicyVersion).filter(LearningPolicyVersion.is_active == True).first()  # noqa: E712
    baseline = LearningPolicyVersion(
        policy_version=DEFAULT_POLICY_VERSION,
        algorithm_name="deterministic_evidence_scorer_baseline_v1",
        dataset_version="ds-v0-baseline",
        train_record_count=0,
        validation_record_count=0,
        heldout_test_record_count=0,
        is_active=not bool(has_active),
        status="active" if not has_active else "available",
        feature_weights_json=json.dumps(DEFAULT_POLICY_WEIGHTS),
        training_metrics_json=json.dumps({"stage": 1, "note": "Initial deterministic evidence selection weights; zero training leakage."}),
        eval_metrics_json=json.dumps({}),
        notes="Baseline deterministic policy for Stage 1 evidence selection and calibration.",
        created_by="System Initializer",
        promoted_at=datetime.now(timezone.utc) if not has_active else None,
    )
    db.add(baseline)
    db.commit()
    db.refresh(baseline)
    return baseline


def get_active_policy(db: Session) -> tuple[LearningPolicyVersion, dict[str, float]]:
    ensure_baseline_policy(db)
    active = (
        db.query(LearningPolicyVersion)
        .filter(LearningPolicyVersion.is_active == True)  # noqa: E712
        .order_by(LearningPolicyVersion.created_at.desc())
        .first()
    )
    if not active:
        active = ensure_baseline_policy(db)
    weights = dict(DEFAULT_POLICY_WEIGHTS)
    parsed = loads_json(active.feature_weights_json, {})
    for k, v in parsed.items():
        if isinstance(v, (int, float)):
            weights[k] = float(v)
    return active, weights


def case_corpus_summary(db: Session, case_obj: Case) -> dict[str, Any]:
    files = db.query(EvidenceFile).filter(EvidenceFile.case_id == case_obj.case_id).all()
    entities = db.query(Entity).filter(Entity.case_id == case_obj.case_id).all()
    events = db.query(InvestigationEvent).filter(InvestigationEvent.case_id == case_obj.case_id).all()
    text_chunks = [case_obj.title, case_obj.description or ""]
    for ef in files:
        text_chunks.append(f"{ef.original_filename} {ef.plain_summary} {(ef.extracted_text or '')[:1200]}")
    for ev in events[:120]:
        text_chunks.append(f"{ev.event_type} {ev.description} {ev.location or ''}")
    for ent in entities[:150]:
        text_chunks.append(f"{ent.entity_type} {ent.display_label} {ent.normalized_value}")
    return {
        "case": case_obj,
        "files": files,
        "entities": entities,
        "events": events,
        "corpus_text": " ".join(c for c in text_chunks if c),
    }
