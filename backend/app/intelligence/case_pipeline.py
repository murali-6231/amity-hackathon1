"""End-to-end evidence processing and case correlation pipeline for CASEWEAVE v2."""

from __future__ import annotations

import json
import threading
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, sessionmaker

from ..config import RuntimeSettings
from ..core.audit import record_audit
from ..core.errors import sanitize_error_message
from ..core.vault import EvidenceVault, record_custody_event
from ..extractors.generic import run_modular_extraction
from ..models import Entity, EntityResolutionProposal, EvidenceFile, InvestigationEvent, JobStatus
from .anomaly_engine import detect_case_anomalies
from .contradiction_engine import detect_case_contradictions
from .devils_advocate_engine import generate_devils_advocate_challenges
from .entity_extractor import ExtractedEntityRef, normalize_entity_value, propose_entity_resolutions
from .evidence_shadow_engine import detect_evidence_shadows
from .graph_engine import rebuild_case_graph
from .hypothesis_engine import generate_competing_hypotheses


_LOCK_REGISTRY_GUARD = threading.Lock()
_EVIDENCE_LOCKS: dict[str, threading.Lock] = {}
_CASE_WRITE_LOCKS: dict[str, threading.Lock] = {}
_ACTIVE_EVIDENCE_JOBS: dict[str, str] = {}

NON_TERMINAL_EVIDENCE_STATUSES = {"Uploaded", "Identified", "Processing"}
ACTIVE_JOB_STATUSES = {"queued", "running"}
TERMINAL_JOB_STATUSES = {"completed", "failed"}


def _get_evidence_lock(evidence_id: str) -> threading.Lock:
    with _LOCK_REGISTRY_GUARD:
        lock = _EVIDENCE_LOCKS.get(evidence_id)
        if lock is None:
            lock = threading.Lock()
            _EVIDENCE_LOCKS[evidence_id] = lock
        return lock


def _get_case_write_lock(case_id: str) -> threading.Lock:
    with _LOCK_REGISTRY_GUARD:
        lock = _CASE_WRITE_LOCKS.get(case_id)
        if lock is None:
            lock = threading.Lock()
            _CASE_WRITE_LOCKS[case_id] = lock
        return lock


@contextmanager
def acquire_evidence_execution_lock(evidence_id: str, owner_id: str = "sync"):
    """Serialize processing on the same evidence_id so concurrent jobs cannot interleave."""
    lock = _get_evidence_lock(evidence_id)
    lock.acquire()
    with _LOCK_REGISTRY_GUARD:
        _ACTIVE_EVIDENCE_JOBS[evidence_id] = owner_id
    try:
        yield
    finally:
        with _LOCK_REGISTRY_GUARD:
            if _ACTIVE_EVIDENCE_JOBS.get(evidence_id) == owner_id:
                _ACTIVE_EVIDENCE_JOBS.pop(evidence_id, None)
        lock.release()


def is_evidence_actively_executing(evidence_id: str) -> bool:
    """Return True if an in-process worker currently holds the execution lock for evidence_id."""
    with _LOCK_REGISTRY_GUARD:
        return evidence_id in _ACTIVE_EVIDENCE_JOBS


def _commit_with_sqlite_retry(db: Session, *, attempts: int = 4) -> None:
    """Commit transaction with bounded backoff if SQLite reports transient lock/busy."""
    for idx in range(attempts):
        try:
            db.commit()
            return
        except OperationalError as exc:
            msg = str(exc).lower()
            if idx < attempts - 1 and ("locked" in msg or "busy" in msg):
                time.sleep(0.08 * (idx + 1))
                continue
            raise


def _persist_failure_fallback(
    db: Session,
    *,
    evidence_id: str,
    case_id: str,
    job_id: str | None,
    safe_msg: str,
    actor: str,
) -> None:
    """Persist terminal Processing failed / job failed state in a fresh session bound to the same engine."""
    bind = db.get_bind()
    FallbackSession = sessionmaker(autocommit=False, autoflush=False, bind=bind, future=True)
    fdb = FallbackSession()
    try:
        now = datetime.now(timezone.utc)
        ev_row = fdb.query(EvidenceFile).filter(EvidenceFile.evidence_id == evidence_id).first()
        if ev_row is not None and ev_row.status in NON_TERMINAL_EVIDENCE_STATUSES:
            ev_row.status = "Processing failed"
            ev_row.error_message = safe_msg
            ev_row.plain_summary = f"Could not finish analysing file: {safe_msg}"
            ev_row.processing_progress = 100
            ev_row.processing_stage = "Failed safely"
        if job_id:
            job_row = fdb.query(JobStatus).filter(JobStatus.job_id == job_id).first()
            if job_row is not None and job_row.status not in TERMINAL_JOB_STATUSES:
                job_row.status = "failed"
                job_row.progress = 100
                job_row.message = safe_msg[:500]
                job_row.finished_at = now
        try:
            record_audit(
                fdb,
                actor=actor,
                action="EVIDENCE_PROCESSING_FAILED",
                case_id=case_id,
                evidence_id=evidence_id,
                details={"error": safe_msg, "fallback_session": True},
            )
        except Exception:
            pass
        _commit_with_sqlite_retry(fdb)
    finally:
        fdb.close()


def _should_skip_stale_job(db: Session, evidence: EvidenceFile, job: JobStatus | None) -> str | None:
    """Return a skip reason if a job is already terminal or superseded by a newer job."""
    if job is None:
        return None
    if job.status in TERMINAL_JOB_STATUSES:
        return f"Job '{job.job_id}' is already in terminal state '{job.status}'."
    if job.started_at is not None:
        newer_active = (
            db.query(JobStatus)
            .filter(
                JobStatus.evidence_id == evidence.evidence_id,
                JobStatus.job_id != job.job_id,
                JobStatus.started_at > job.started_at,
                JobStatus.status.in_(["queued", "running", "completed"]),
            )
            .first()
        )
        if newer_active is not None:
            return f"Superseded by newer job '{newer_active.job_id}' ({newer_active.status})."
    return None


def process_evidence_file(
    db: Session,
    evidence: EvidenceFile,
    settings: RuntimeSettings,
    *,
    actor: str,
    job: JobStatus | None = None,
) -> EvidenceFile:
    evidence_id = evidence.evidence_id
    case_id = evidence.case_id
    job_id = job.job_id if job is not None else None
    owner_tag = job_id or f"sync-{uuid.uuid4().hex[:6]}"

    with acquire_evidence_execution_lock(evidence_id, owner_tag):
        stale_reason = _should_skip_stale_job(db, evidence, job)
        if stale_reason:
            if job is not None and job.status not in TERMINAL_JOB_STATUSES:
                job.status = "failed"
                job.progress = 100
                job.message = stale_reason[:500]
                job.finished_at = datetime.now(timezone.utc)
                _commit_with_sqlite_retry(db)
            return evidence

        evidence.status = "Processing"
        evidence.processing_progress = 15
        evidence.processing_stage = "Checking file format"
        if job is not None:
            job.status = "running"
            job.progress = 15
            job.message = f"Checking {evidence.original_filename}"
        _commit_with_sqlite_retry(db)

        try:
            pre_check = EvidenceVault.verify_pre_and_working(
                evidence.stored_vault_path,
                evidence.working_copy_path,
                evidence.sha256_hash,
            )
            evidence.pre_hash_verified = bool(pre_check["matches"])
            record_custody_event(
                db,
                case_id=evidence.case_id,
                evidence_id=evidence.evidence_id,
                event_action="PRE_PROCESSING_INTEGRITY_CHECK",
                actor=actor,
                sha256_observed=str(pre_check.get("current_hash") or ""),
                integrity_matched=bool(pre_check["matches"]),
                notes="Verified vault original SHA-256 and isolated working copy before extraction."
                if pre_check["matches"]
                else str(pre_check.get("warning") or "Pre-processing SHA-256 mismatch."),
            )
            if not pre_check["matches"]:
                raise RuntimeError(str(pre_check.get("warning") or "Vault original failed pre-processing SHA-256 check."))

            working_path = EvidenceVault.ensure_working_copy(evidence.stored_vault_path, evidence.working_copy_path)
            evidence.processing_progress = 40
            evidence.processing_stage = "Extracting information"
            if job is not None:
                job.progress = 40
                job.message = f"Reading {evidence.original_filename}"
            _commit_with_sqlite_retry(db)

            result = run_modular_extraction(working_path, evidence.original_filename, settings)
            ident = result.file_identification
            final_status = str(result.status or "").strip()
            final_errors = list(result.errors or [])
            if final_status in NON_TERMINAL_EVIDENCE_STATUSES or not final_status:
                final_errors.append(
                    f"Extractor '{result.extraction_method}' returned non-terminal status '{final_status or 'empty'}'."
                )
                final_status = "Processing failed"

            post_check = EvidenceVault.verify_integrity(evidence.stored_vault_path, evidence.sha256_hash)
            now_utc = datetime.now(timezone.utc)

            with _get_case_write_lock(case_id):
                evidence.declared_extension = ident.declared_extension
                evidence.detected_mime = ident.detected_mime
                evidence.detected_format = ident.detected_format
                evidence.magic_signature = ident.magic_signature
                evidence.extension_mismatch = ident.extension_mismatch
                evidence.status = final_status
                evidence.extraction_method = result.extraction_method
                evidence.extraction_confidence = result.confidence
                evidence.extraction_summary = result.summary
                evidence.plain_summary = result.plain_summary or result.summary
                evidence.extracted_text = result.extracted_text
                evidence.metadata_json = json.dumps(result.metadata, default=str)
                evidence.warnings_json = json.dumps(result.warnings, default=str)
                evidence.limitations_json = json.dumps(result.limitations, default=str)
                evidence.error_message = "; ".join(final_errors) if final_errors else None
                evidence.analyzed_at = now_utc
                evidence.processing_progress = 85
                evidence.processing_stage = "Updating timeline & entities"

                db.query(InvestigationEvent).filter(InvestigationEvent.source_evidence_id == evidence.evidence_id).delete()
                db.flush()

                existing_entities = {
                    (e.entity_type, e.normalized_value): e
                    for e in db.query(Entity).filter(Entity.case_id == evidence.case_id).all()
                }

                def upsert_entity(
                    ent_ref: ExtractedEntityRef,
                    ts_iso: str | None,
                    *,
                    src_location: str = "",
                    event_method: str = "",
                    excerpt: str = "",
                ) -> Entity:
                    key = (ent_ref.entity_type, ent_ref.normalized_value)
                    ent = existing_entities.get(key)
                    ref_meta = dict(ent_ref.metadata or {})
                    prov_entry = {
                        "evidence_id": evidence.evidence_id,
                        "source_file": evidence.original_filename,
                        "source_location": src_location or str(ref_meta.get("source_location") or "document"),
                        "source_field": ent_ref.source_field,
                        "original_value": ent_ref.value,
                        "extraction_method": event_method or str(ref_meta.get("extraction_method") or ent_ref.source_field),
                        "origin": str(ref_meta.get("origin") or "direct_source"),
                        "excerpt": (excerpt or str(ref_meta.get("excerpt") or ""))[:200],
                        "requires_human_verification": bool(
                            ref_meta.get("requires_human_verification", ref_meta.get("origin") == "machine_transcript")
                        ),
                    }
                    if ent is None:
                        ref_meta["provenance_records"] = [prov_entry]
                        ent = Entity(
                            entity_id=f"ENT-{uuid.uuid4().hex[:10].upper()}",
                            case_id=evidence.case_id,
                            entity_type=ent_ref.entity_type,
                            value=ent_ref.value,
                            normalized_value=ent_ref.normalized_value,
                            display_label=ent_ref.display_label,
                            mention_count=1,
                            first_seen=ts_iso,
                            last_seen=ts_iso,
                            source_evidence_ids_json=json.dumps([evidence.evidence_id]),
                            metadata_json=json.dumps(ref_meta, default=str),
                            is_synthetic=evidence.is_synthetic,
                        )
                        db.add(ent)
                        existing_entities[key] = ent
                    else:
                        ent.mention_count += 1
                        srcs = set(json.loads(ent.source_evidence_ids_json or "[]"))
                        srcs.add(evidence.evidence_id)
                        ent.source_evidence_ids_json = json.dumps(sorted(srcs))
                        try:
                            cur_meta = json.loads(ent.metadata_json or "{}")
                        except Exception:
                            cur_meta = {}
                        provs = cur_meta.get("provenance_records") if isinstance(cur_meta.get("provenance_records"), list) else []
                        sig = (prov_entry["evidence_id"], prov_entry["source_location"], prov_entry["original_value"])
                        if len(provs) < 25 and not any(
                            (p.get("evidence_id"), p.get("source_location"), p.get("original_value")) == sig
                            for p in provs
                            if isinstance(p, dict)
                        ):
                            provs.append(prov_entry)
                        cur_meta["provenance_records"] = provs
                        ent.metadata_json = json.dumps(cur_meta, default=str)
                        if ts_iso:
                            if not ent.first_seen or ts_iso < ent.first_seen:
                                ent.first_seen = ts_iso
                            if not ent.last_seen or ts_iso > ent.last_seen:
                                ent.last_seen = ts_iso
                    return ent

                for ent_ref in result.entities:
                    upsert_entity(ent_ref, None)

                direct_links_payload: list[dict[str, Any]] = []
                for idx, ev_rec in enumerate(result.events, start=1):
                    ev_ent_ids: list[str] = []
                    for ent_ref in ev_rec.entities:
                        ent_obj = upsert_entity(
                            ent_ref,
                            ev_rec.timestamp_normalized,
                            src_location=ev_rec.source_location,
                            event_method=ev_rec.extraction_method,
                            excerpt=ev_rec.description[:200],
                        )
                        if ent_obj.entity_id not in ev_ent_ids:
                            ev_ent_ids.append(ent_obj.entity_id)

                    event_id = f"EVT-{evidence.evidence_id}-{idx:04d}"
                    db.add(
                        InvestigationEvent(
                            event_id=event_id,
                            case_id=evidence.case_id,
                            source_evidence_id=evidence.evidence_id,
                            timestamp_original=ev_rec.timestamp_original,
                            timestamp_normalized=ev_rec.timestamp_normalized,
                            timezone_info=ev_rec.timezone_info,
                            timestamp_precision=ev_rec.timestamp_precision,
                            event_type=ev_rec.event_type,
                            description=ev_rec.description,
                            entities_json=json.dumps(ev_ent_ids),
                            location=ev_rec.location,
                            latitude=ev_rec.latitude,
                            longitude=ev_rec.longitude,
                            source_location=ev_rec.source_location,
                            confidence=ev_rec.confidence,
                            extraction_method=ev_rec.extraction_method,
                            warnings_json=json.dumps(ev_rec.warnings),
                            is_missing_timestamp=ev_rec.is_missing_timestamp,
                            is_synthetic=evidence.is_synthetic,
                            sort_key=ev_rec.sort_key,
                        )
                    )
                    for dl in ev_rec.direct_links:
                        src_norm = normalize_entity_value(dl.source_type, dl.source_value)
                        dst_norm = normalize_entity_value(dl.target_type, dl.target_value)
                        if (dl.source_type, src_norm) not in existing_entities and src_norm:
                            upsert_entity(
                                ExtractedEntityRef(dl.source_type, dl.source_value, src_norm, dl.source_value, "direct_link"),
                                ev_rec.timestamp_normalized,
                            )
                        if (dl.target_type, dst_norm) not in existing_entities and dst_norm:
                            upsert_entity(
                                ExtractedEntityRef(dl.target_type, dl.target_value, dst_norm, dl.target_value, "direct_link"),
                                ev_rec.timestamp_normalized,
                            )
                        direct_links_payload.append({
                            "source_type": dl.source_type,
                            "source_norm": src_norm,
                            "target_type": dl.target_type,
                            "target_norm": dst_norm,
                            "relationship_type": dl.relationship_type,
                            "evidence_id": evidence.evidence_id,
                            "event_id": event_id,
                            "timestamp": ev_rec.timestamp_normalized,
                            "description": dl.description,
                        })

                meta_obj = json.loads(evidence.metadata_json or "{}")
                meta_obj["_direct_links"] = direct_links_payload[:500]
                evidence.metadata_json = json.dumps(meta_obj, default=str)

                failed_result = evidence.status == "Processing failed"
                evidence.processing_progress = 100
                evidence.processing_stage = "Failed safely" if failed_result else "Completed"

                if job is not None:
                    job.status = "failed" if failed_result else "completed"
                    job.progress = 100
                    if failed_result and evidence.error_message:
                        job.message = f"{evidence.status}: {evidence.error_message}"[:500]
                    elif final_errors:
                        job.message = f"{evidence.status}: {len(result.events)} events ({len(final_errors)} error(s))"[:500]
                    else:
                        job.message = f"{evidence.status}: {len(result.events)} events"[:500]
                    job.finished_at = now_utc

                evidence.post_hash_verified = bool(post_check["matches"])
                record_custody_event(
                    db,
                    case_id=evidence.case_id,
                    evidence_id=evidence.evidence_id,
                    event_action="POST_PROCESSING_INTEGRITY_CHECK",
                    actor=actor,
                    sha256_observed=str(post_check.get("current_hash") or ""),
                    integrity_matched=bool(post_check["matches"]),
                    notes="Confirmed vault original remains unmodified after extraction."
                    if post_check["matches"]
                    else str(post_check.get("warning") or "Post-processing SHA-256 mismatch."),
                )

                audit_details: dict[str, Any] = {
                    "status": evidence.status,
                    "format": evidence.detected_format,
                    "events": len(result.events),
                    "pre_hash_verified": evidence.pre_hash_verified,
                    "post_hash_verified": evidence.post_hash_verified,
                }
                if failed_result and evidence.error_message:
                    audit_details["error"] = evidence.error_message
                record_audit(
                    db,
                    actor=actor,
                    action="EVIDENCE_PROCESSING_FAILED" if failed_result else "EVIDENCE_ANALYSED",
                    case_id=evidence.case_id,
                    evidence_id=evidence.evidence_id,
                    details=audit_details,
                )
                _commit_with_sqlite_retry(db)
            return evidence
        except BaseException as exc:
            safe_msg = sanitize_error_message(exc) if isinstance(exc, Exception) else f"Interrupted ({type(exc).__name__})"
            try:
                db.rollback()
            except Exception:
                pass
            persisted = False
            try:
                ev_db = db.query(EvidenceFile).filter(EvidenceFile.evidence_id == evidence_id).first()
                job_db = db.query(JobStatus).filter(JobStatus.job_id == job_id).first() if job_id else None
                target_ev = ev_db or evidence
                target_job = job_db or job
                target_ev.status = "Processing failed"
                target_ev.error_message = safe_msg
                target_ev.plain_summary = f"Could not finish analysing file: {safe_msg}"
                target_ev.processing_progress = 100
                target_ev.processing_stage = "Failed safely"
                if target_job is not None:
                    target_job.status = "failed"
                    target_job.progress = 100
                    target_job.message = f"Processing failed: {safe_msg}"[:500]
                    target_job.finished_at = datetime.now(timezone.utc)
                record_audit(
                    db,
                    actor=actor,
                    action="EVIDENCE_PROCESSING_FAILED",
                    case_id=case_id,
                    evidence_id=evidence_id,
                    details={"error": safe_msg},
                )
                _commit_with_sqlite_retry(db)
                persisted = True
                # Keep caller's object references synchronized after rollback
                if ev_db is not None and ev_db is not evidence:
                    evidence.status = ev_db.status
                    evidence.error_message = ev_db.error_message
                    evidence.plain_summary = ev_db.plain_summary
                    evidence.processing_progress = ev_db.processing_progress
                    evidence.processing_stage = ev_db.processing_stage
                if job is not None and job_db is not None and job_db is not job:
                    job.status = job_db.status
                    job.progress = job_db.progress
                    job.message = job_db.message
                    job.finished_at = job_db.finished_at
            except Exception:
                try:
                    db.rollback()
                except Exception:
                    pass
                _persist_failure_fallback(
                    db,
                    evidence_id=evidence_id,
                    case_id=case_id,
                    job_id=job_id,
                    safe_msg=safe_msg,
                    actor=actor,
                )
                evidence.status = "Processing failed"
                evidence.error_message = safe_msg
                evidence.plain_summary = f"Could not finish analysing file: {safe_msg}"
                evidence.processing_progress = 100
                evidence.processing_stage = "Failed safely"
                if job is not None:
                    job.status = "failed"
                    job.progress = 100
                    job.message = f"Processing failed: {safe_msg}"[:500]
                    job.finished_at = datetime.now(timezone.utc)
            if not isinstance(exc, Exception):
                raise
            return evidence


def correlate_case(db: Session, case_id: str, *, actor: str) -> dict[str, Any]:
    with _get_case_write_lock(case_id):
        events = db.query(InvestigationEvent).filter(InvestigationEvent.case_id == case_id).all()
        entities = db.query(Entity).filter(Entity.case_id == case_id).all()
        evidence_files = db.query(EvidenceFile).filter(EvidenceFile.case_id == case_id).all()

        entity_map = {e.entity_id: e for e in entities}
        ev_sources = {e.entity_id: set(json.loads(e.source_evidence_ids_json or "[]")) for e in entities}
        ev_counts = {e.entity_id: 0 for e in entities}
        for ev in events:
            for eid in json.loads(ev.entities_json or "[]"):
                if eid in entity_map:
                    ev_counts[eid] += 1
                    ev_sources[eid].add(ev.source_evidence_id)
        for eid, ent in entity_map.items():
            if ev_counts[eid] > 0:
                ent.mention_count = ev_counts[eid]
            ent.source_evidence_ids_json = json.dumps(sorted(ev_sources[eid]))

        existing_props = {
            tuple(sorted((p.entity_a_id, p.entity_b_id))): p
            for p in db.query(EntityResolutionProposal).filter(EntityResolutionProposal.case_id == case_id).all()
        }
        for prop in propose_entity_resolutions([{"entity_id": e.entity_id, "entity_type": e.entity_type, "value": e.value, "normalized_value": e.normalized_value, "display_label": e.display_label} for e in entities]):
            pair = tuple(sorted((prop["entity_a_id"], prop["entity_b_id"])))
            if pair not in existing_props:
                db.add(EntityResolutionProposal(proposal_id=f"RES-{uuid.uuid4().hex[:8].upper()}", case_id=case_id, **prop))

        direct_links = [dl for ef in evidence_files for dl in json.loads(ef.metadata_json or "{}").get("_direct_links", [])]
        graph_stats = rebuild_case_graph(db, case_id, direct_links_by_event=direct_links)
        findings = detect_case_anomalies(db, case_id)
        contradictions = detect_case_contradictions(db, case_id)
        gaps = detect_evidence_shadows(db, case_id)
        hypotheses = generate_competing_hypotheses(db, case_id)
        challenges = generate_devils_advocate_challenges(db, case_id)

        record_audit(
            db,
            actor=actor,
            action="CASE_CORRELATED",
            case_id=case_id,
            details={
                "events": len(events),
                "entities": len(entities),
                "edges": graph_stats["edge_count"],
                "anomalies": len(findings),
                "contradictions": len(contradictions),
                "evidence_gaps": len(gaps),
                "hypotheses": len(hypotheses),
                "challenges": len(challenges),
            },
        )
        _commit_with_sqlite_retry(db)
        return {
            "events_total": len(events),
            "entities_total": len(entities),
            "graph": graph_stats,
            "anomalies_count": len(findings),
            "contradictions_count": len(contradictions),
            "evidence_gaps_count": len(gaps),
            "hypotheses_count": len(hypotheses),
            "challenges_count": len(challenges),
        }
