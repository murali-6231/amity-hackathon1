"""Complete REST API endpoints for CASEWEAVE v2 (port 8001)."""

from __future__ import annotations

import json
import re
import uuid
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends, File, Header, Query, Response, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import func
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, sessionmaker

from ..ai import collect_hardware_profile, inspect_all_providers, recommend_models_for_hardware
from ..config import DB_PATH, IS_STAGING_DB, REPORTS_DIR, detect_optional_system_tools, load_settings, update_settings
from ..core.audit import record_audit
from ..core.errors import AuthenticationError, CaseweaveError, ConflictError, NotFoundError, ValidationError, sanitize_error_message
from ..core.file_identifier import identify_file
from ..core.security import (
    ensure_safe_child_path,
    is_allowed_local_password,
    issue_local_token,
    sanitize_filename,
    verify_local_token,
    verify_password,
)
from ..core import vault as vault_core
from ..core.vault import EvidenceVault, record_custody_event
from ..database import SessionLocal, get_db
from ..datasets import (
    DATASET_CATEGORIES,
    get_dataset_detail,
    import_local_dataset_files,
    list_dataset_audit_logs,
    list_datasets,
    register_dataset,
    request_dataset_download,
    seed_default_dataset_catalog,
)
from ..demo import seed_synthetic_demo_case
from ..demo.generator import seed_synthetic_benchmark_case
from ..demo.synth_advanced import ADVANCED_SYNTH_CASE_ID, seed_advanced_synthetic_case_and_dataset
from ..intelligence.anomaly_engine import detect_case_anomalies
from ..intelligence.approach3.self_correction_engine import record_report_generation_decision
from ..intelligence.assistant import answer_case_question, check_local_ollama_status
from ..intelligence.case_pipeline import (
    ACTIVE_JOB_STATUSES,
    NON_TERMINAL_EVIDENCE_STATUSES,
    correlate_case,
    is_evidence_actively_executing,
    process_evidence_file,
)
from ..intelligence.contradiction_engine import detect_case_contradictions, serialize_contradiction
from ..intelligence.devils_advocate_engine import generate_devils_advocate_challenges, serialize_challenge
from ..intelligence.evidence_shadow_engine import detect_evidence_shadows, serialize_evidence_gap
from ..intelligence.graph_engine import export_cytoscape_graph
from ..intelligence.hypothesis_engine import (
    compute_hypothesis_assessment,
    generate_competing_hypotheses,
    serialize_hypothesis,
)
from ..intelligence.report_generator import generate_case_json_report, generate_case_pdf_report, validate_generated_report
from ..intelligence.search_engine import get_case_overview_summary, search_case_evidence
from ..intelligence.simulation_engine import run_crash_test_simulation, serialize_simulation
from ..intelligence.workspace_ai import interpret_workspace
from ..models import (
    AnomalyFinding,
    AuditLog,
    Case,
    ContradictionRecord,
    DevilsAdvocateChallenge,
    Entity,
    EntityResolutionProposal,
    EvidenceCustodyEvent,
    EvidenceFile,
    EvidenceGap,
    InvestigationEvent,
    InvestigationHypothesis,
    InvestigatorReview,
    JobStatus,
    SimulationRun,
    User,
)
from ..schemas import (
    AnomalyReviewRequest,
    AssistantQueryRequest,
    CaseCreateRequest,
    CaseUpdateRequest,
    ChallengeReviewRequest,
    ContradictionReviewRequest,
    DatasetCreateRequest,
    DatasetLocalImportRequest,
    EntityProposalReviewRequest,
    EvidenceGapReviewRequest,
    HypothesisCreateRequest,
    HypothesisReviewRequest,
    InvestigatorReviewCreateRequest,
    LoginRequest,
    SettingsUpdateRequest,
    SimulationRunRequest,
    TrainingPrepRequest,
    WorkspaceAIInterpretRequest,
)
from ..training import list_benchmark_runs, prepare_training_examples, run_sovereign_benchmark


router = APIRouter(prefix="/api")


def get_actor(authorization: str | None = Header(default=None)) -> str:
    settings = load_settings()
    if authorization and authorization.lower().startswith("bearer "):
        payload = verify_local_token(authorization.split(" ", 1)[1].strip())
        if payload:
            return str(payload.get("n") or payload.get("u"))
        if settings.auth_mode == "local_login":
            raise AuthenticationError("Invalid or expired session token.")
    if settings.auth_mode == "local_login":
        raise AuthenticationError("Local login required.")
    return settings.active_investigator


def _serialize_case(c: Case, db: Session) -> dict[str, Any]:
    ev_files = db.query(EvidenceFile).filter(EvidenceFile.case_id == c.case_id).all()
    pending_count = sum(1 for f in ev_files if f.status in {"Uploaded", "Identified", "Processing"})
    return {
        "case_id": c.case_id,
        "case_reference": c.case_reference,
        "title": c.title,
        "description": c.description,
        "lead_investigator": c.lead_investigator,
        "status": c.status,
        "is_demo": c.is_demo,
        "created_at": c.created_at.isoformat() if c.created_at else None,
        "updated_at": c.updated_at.isoformat() if c.updated_at else None,
        "evidence_count": len(ev_files),
        "pending_analysis_count": pending_count,
        "event_count": db.query(func.count(InvestigationEvent.event_id)).filter(InvestigationEvent.case_id == c.case_id).scalar() or 0,
        "entity_count": db.query(func.count(Entity.entity_id)).filter(Entity.case_id == c.case_id).scalar() or 0,
        "anomaly_count": db.query(func.count(AnomalyFinding.finding_id)).filter(AnomalyFinding.case_id == c.case_id).scalar() or 0,
    }


def _serialize_evidence(ef: EvidenceFile, include_text: bool = False) -> dict[str, Any]:
    meta = json.loads(ef.metadata_json or "{}")
    meta.pop("_direct_links", None)
    data: dict[str, Any] = {
        "evidence_id": ef.evidence_id,
        "case_id": ef.case_id,
        "original_filename": ef.original_filename,
        "original_relative_path": ef.original_relative_path or ef.original_filename,
        "safe_filename": ef.safe_filename,
        "file_size": ef.file_size,
        "sha256_hash": ef.sha256_hash,
        "declared_extension": ef.declared_extension,
        "detected_mime": ef.detected_mime,
        "detected_format": ef.detected_format,
        "magic_signature": ef.magic_signature,
        "extension_mismatch": ef.extension_mismatch,
        "status": ef.status,
        "extraction_method": ef.extraction_method,
        "extraction_confidence": ef.extraction_confidence,
        "extraction_summary": ef.extraction_summary,
        "plain_summary": ef.plain_summary or ef.extraction_summary,
        "metadata": meta,
        "warnings": json.loads(ef.warnings_json or "[]"),
        "limitations": json.loads(ef.limitations_json or "[]"),
        "error_message": ef.error_message,
        "uploaded_by": ef.uploaded_by,
        "uploaded_at": ef.uploaded_at.isoformat() if ef.uploaded_at else None,
        "acquired_at": ef.acquired_at.isoformat() if getattr(ef, "acquired_at", None) else (ef.uploaded_at.isoformat() if ef.uploaded_at else None),
        "analyzed_at": ef.analyzed_at.isoformat() if ef.analyzed_at else None,
        "pre_hash_verified": bool(getattr(ef, "pre_hash_verified", False)),
        "post_hash_verified": bool(getattr(ef, "post_hash_verified", False)),
        "last_accessed_at": ef.last_accessed_at.isoformat() if getattr(ef, "last_accessed_at", None) else None,
        "access_count": int(getattr(ef, "access_count", 0) or 0),
        "is_duplicate_of": ef.is_duplicate_of,
        "is_synthetic": ef.is_synthetic,
        "processing_progress": ef.processing_progress,
        "processing_stage": ef.processing_stage,
    }
    if include_text:
        data["extracted_text"] = ef.extracted_text
    return data


def _serialize_event(ev: InvestigationEvent, ent_map: dict[str, Entity]) -> dict[str, Any]:
    ent_ids = json.loads(ev.entities_json or "[]")
    badges = [{"entity_id": eid, "entity_type": ent_map[eid].entity_type, "label": ent_map[eid].display_label} for eid in ent_ids if eid in ent_map]
    return {
        "event_id": ev.event_id,
        "case_id": ev.case_id,
        "source_evidence_id": ev.source_evidence_id,
        "timestamp_original": ev.timestamp_original,
        "timestamp_normalized": ev.timestamp_normalized,
        "timestamp": ev.timestamp_normalized or ev.timestamp_original,
        "timezone_info": ev.timezone_info,
        "timestamp_precision": ev.timestamp_precision,
        "event_type": ev.event_type,
        "description": ev.description,
        "entities": badges,
        "entity_labels": [b["label"] for b in badges],
        "location": ev.location,
        "latitude": ev.latitude,
        "longitude": ev.longitude,
        "source_location": ev.source_location,
        "confidence": ev.confidence,
        "extraction_method": ev.extraction_method,
        "warnings": json.loads(ev.warnings_json or "[]"),
        "is_missing_timestamp": ev.is_missing_timestamp,
        "is_synthetic": ev.is_synthetic,
    }


def _serialize_finding(f: AnomalyFinding) -> dict[str, Any]:
    return {
        "finding_id": f.finding_id,
        "case_id": f.case_id,
        "category": f.category,
        "severity": f.severity,
        "title": f.title,
        "description": f.description,
        "supporting_evidence_ids": json.loads(f.supporting_evidence_ids_json or "[]"),
        "relevant_timestamps": json.loads(f.relevant_timestamps_json or "[]"),
        "detection_method": f.detection_method,
        "explanation": f.explanation,
        "verification_status": f.verification_status,
        "investigator_notes": f.investigator_notes,
        "reviewed_by": f.reviewed_by,
        "reviewed_at": f.reviewed_at.isoformat() if f.reviewed_at else None,
        "created_at": f.created_at.isoformat() if f.created_at else None,
        "is_synthetic": f.is_synthetic,
    }


def _set_no_store(response: Response | None) -> None:
    if response is not None:
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate"
        response.headers["Pragma"] = "no-cache"


def _active_jobs_for_case(db: Session, case_id: str) -> list[JobStatus]:
    return (
        db.query(JobStatus)
        .filter(JobStatus.case_id == case_id, JobStatus.status.in_(list(ACTIVE_JOB_STATUSES)))
        .order_by(JobStatus.started_at.desc(), JobStatus.job_id.desc())
        .all()
    )


def _queue_evidence_jobs(
    db: Session,
    case_id: str,
    candidates: list[EvidenceFile],
    *,
    job_type: str,
    initial_progress: int,
) -> tuple[list[tuple[str, str]], list[str]]:
    """Queue jobs for eligible evidence files while skipping any file with an active job."""
    active_jobs = _active_jobs_for_case(db, case_id)
    active_by_ev: dict[str, JobStatus] = {}
    for jb in active_jobs:
        if jb.evidence_id and jb.evidence_id not in active_by_ev:
            active_by_ev[jb.evidence_id] = jb

    pairs: list[tuple[str, str]] = []
    skipped_active_job_ids: list[str] = []
    for ef in candidates:
        existing_job = active_by_ev.get(ef.evidence_id)
        if existing_job is not None:
            skipped_active_job_ids.append(existing_job.job_id)
            continue
        if is_evidence_actively_executing(ef.evidence_id):
            continue
        job_id = f"JOB-{ef.evidence_id}-{uuid.uuid4().hex[:6]}"
        db.add(
            JobStatus(
                job_id=job_id,
                case_id=case_id,
                evidence_id=ef.evidence_id,
                job_type=job_type,
                status="queued",
                progress=initial_progress,
                message=f"Queued {ef.original_filename}",
            )
        )
        pairs.append((ef.evidence_id, job_id))
    return pairs, skipped_active_job_ids


def _finalize_batch_failures(
    db: Session,
    case_id: str,
    evidence_job_pairs: list[tuple[str, str]],
    safe_msg: str,
    actor: str,
) -> None:
    """Ensure any non-terminal batch evidence/job records transition to failed safely."""
    def _apply(sess: Session) -> None:
        now = datetime.now(timezone.utc)
        for ev_id, job_id in evidence_job_pairs:
            ev = sess.query(EvidenceFile).filter(EvidenceFile.evidence_id == ev_id).first()
            if ev is not None and ev.status == "Processing":
                ev.status = "Processing failed"
                ev.error_message = safe_msg
                ev.plain_summary = f"Background analysis halted safely: {safe_msg}"
                ev.processing_progress = 100
                ev.processing_stage = "Failed safely"
            job = sess.query(JobStatus).filter(JobStatus.job_id == job_id).first()
            if job is not None and job.status in ACTIVE_JOB_STATUSES:
                job.status = "failed"
                job.progress = 100
                job.message = f"Processing failed: {safe_msg}"[:500]
                job.finished_at = now
        try:
            record_audit(
                sess,
                actor=actor,
                action="BACKGROUND_BATCH_FAILED",
                case_id=case_id,
                details={"error": safe_msg},
            )
        except Exception:
            pass
        sess.commit()

    try:
        db.rollback()
        _apply(db)
    except Exception:
        try:
            db.rollback()
        except Exception:
            pass
        bind = db.get_bind()
        FallbackSession = sessionmaker(autocommit=False, autoflush=False, bind=bind, future=True)
        fdb = FallbackSession()
        try:
            _apply(fdb)
        except Exception:
            fdb.rollback()
        finally:
            fdb.close()


def _run_background_batch(case_id: str, evidence_job_pairs: list[tuple[str, str]], actor: str) -> None:
    db = SessionLocal()
    try:
        settings = load_settings()
        for ev_id, job_id in evidence_job_pairs:
            try:
                ev = db.query(EvidenceFile).filter(EvidenceFile.evidence_id == ev_id).first()
                job = db.query(JobStatus).filter(JobStatus.job_id == job_id).first()
                if ev is not None:
                    process_evidence_file(db, ev, settings, actor=actor, job=job)
                elif job is not None and job.status not in {"completed", "failed"}:
                    job.status = "failed"
                    job.progress = 100
                    job.message = f"Evidence record '{ev_id}' was not found when starting background analysis."
                    job.finished_at = datetime.now(timezone.utc)
                    db.commit()
            except Exception as item_exc:
                safe_item_msg = sanitize_error_message(item_exc)
                _finalize_batch_failures(db, case_id, [(ev_id, job_id)], safe_item_msg, actor)

        try:
            correlate_case(db, case_id, actor=actor)
        except Exception as corr_exc:
            safe_corr_msg = sanitize_error_message(corr_exc)
            try:
                db.rollback()
                record_audit(
                    db,
                    actor=actor,
                    action="CASE_CORRELATION_FAILED",
                    case_id=case_id,
                    details={"error": safe_corr_msg},
                    commit=True,
                )
            except Exception:
                db.rollback()
    except BaseException as exc:
        safe_msg = sanitize_error_message(exc) if isinstance(exc, Exception) else f"Interrupted ({type(exc).__name__})"
        _finalize_batch_failures(db, case_id, evidence_job_pairs, safe_msg, actor)
        if not isinstance(exc, Exception):
            raise
    finally:
        db.close()


@router.get("/health")
def health_check(db: Session = Depends(get_db)) -> dict[str, Any]:
    settings = load_settings()
    return {
        "status": "ok",
        "service": "CASEWEAVE v2",
        "version": "2.0.0",
        "bind_host": settings.bind_host,
        "bind_port": settings.bind_port,
        "privacy_mode": "localhost_only_offline_capable",
        "database_mode": "staging" if IS_STAGING_DB else "main",
        "database_filename": DB_PATH.name,
        "case_count": db.query(func.count(Case.case_id)).scalar() or 0,
        "ai_provider": settings.ai_provider,
        "ollama": check_local_ollama_status(settings),
        "optional_tools": detect_optional_system_tools(),
    }


@router.get("/auth/session")
def auth_session(authorization: str | None = Header(default=None)) -> dict[str, Any]:
    settings = load_settings()
    user_info = verify_local_token(authorization.split(" ", 1)[1].strip()) if authorization and authorization.lower().startswith("bearer ") else None
    return {"auth_mode": settings.auth_mode, "active_investigator": (user_info or {}).get("n") or settings.active_investigator, "authenticated": bool(user_info) or settings.auth_mode == "demo"}


@router.post("/auth/login")
def login_local(payload: LoginRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    if not is_allowed_local_password(payload.password):
        raise AuthenticationError("Invalid local username or disallowed default credential.")
    user = db.query(User).filter(User.username == payload.username.strip().lower()).first()
    if not user or not verify_password(payload.password, user.password_hash, user.salt):
        raise AuthenticationError("Invalid local username or password.")
    token = issue_local_token(user.username, user.display_name, user.role)
    record_audit(db, actor=user.display_name, action="LOCAL_LOGIN", details={"username": user.username}, commit=True)
    return {"token": token, "username": user.username, "display_name": user.display_name}


@router.get("/settings")
def get_settings(_actor: str = Depends(get_actor)) -> dict[str, Any]:
    settings = load_settings()
    data = asdict(settings)
    data["ollama_status"] = check_local_ollama_status(settings)
    data["optional_tools"] = detect_optional_system_tools()
    return data


@router.patch("/settings")
def patch_settings(payload: SettingsUpdateRequest, db: Session = Depends(get_db), actor: str = Depends(get_actor)) -> dict[str, Any]:
    if payload.auth_mode == "local_login" and db.query(User).count() == 0:
        raise ValidationError(
            "Cannot enable local_login without a configured local user account. "
            "Set CASEWEAVE_V2_LOCAL_PASSWORD (non-default, min 8 chars) and restart before enabling local_login."
        )
    try:
        updated = update_settings(payload.model_dump(exclude_none=True))
    except ValueError as exc:
        raise ValidationError(str(exc)) from exc
    record_audit(db, actor=actor, action="SETTINGS_UPDATED", details={"keys": list(payload.model_dump(exclude_none=True).keys())}, commit=True)
    data = asdict(updated)
    data["ollama_status"] = check_local_ollama_status(updated)
    data["optional_tools"] = detect_optional_system_tools()
    return data


@router.get("/cases")
def list_cases(
    response: Response,
    search: str | None = Query(default=None),
    status: str | None = Query(default=None),
    db: Session = Depends(get_db),
    _actor: str = Depends(get_actor),
) -> list[dict[str, Any]]:
    _set_no_store(response)
    q = db.query(Case)
    if status and status != "all":
        q = q.filter(Case.status == status)
    if search:
        like = f"%{search.strip()}%"
        q = q.filter((Case.title.ilike(like)) | (Case.case_id.ilike(like)) | (Case.case_reference.ilike(like)) | (Case.description.ilike(like)))
    return [_serialize_case(c, db) for c in q.order_by(Case.updated_at.desc()).all()]


@router.post("/cases", status_code=201)
def create_case(payload: CaseCreateRequest, db: Session = Depends(get_db), actor: str = Depends(get_actor)) -> dict[str, Any]:
    raw_id = (payload.case_id or "").strip().upper()
    if raw_id:
        if not re.fullmatch(r"[A-Z0-9_-]{3,32}", raw_id):
            raise ValidationError("Case ID must contain 3-32 letters, numbers, dashes, or underscores.")
        if db.query(Case).filter(Case.case_id == raw_id).first():
            raise ValidationError(f"Case ID '{raw_id}' already exists.")
        case_id = raw_id
    else:
        cnt = db.query(func.count(Case.case_id)).scalar() or 0
        case_id = f"CASE-{cnt + 1:03d}"
        while db.query(Case).filter(Case.case_id == case_id).first():
            case_id = f"CASE-{uuid.uuid4().hex[:5].upper()}"

    case_obj = Case(
        case_id=case_id,
        title=payload.title.strip(),
        case_reference=payload.case_reference.strip(),
        description=payload.description.strip(),
        lead_investigator=(payload.lead_investigator or actor).strip(),
        status="active",
        is_demo=False,
    )
    db.add(case_obj)
    record_audit(db, actor=actor, action="CASE_CREATED", case_id=case_id, details={"title": case_obj.title, "ref": case_obj.case_reference})
    db.commit()
    db.refresh(case_obj)
    return _serialize_case(case_obj, db)


@router.get("/cases/{case_id}")
def get_case(case_id: str, response: Response, db: Session = Depends(get_db), _actor: str = Depends(get_actor)) -> dict[str, Any]:
    _set_no_store(response)
    c = db.query(Case).filter(Case.case_id == case_id).first()
    if not c:
        raise NotFoundError(f"Case '{case_id}' not found.")
    return _serialize_case(c, db)


@router.patch("/cases/{case_id}")
def update_case(case_id: str, payload: CaseUpdateRequest, db: Session = Depends(get_db), actor: str = Depends(get_actor)) -> dict[str, Any]:
    c = db.query(Case).filter(Case.case_id == case_id).first()
    if not c:
        raise NotFoundError(f"Case '{case_id}' not found.")
    for field_name in ("title", "case_reference", "description", "lead_investigator", "status"):
        val = getattr(payload, field_name)
        if val is not None:
            setattr(c, field_name, val.strip() if isinstance(val, str) else val)
    c.updated_at = datetime.now(timezone.utc)
    record_audit(db, actor=actor, action="CASE_UPDATED", case_id=case_id, details=payload.model_dump(exclude_none=True))
    db.commit()
    db.refresh(c)
    return _serialize_case(c, db)


@router.delete("/cases/{case_id}")
def delete_case(case_id: str, db: Session = Depends(get_db), actor: str = Depends(get_actor)) -> dict[str, str]:
    from ..intelligence.approach3.common import append_feedback_status_event, loads_json
    from ..models import FeedbackContextSession, InvestigatorFeedbackEntry

    c = db.query(Case).filter(Case.case_id == case_id).first()
    if not c:
        raise NotFoundError(f"Case '{case_id}' not found.")
    now = datetime.now(timezone.utc)
    title = c.title

    # Remove transient background processing jobs belonging to the deleted case.
    jobs_deleted = db.query(JobStatus).filter(JobStatus.case_id == case_id).delete(synchronize_session=False)

    # Tombstone FeedbackContextSession rows instead of deleting provenance or letting them appear active.
    tombstoned_contexts = 0
    ctx_rows = db.query(FeedbackContextSession).all()
    for ctx in ctx_rows:
        multi_ids = loads_json(ctx.explicit_multi_case_ids_json, [])
        matches_single = ctx.confirmed_case_id == case_id or ctx.ui_active_case_id == case_id
        matches_multi = case_id in multi_ids
        if not matches_single and not matches_multi:
            continue
        deleted_ids = loads_json(ctx.deleted_case_ids_json, [])
        if case_id not in deleted_ids:
            deleted_ids.append(case_id)
        ctx.deleted_case_ids_json = json.dumps(deleted_ids)
        if matches_multi and len(multi_ids) > 1 and not all(mid in deleted_ids for mid in multi_ids):
            ctx.context_state = "QUARANTINED"
            ctx.clarification_prompt = f"Referenced case '{case_id}' was deleted; multi-case context quarantined pending review."
            ctx.status_reason = f"Retained provenance: case '{case_id}' deleted on {now.isoformat()}."
        else:
            ctx.case_deleted = True
            ctx.case_deleted_at = now
            ctx.context_state = "ARCHIVED_CASE_DELETED"
            ctx.clarification_prompt = ""
            ctx.status_reason = f"Retained tombstone: case '{case_id}' deleted on {now.isoformat()}."
        tombstoned_contexts += 1

    # Tombstone InvestigatorFeedbackEntry rows and append an immutable lifecycle event.
    tombstoned_feedback = 0
    fb_rows = db.query(InvestigatorFeedbackEntry).all()
    for fb in fb_rows:
        fb_multi = loads_json(fb.multi_case_ids_json, [])
        matches = (
            fb.associated_case_id == case_id
            or fb.ui_case_id == case_id
            or fb.submitted_case_id == case_id
            or case_id in fb_multi
        )
        if not matches:
            continue
        old_status = fb.status
        fb.case_deleted = True
        fb.case_deleted_at = now
        fb.deleted_case_id = fb.deleted_case_id or case_id
        if fb.status != "case_deleted_archived":
            fb.status = "case_deleted_archived"
            append_feedback_status_event(
                db,
                feedback_id=fb.feedback_id,
                from_status=old_status,
                to_status="case_deleted_archived",
                validation_outcome=fb.validation_outcome,
                actor=actor,
                reason=f"Source case '{case_id}' deleted; feedback entry tombstoned for audit history and provenance.",
                details={"deleted_case_id": case_id},
            )
        tombstoned_feedback += 1

    db.delete(c)
    record_audit(
        db,
        actor=actor,
        action="CASE_DELETED",
        case_id=case_id,
        details={
            "title": title,
            "jobs_deleted": jobs_deleted,
            "feedback_contexts_tombstoned": tombstoned_contexts,
            "feedback_entries_tombstoned": tombstoned_feedback,
        },
    )
    db.commit()
    EvidenceVault.delete_case_files(case_id)
    return {"status": "deleted", "case_id": case_id}


@router.post("/demo/seed")
def seed_demo(db: Session = Depends(get_db), actor: str = Depends(get_actor)) -> dict[str, Any]:
    c = seed_synthetic_demo_case(db, load_settings(), actor=actor)
    return _serialize_case(c, db)


@router.get("/cases/{case_id}/summary")
def case_summary(case_id: str, response: Response, db: Session = Depends(get_db), _actor: str = Depends(get_actor)) -> dict[str, Any]:
    _set_no_store(response)
    if not db.query(Case).filter(Case.case_id == case_id).first():
        raise NotFoundError(f"Case '{case_id}' not found.")
    return get_case_overview_summary(db, case_id)


@router.get("/cases/{case_id}/search")
def case_search(case_id: str, q: str = Query(default=""), db: Session = Depends(get_db), _actor: str = Depends(get_actor)) -> dict[str, Any]:
    if not db.query(Case).filter(Case.case_id == case_id).first():
        raise NotFoundError(f"Case '{case_id}' not found.")
    return search_case_evidence(db, case_id, q)


@router.get("/cases/{case_id}/evidence")
def list_case_evidence(case_id: str, response: Response, db: Session = Depends(get_db), _actor: str = Depends(get_actor)) -> list[dict[str, Any]]:
    _set_no_store(response)
    if not db.query(Case).filter(Case.case_id == case_id).first():
        raise NotFoundError(f"Case '{case_id}' not found.")
    return [_serialize_evidence(ef) for ef in db.query(EvidenceFile).filter(EvidenceFile.case_id == case_id).order_by(EvidenceFile.uploaded_at.desc()).all()]


@router.post("/cases/{case_id}/evidence/upload")
async def upload_evidence_files(
    case_id: str,
    background_tasks: BackgroundTasks,
    files: list[UploadFile] = File(...),
    auto_analyze: bool = Query(default=False),
    sync: bool = Query(default=False),
    db: Session = Depends(get_db),
    actor: str = Depends(get_actor),
) -> dict[str, Any]:
    case_obj = db.query(Case).filter(Case.case_id == case_id).first()
    if not case_obj:
        raise NotFoundError(f"Case '{case_id}' not found.")
    settings = load_settings()
    uploaded_items: list[dict[str, Any]] = []
    upload_errors: list[dict[str, str]] = []
    batch_pairs: list[tuple[str, str]] = []

    for upload in files:
        raw_name = upload.filename or "unnamed_evidence.bin"
        display_name = raw_name.replace("\\", "/").split("/")[-1] or raw_name
        ev_id = f"EVD-{uuid.uuid4().hex[:8].upper()}"
        try:
            vault_info = await EvidenceVault.ingest_upload_stream(upload, case_id=case_id, evidence_id=ev_id, max_upload_bytes=settings.max_upload_bytes)
            ident = identify_file(Path(str(vault_info["working_copy_path"])), original_filename=display_name)
            dup = db.query(EvidenceFile).filter(EvidenceFile.case_id == case_id, EvidenceFile.sha256_hash == str(vault_info["sha256_hash"])).first()
            ef = EvidenceFile(
                evidence_id=ev_id,
                case_id=case_id,
                original_filename=display_name,
                original_relative_path=str(vault_info["original_relative_path"]),
                safe_filename=str(vault_info["safe_filename"]),
                stored_vault_path=str(vault_info["stored_vault_path"]),
                working_copy_path=str(vault_info["working_copy_path"]),
                file_size=int(vault_info["file_size"]),
                sha256_hash=str(vault_info["sha256_hash"]),
                declared_extension=ident.declared_extension,
                detected_mime=ident.detected_mime,
                detected_format=ident.detected_format,
                magic_signature=ident.magic_signature,
                extension_mismatch=ident.extension_mismatch,
                status="Identified",
                plain_summary=f"Identified as {ident.detected_format.upper()}; ready for analysis.",
                uploaded_by=actor,
                acquired_at=datetime.now(timezone.utc),
                is_duplicate_of=dup.evidence_id if dup else None,
                is_synthetic=case_obj.is_demo,
                processing_progress=5,
                processing_stage="Ready to analyse",
            )
            db.add(ef)
            db.flush()
            record_custody_event(
                db,
                case_id=case_id,
                evidence_id=ev_id,
                event_action="ACQUIRED_AND_SEALED",
                actor=actor,
                sha256_observed=str(vault_info["sha256_hash"]),
                integrity_matched=True,
                notes=f"Streamed '{display_name}' ({vault_info['file_size']} B) into read-only vault and separate working copy.",
            )
            job_id = f"JOB-{ev_id}"
            if auto_analyze:
                db.add(JobStatus(job_id=job_id, case_id=case_id, evidence_id=ev_id, job_type="evidence_extraction", status="queued", progress=5, message=f"Queued {display_name}"))
                batch_pairs.append((ev_id, job_id))
            record_audit(db, actor=actor, action="EVIDENCE_UPLOADED", case_id=case_id, evidence_id=ev_id, details={"filename": display_name, "size": vault_info["file_size"], "format": ident.detected_format})
            db.commit()
            db.refresh(ef)
            uploaded_items.append(_serialize_evidence(ef))
        except Exception as exc:
            db.rollback()
            upload_errors.append({"filename": display_name, "error": sanitize_error_message(exc)})
        finally:
            await upload.close()

    if auto_analyze and batch_pairs:
        if sync:
            _run_background_batch(case_id, batch_pairs, actor)
            db.expire_all()
            uploaded_items = [_serialize_evidence(db.query(EvidenceFile).filter(EvidenceFile.evidence_id == it["evidence_id"]).first()) for it in uploaded_items]  # type: ignore[arg-type]
        else:
            background_tasks.add_task(_run_background_batch, case_id, batch_pairs, actor)

    return {"uploaded": uploaded_items, "errors": upload_errors, "queued_jobs": [j for _, j in batch_pairs] if not sync else []}


@router.post("/cases/{case_id}/analyze-pending")
def analyze_pending_evidence(
    case_id: str,
    background_tasks: BackgroundTasks,
    sync: bool = Query(default=False),
    db: Session = Depends(get_db),
    actor: str = Depends(get_actor),
) -> dict[str, Any]:
    if not db.query(Case).filter(Case.case_id == case_id).first():
        raise NotFoundError(f"Case '{case_id}' not found.")
    pending = db.query(EvidenceFile).filter(EvidenceFile.case_id == case_id, EvidenceFile.status.in_(["Uploaded", "Identified"])).all()
    if not pending:
        active_jobs = _active_jobs_for_case(db, case_id)
        if active_jobs:
            return {"status": "already_running", "jobs": [j.job_id for j in active_jobs], "processed": 0}
        return {"status": "no_pending", "jobs": [], "processed": 0}
    pairs, skipped_active_jobs = _queue_evidence_jobs(
        db,
        case_id,
        pending,
        job_type="evidence_analysis",
        initial_progress=5,
    )
    db.commit()
    if not pairs:
        if skipped_active_jobs:
            return {"status": "already_running", "jobs": skipped_active_jobs, "processed": 0}
        return {"status": "no_pending", "jobs": [], "processed": 0}
    if sync:
        _run_background_batch(case_id, pairs, actor)
        return {"status": "completed", "processed": len(pairs), "jobs": [j for _, j in pairs]}
    background_tasks.add_task(_run_background_batch, case_id, pairs, actor)
    return {"status": "queued", "jobs": [j for _, j in pairs]}


@router.post("/cases/{case_id}/analyze")
def trigger_case_analysis(case_id: str, background_tasks: BackgroundTasks, sync: bool = Query(default=False), db: Session = Depends(get_db), actor: str = Depends(get_actor)) -> dict[str, Any]:
    if not db.query(Case).filter(Case.case_id == case_id).first():
        raise NotFoundError(f"Case '{case_id}' not found.")
    files = db.query(EvidenceFile).filter(EvidenceFile.case_id == case_id).all()
    pairs, skipped_active_jobs = _queue_evidence_jobs(
        db,
        case_id,
        files,
        job_type="evidence_reanalysis",
        initial_progress=0,
    )
    db.commit()
    if not pairs:
        if skipped_active_jobs:
            return {"status": "already_running", "jobs": skipped_active_jobs, "processed": 0}
        return {"status": "completed" if sync else "no_pending", "jobs": [], "processed": 0}
    if sync:
        _run_background_batch(case_id, pairs, actor)
        return {"status": "completed", "processed": len(pairs), "jobs": [j for _, j in pairs]}
    background_tasks.add_task(_run_background_batch, case_id, pairs, actor)
    return {"status": "queued", "jobs": [j for _, j in pairs]}


@router.post("/evidence/{evidence_id}/analyze")
def analyze_single_evidence(evidence_id: str, db: Session = Depends(get_db), actor: str = Depends(get_actor)) -> dict[str, Any]:
    ev = db.query(EvidenceFile).filter(EvidenceFile.evidence_id == evidence_id).first()
    if not ev:
        raise NotFoundError(f"Evidence '{evidence_id}' not found.")
    active_job = (
        db.query(JobStatus)
        .filter(JobStatus.evidence_id == evidence_id, JobStatus.status.in_(list(ACTIVE_JOB_STATUSES)))
        .first()
    )
    if active_job is not None or is_evidence_actively_executing(evidence_id):
        raise ConflictError(f"Evidence '{evidence_id}' already has an active analysis job in progress.")
    job = JobStatus(
        job_id=f"JOB-{ev.evidence_id}-{uuid.uuid4().hex[:6]}",
        case_id=ev.case_id,
        evidence_id=ev.evidence_id,
        job_type="single_evidence_analysis",
        status="queued",
        progress=5,
        message=f"Queued {ev.original_filename}",
    )
    db.add(job)
    db.commit()
    process_evidence_file(db, ev, load_settings(), actor=actor, job=job)
    try:
        correlate_case(db, ev.case_id, actor=actor)
    except Exception as corr_exc:
        db.rollback()
        record_audit(
            db,
            actor=actor,
            action="CASE_CORRELATION_FAILED",
            case_id=ev.case_id,
            evidence_id=ev.evidence_id,
            details={"error": sanitize_error_message(corr_exc)},
            commit=True,
        )
    db.refresh(ev)
    return _serialize_evidence(ev, include_text=True)


@router.get("/cases/{case_id}/jobs")
def list_case_jobs(case_id: str, response: Response, db: Session = Depends(get_db), _actor: str = Depends(get_actor)) -> list[dict[str, Any]]:
    _set_no_store(response)
    if not db.query(Case).filter(Case.case_id == case_id).first():
        raise NotFoundError(f"Case '{case_id}' not found.")
    active_jobs = _active_jobs_for_case(db, case_id)
    active_ids = {j.job_id for j in active_jobs}
    recent_q = db.query(JobStatus).filter(JobStatus.case_id == case_id)
    if active_ids:
        recent_q = recent_q.filter(~JobStatus.job_id.in_(list(active_ids)))
    recent_jobs = (
        recent_q.order_by(JobStatus.finished_at.desc(), JobStatus.started_at.desc(), JobStatus.job_id.desc())
        .limit(50)
        .all()
    )
    ordered = list(active_jobs) + list(recent_jobs)
    return [
        {
            "job_id": j.job_id,
            "evidence_id": j.evidence_id,
            "status": j.status,
            "progress": j.progress,
            "message": j.message,
            "started_at": j.started_at.isoformat() if j.started_at else None,
            "finished_at": j.finished_at.isoformat() if j.finished_at else None,
        }
        for j in ordered
    ]


@router.get("/evidence/{evidence_id}")
def get_evidence_details(evidence_id: str, response: Response, db: Session = Depends(get_db), actor: str = Depends(get_actor)) -> dict[str, Any]:
    _set_no_store(response)
    ef = db.query(EvidenceFile).filter(EvidenceFile.evidence_id == evidence_id).first()
    if not ef:
        raise NotFoundError(f"Evidence '{evidence_id}' not found.")
    if ef.status not in NON_TERMINAL_EVIDENCE_STATUSES or not is_evidence_actively_executing(evidence_id):
        try:
            ef.last_accessed_at = datetime.now(timezone.utc)
            ef.access_count = int(getattr(ef, "access_count", 0) or 0) + 1
            record_custody_event(db, case_id=ef.case_id, evidence_id=evidence_id, event_action="EVIDENCE_VIEWED", actor=actor, sha256_observed=ef.sha256_hash, notes="Evidence inspector opened.")
            db.commit()
            db.refresh(ef)
        except OperationalError:
            db.rollback()
            ef = db.query(EvidenceFile).filter(EvidenceFile.evidence_id == evidence_id).first() or ef
    entities = db.query(Entity).filter(Entity.case_id == ef.case_id).all()
    ent_map = {e.entity_id: e for e in entities}
    related_events = db.query(InvestigationEvent).filter(InvestigationEvent.source_evidence_id == evidence_id).order_by(InvestigationEvent.sort_key.asc()).all()
    related_entities = [{"entity_id": e.entity_id, "entity_type": e.entity_type, "display_label": e.display_label, "mention_count": e.mention_count} for e in entities if evidence_id in json.loads(e.source_evidence_ids_json or "[]")]
    history = db.query(AuditLog).filter(AuditLog.evidence_id == evidence_id).order_by(AuditLog.created_at.desc()).limit(50).all()
    custody = db.query(EvidenceCustodyEvent).filter(EvidenceCustodyEvent.evidence_id == evidence_id).order_by(EvidenceCustodyEvent.created_at.desc(), EvidenceCustodyEvent.custody_id.desc()).limit(50).all()
    payload = _serialize_evidence(ef, include_text=True)
    payload["related_events"] = [_serialize_event(ev, ent_map) for ev in related_events]
    payload["related_entities"] = related_entities
    payload["analysis_history"] = [{"log_id": h.log_id, "actor": h.actor, "action": h.action, "details": json.loads(h.details_json or "{}"), "created_at": h.created_at.isoformat() if h.created_at else None} for h in history]
    payload["custody_events"] = [{"custody_id": c.custody_id, "event_action": c.event_action, "actor": c.actor, "sha256_observed": c.sha256_observed, "integrity_matched": c.integrity_matched, "notes": c.notes, "created_at": c.created_at.isoformat() if c.created_at else None} for c in custody]
    return payload


@router.get("/evidence/{evidence_id}/custody")
def get_evidence_custody(evidence_id: str, db: Session = Depends(get_db), _actor: str = Depends(get_actor)) -> dict[str, Any]:
    ef = db.query(EvidenceFile).filter(EvidenceFile.evidence_id == evidence_id).first()
    if not ef:
        raise NotFoundError(f"Evidence '{evidence_id}' not found.")
    custody = db.query(EvidenceCustodyEvent).filter(EvidenceCustodyEvent.evidence_id == evidence_id).order_by(EvidenceCustodyEvent.created_at.asc(), EvidenceCustodyEvent.custody_id.asc()).all()
    return {
        "evidence_id": ef.evidence_id,
        "original_filename": ef.original_filename,
        "sha256_hash": ef.sha256_hash,
        "acquired_at": ef.acquired_at.isoformat() if getattr(ef, "acquired_at", None) else (ef.uploaded_at.isoformat() if ef.uploaded_at else None),
        "uploaded_at": ef.uploaded_at.isoformat() if ef.uploaded_at else None,
        "analyzed_at": ef.analyzed_at.isoformat() if ef.analyzed_at else None,
        "pre_hash_verified": bool(getattr(ef, "pre_hash_verified", False)),
        "post_hash_verified": bool(getattr(ef, "post_hash_verified", False)),
        "last_accessed_at": ef.last_accessed_at.isoformat() if getattr(ef, "last_accessed_at", None) else None,
        "access_count": int(getattr(ef, "access_count", 0) or 0),
        "legal_note": "SHA-256 verification confirms stored files remain bit-identical to the uploaded copy; it does not independently certify external legal chain-of-custody.",
        "events": [{"custody_id": c.custody_id, "event_action": c.event_action, "actor": c.actor, "sha256_observed": c.sha256_observed, "integrity_matched": c.integrity_matched, "notes": c.notes, "created_at": c.created_at.isoformat() if c.created_at else None} for c in custody],
    }


@router.post("/evidence/{evidence_id}/verify-hash")
def verify_evidence_hash(evidence_id: str, db: Session = Depends(get_db), actor: str = Depends(get_actor)) -> dict[str, Any]:
    ef = db.query(EvidenceFile).filter(EvidenceFile.evidence_id == evidence_id).first()
    if not ef:
        raise NotFoundError(f"Evidence '{evidence_id}' not found.")
    res = EvidenceVault.verify_integrity(ef.stored_vault_path, ef.sha256_hash)
    record_custody_event(db, case_id=ef.case_id, evidence_id=evidence_id, event_action="MANUAL_HASH_VERIFICATION", actor=actor, sha256_observed=str(res.get("current_hash") or ""), integrity_matched=bool(res["matches"]), notes=str(res.get("warning") or "Vault SHA-256 verified."))
    record_audit(db, actor=actor, action="HASH_INTEGRITY_VERIFIED", case_id=ef.case_id, evidence_id=evidence_id, details={"matches": res["matches"]}, commit=True)
    return res


_SAFE_INLINE_IMAGE_MIMES = frozenset({"image/jpeg", "image/jpg", "image/png", "image/webp", "image/bmp", "image/gif"})


@router.get("/evidence/{evidence_id}/download")
def download_vault_evidence(evidence_id: str, inline: bool = Query(default=False), db: Session = Depends(get_db), actor: str = Depends(get_actor)) -> FileResponse:
    ef = db.query(EvidenceFile).filter(EvidenceFile.evidence_id == evidence_id).first()
    if not ef:
        raise NotFoundError(f"Evidence '{evidence_id}' not found.")
    vp = Path(ef.stored_vault_path)
    if vp.is_symlink() or not vp.exists() or not vp.is_file():
        raise NotFoundError("Vault original missing on disk.")
    try:
        vault_root = vault_core.VAULT_DIR.resolve()
        vp_resolved = vp.resolve()
        vp_resolved.relative_to(vault_root)
    except (OSError, ValueError):
        raise NotFoundError("Vault original path outside managed vault directory.")
    ef.last_accessed_at = datetime.now(timezone.utc)
    ef.access_count = int(getattr(ef, "access_count", 0) or 0) + 1
    record_custody_event(db, case_id=ef.case_id, evidence_id=evidence_id, event_action="EVIDENCE_DOWNLOADED", actor=actor, sha256_observed=ef.sha256_hash, notes=f"Original vault file accessed (inline={inline}).")
    db.commit()
    safe_dl, _ = sanitize_filename(ef.original_filename)
    media = (ef.detected_mime or "application/octet-stream").split(";", 1)[0].strip().lower() or "application/octet-stream"
    allow_inline = bool(inline and media in _SAFE_INLINE_IMAGE_MIMES)
    disp = "inline" if allow_inline else "attachment"
    return FileResponse(
        path=str(vp_resolved),
        media_type=media,
        filename=safe_dl,
        headers={
            "Content-Disposition": f'{disp}; filename="{safe_dl}"',
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
        },
    )


_SAFE_FRAME_FILENAME_RE = re.compile(r"^frame_\d{2,4}_\d+(?:\.\d+)?s\.png$")


@router.get("/evidence/{evidence_id}/frames/{frame_file}")
def get_extracted_video_frame(
    evidence_id: str,
    frame_file: str,
    db: Session = Depends(get_db),
    _actor: str = Depends(get_actor),
) -> FileResponse:
    ef = db.query(EvidenceFile).filter(EvidenceFile.evidence_id == evidence_id).first()
    if not ef:
        raise NotFoundError(f"Evidence '{evidence_id}' not found.")
    if not _SAFE_FRAME_FILENAME_RE.fullmatch(frame_file):
        raise ValidationError("Invalid video frame filename.")
    try:
        meta = json.loads(ef.metadata_json or "{}")
    except Exception:
        meta = {}
    sampled = meta.get("sampled_frames")
    allowed_names = {
        str(item.get("frame_file"))
        for item in (sampled if isinstance(sampled, list) else [])
        if isinstance(item, dict) and item.get("frame_file")
    }
    if frame_file not in allowed_names:
        raise NotFoundError(f"Frame '{frame_file}' is not registered for evidence '{evidence_id}'.")
    if not ef.working_copy_path or not str(ef.working_copy_path).strip():
        raise NotFoundError(f"Working copy unavailable for evidence '{evidence_id}'.")
    frames_dir = Path(ef.working_copy_path).parent / "sampled_frames"
    if frames_dir.is_symlink():
        raise NotFoundError(f"Frame '{frame_file}' not found on disk.")
    safe_target = ensure_safe_child_path(frames_dir, frame_file)
    if (
        not safe_target.exists()
        or not safe_target.is_file()
        or safe_target.is_symlink()
        or safe_target.resolve().parent != frames_dir.resolve()
    ):
        raise NotFoundError(f"Frame '{frame_file}' not found on disk.")
    with safe_target.open("rb") as fh:
        sig = fh.read(8)
    if sig != b"\x89PNG\r\n\x1a\n":
        raise NotFoundError(f"Frame '{frame_file}' is not a valid extracted PNG image.")
    return FileResponse(
        path=str(safe_target),
        media_type="image/png",
        filename=frame_file,
        headers={
            "Content-Disposition": f'inline; filename="{frame_file}"',
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
        },
    )


@router.get("/cases/{case_id}/timeline")
def get_case_timeline(
    case_id: str,
    evidence_type: str | None = Query(default=None),
    event_type: str | None = Query(default=None),
    entity_id: str | None = Query(default=None),
    certainty: str | None = Query(default=None),
    search: str | None = Query(default=None),
    missing_only: bool = Query(default=False),
    uncertain_only: bool = Query(default=False),
    window_start: str | None = Query(default=None),
    window_end: str | None = Query(default=None),
    db: Session = Depends(get_db),
    _actor: str = Depends(get_actor),
) -> dict[str, Any]:
    from ..intelligence.timeline_intelligence import build_timeline_intelligence

    if not db.query(Case).filter(Case.case_id == case_id).first():
        raise NotFoundError(f"Case '{case_id}' not found.")
    ev_files = {ef.evidence_id: ef for ef in db.query(EvidenceFile).filter(EvidenceFile.case_id == case_id).all()}
    ent_map = {e.entity_id: e for e in db.query(Entity).filter(Entity.case_id == case_id).all()}
    findings = db.query(AnomalyFinding).filter(AnomalyFinding.case_id == case_id).all()
    contradictions = db.query(ContradictionRecord).filter(ContradictionRecord.case_id == case_id).all()
    reviews = db.query(InvestigatorReview).filter(InvestigatorReview.case_id == case_id, InvestigatorReview.target_type == "timeline_event").all()
    flagged_ev_ids = {eid for f in findings for eid in json.loads(f.supporting_evidence_ids_json or "[]") if f.severity in {"High priority", "Medium priority"}}
    events = db.query(InvestigationEvent).filter(InvestigationEvent.case_id == case_id).order_by(InvestigationEvent.sort_key.asc(), InvestigationEvent.event_id.asc()).all()

    intel = build_timeline_intelligence(
        events,
        ev_files,
        ent_map,
        contradictions,
        reviews,
        window_start=window_start,
        window_end=window_end,
    )
    enrichments = intel["enrichments"]

    filtered = []
    for ev in events:
        sf = ev_files.get(ev.source_evidence_id)
        if evidence_type and evidence_type != "all" and (not sf or sf.detected_format != evidence_type):
            continue
        if event_type and event_type != "all" and ev.event_type != event_type:
            continue
        if missing_only and not ev.is_missing_timestamp:
            continue
        if entity_id and entity_id not in json.loads(ev.entities_json or "[]"):
            continue
        enr = enrichments[ev.event_id]
        if certainty and certainty != "all" and enr["timestamp_certainty"] != certainty:
            continue
        warns = json.loads(ev.warnings_json or "[]")
        is_uncertain = (
            ev.is_missing_timestamp
            or ev.timezone_info == "UNKNOWN"
            or bool(warns)
            or bool(enr["uncertainty_reasons"])
            or ev.source_evidence_id in flagged_ev_ids
        )
        if uncertain_only and not is_uncertain:
            continue
        if search:
            q = search.strip().lower()
            if q not in f"{ev.description} {ev.location or ''} {ev.source_evidence_id} {ev.source_location}".lower():
                continue
        item = _serialize_event(ev, ent_map)
        item["source_filename"] = sf.original_filename if sf else ev.source_evidence_id
        item["source_format"] = sf.detected_format if sf else "unknown"
        item["is_uncertain"] = is_uncertain
        item.update(enr)
        filtered.append(item)

    return {
        "events": filtered,
        "total": len(filtered),
        "missing_timestamp_count": sum(1 for e in filtered if e["is_missing_timestamp"]),
        "uncertain_count": sum(1 for e in filtered if e["is_uncertain"]),
        "available_formats": sorted({ef.detected_format for ef in ev_files.values()}),
        "available_event_types": sorted({ev.event_type for ev in events}),
        "certainty_counts": intel["certainty_counts"],
        "duplicate_groups": intel["duplicate_groups"],
        "cross_evidence_correlations": intel["cross_evidence_correlations"],
        "timeline_conflicts": intel["timeline_conflicts"],
        "timeline_uncertainties": intel["timeline_uncertainties"],
        "out_of_window_events": intel["out_of_window_events"],
    }


@router.get("/cases/{case_id}/entities")
def list_case_entities(case_id: str, entity_type: str | None = Query(default=None), db: Session = Depends(get_db), _actor: str = Depends(get_actor)) -> dict[str, Any]:
    from ..intelligence.entity_extractor import classify_entity_epistemic_state

    if not db.query(Case).filter(Case.case_id == case_id).first():
        raise NotFoundError(f"Case '{case_id}' not found.")
    q = db.query(Entity).filter(Entity.case_id == case_id)
    if entity_type and entity_type != "all":
        q = q.filter(Entity.entity_type == entity_type)
    ents = q.order_by(Entity.mention_count.desc()).all()
    props = db.query(EntityResolutionProposal).filter(EntityResolutionProposal.case_id == case_id).all()
    ev_files = {ef.evidence_id: ef.original_filename for ef in db.query(EvidenceFile).filter(EvidenceFile.case_id == case_id).all()}

    confirmed_ids: set[str] = set()
    pending_ids: set[str] = set()
    for p in props:
        if p.status == "confirmed_same":
            confirmed_ids.update((p.entity_a_id, p.entity_b_id))
        elif p.status == "pending":
            pending_ids.update((p.entity_a_id, p.entity_b_id))

    ent_out: list[dict[str, Any]] = []
    cross_corr: list[dict[str, Any]] = []
    ent_by_id = {e.entity_id: e for e in ents}
    for e in ents:
        try:
            meta = json.loads(e.metadata_json or "{}")
        except Exception:
            meta = {}
        src_ids = [eid for eid in json.loads(e.source_evidence_ids_json or "[]") if eid in ev_files]
        src_files = [{"evidence_id": eid, "filename": ev_files[eid]} for eid in src_ids]
        provs = meta.get("provenance_records") if isinstance(meta.get("provenance_records"), list) else []
        state = classify_entity_epistemic_state(
            e.entity_type,
            e.value,
            e.normalized_value,
            meta,
            has_confirmed_match=e.entity_id in confirmed_ids,
            has_pending_match=e.entity_id in pending_ids,
        )
        row = {
            "entity_id": e.entity_id,
            "case_id": e.case_id,
            "entity_type": e.entity_type,
            "original_value": e.value,
            "normalized_value": e.normalized_value,
            "display_label": e.display_label,
            "mention_count": e.mention_count,
            "first_seen": e.first_seen,
            "last_seen": e.last_seen,
            "source_evidence_ids": src_ids,
            "source_files": src_files,
            "extraction_method": meta.get("extraction_method") or (provs[0].get("extraction_method") if provs else "unknown"),
            "provenance": meta.get("origin") or (provs[0].get("origin") if provs else "direct_source"),
            "supporting_excerpt": meta.get("excerpt") or (provs[0].get("excerpt") if provs else ""),
            "provenance_records": provs[:25],
            "epistemic_class": state["epistemic_class"],
            "verification_status": state["verification_status"],
            "confidence": state["confidence"],
            "confidence_basis": state["confidence_basis"],
        }
        ent_out.append(row)
        if len(src_ids) >= 2:
            cross_corr.append({
                "entity_id": e.entity_id,
                "entity_type": e.entity_type,
                "original_value": e.value,
                "normalized_value": e.normalized_value,
                "source_evidence_ids": src_ids,
                "source_files": src_files,
                "supporting_records": provs[:25],
                "verification_status": state["verification_status"],
                "relationship_note": (
                    "Shared phone identifier across sources; does not prove common ownership without verification."
                    if e.entity_type == "phone"
                    else "Shared identifier across sources; requires investigator verification before inferring identity or ownership."
                ),
            })

    prop_out = []
    for p in props:
        ea, eb = ent_by_id.get(p.entity_a_id), ent_by_id.get(p.entity_b_id)
        prop_out.append({
            "proposal_id": p.proposal_id,
            "entity_a_id": p.entity_a_id,
            "entity_b_id": p.entity_b_id,
            "entity_a_label": p.entity_a_label,
            "entity_b_label": p.entity_b_label,
            "entity_a_normalized": ea.normalized_value if ea else None,
            "entity_b_normalized": eb.normalized_value if eb else None,
            "entity_type": p.entity_type,
            "similarity_score": p.similarity_score,
            "confidence_basis": "calibrated_similarity",
            "match_classification": "investigator_verified" if p.status == "confirmed_same" else ("rejected_distinct" if p.status == "rejected_distinct" else "unverified_match"),
            "reason": p.reason,
            "status": p.status,
            "reviewed_by": p.reviewed_by,
        })

    return {
        "entities": ent_out,
        "resolution_proposals": prop_out,
        "cross_evidence_correlations": cross_corr,
    }


@router.post("/cases/{case_id}/entities/proposals/{proposal_id}/review")
def review_entity_proposal(case_id: str, proposal_id: str, payload: EntityProposalReviewRequest, db: Session = Depends(get_db), actor: str = Depends(get_actor)) -> dict[str, Any]:
    prop = db.query(EntityResolutionProposal).filter(EntityResolutionProposal.case_id == case_id, EntityResolutionProposal.proposal_id == proposal_id).first()
    if not prop:
        raise NotFoundError(f"Proposal '{proposal_id}' not found.")
    prev = prop.status
    prop.status, prop.notes, prop.reviewed_by, prop.reviewed_at = payload.status, payload.notes, actor, datetime.now(timezone.utc)
    db.add(
        InvestigatorReview(
            review_id=f"REV-{uuid.uuid4().hex[:8].upper()}",
            case_id=case_id,
            target_type="entity_proposal",
            target_id=proposal_id,
            decision=payload.status,
            notes=payload.notes,
            reviewer=actor,
            previous_status=prev,
            new_status=payload.status,
            is_investigator_approved=payload.status == "confirmed_same",
        )
    )
    record_audit(db, actor=actor, action="ENTITY_RESOLUTION_REVIEWED", case_id=case_id, details={"proposal_id": proposal_id, "status": payload.status})
    db.commit()
    correlate_case(db, case_id, actor=actor)
    return {"proposal_id": prop.proposal_id, "status": prop.status}


@router.get("/cases/{case_id}/graph")
def get_case_graph(
    case_id: str,
    include_evidence: bool = Query(default=True),
    origin: str | None = Query(default=None),
    entity_type: str | None = Query(default=None),
    relationship_type: str | None = Query(default=None),
    evidence_id: str | None = Query(default=None),
    include_cooccurrence: bool = Query(default=True),
    search: str | None = Query(default=None),
    db: Session = Depends(get_db),
    _actor: str = Depends(get_actor),
) -> dict[str, Any]:
    if not db.query(Case).filter(Case.case_id == case_id).first():
        raise NotFoundError(f"Case '{case_id}' not found.")
    return export_cytoscape_graph(
        db,
        case_id,
        include_evidence_nodes=include_evidence,
        origin_filter=origin,
        entity_type_filter=entity_type,
        relationship_type_filter=relationship_type,
        evidence_id_filter=evidence_id,
        include_cooccurrence=include_cooccurrence,
        search=search,
    )


@router.get("/cases/{case_id}/anomalies")
def list_case_anomalies(
    case_id: str,
    severity: str | None = Query(default=None),
    verification_status: str | None = Query(default=None),
    category: str | None = Query(default=None),
    db: Session = Depends(get_db),
    _actor: str = Depends(get_actor),
) -> list[dict[str, Any]]:
    if not db.query(Case).filter(Case.case_id == case_id).first():
        raise NotFoundError(f"Case '{case_id}' not found.")
    q = db.query(AnomalyFinding).filter(AnomalyFinding.case_id == case_id)
    if severity and severity != "all":
        q = q.filter(AnomalyFinding.severity == severity)
    if verification_status and verification_status != "all":
        q = q.filter(AnomalyFinding.verification_status == verification_status)
    if category and category != "all":
        q = q.filter(AnomalyFinding.category == category)
    findings = q.all()
    order = {"High priority": 0, "Medium priority": 1, "Requires verification": 2, "Low priority": 3, "Information": 4}
    findings.sort(key=lambda f: order.get(f.severity, 5))
    return [_serialize_finding(f) for f in findings]


@router.post("/cases/{case_id}/anomalies/detect")
def rerun_anomaly_detection(case_id: str, db: Session = Depends(get_db), actor: str = Depends(get_actor)) -> list[dict[str, Any]]:
    if not db.query(Case).filter(Case.case_id == case_id).first():
        raise NotFoundError(f"Case '{case_id}' not found.")
    findings = detect_case_anomalies(db, case_id)
    record_audit(db, actor=actor, action="ANOMALIES_DETECTED", case_id=case_id, details={"count": len(findings)})
    db.commit()
    order = {"High priority": 0, "Medium priority": 1, "Requires verification": 2, "Low priority": 3, "Information": 4}
    findings.sort(key=lambda f: order.get(f.severity, 5))
    return [_serialize_finding(f) for f in findings]


def _apply_anomaly_review(
    db: Session,
    *,
    finding_id: str,
    expected_case_id: str | None,
    payload: AnomalyReviewRequest,
    actor: str,
) -> dict[str, Any]:
    finding_id_clean = (finding_id or "").strip()
    if not finding_id_clean:
        raise ValidationError("Anomaly finding identifier cannot be empty.")

    case_scope = expected_case_id.strip() if expected_case_id and expected_case_id.strip() else None
    if payload.case_id and payload.case_id.strip():
        body_case = payload.case_id.strip()
        if case_scope is not None and body_case != case_scope:
            raise ValidationError("Case identifier mismatch between route and request payload.")
        case_scope = body_case

    if case_scope is not None:
        if not db.query(Case).filter(Case.case_id == case_scope).first():
            raise NotFoundError(f"Case '{case_scope}' not found.")

    finding = db.query(AnomalyFinding).filter(AnomalyFinding.finding_id == finding_id_clean).first()
    if not finding:
        raise NotFoundError(f"Finding '{finding_id_clean}' not found.")
    if case_scope is not None and finding.case_id != case_scope:
        raise NotFoundError(f"Finding '{finding_id_clean}' does not belong to case '{case_scope}'.")

    notes_clean = (payload.investigator_notes or "").strip()
    if payload.verification_status == "Rejected" and not notes_clean:
        raise ValidationError("Rejecting or dismissing a finding requires a non-empty reason.")

    prev_status = finding.verification_status
    prev_raw_notes = finding.investigator_notes
    prev_notes_clean = (prev_raw_notes or "").strip()
    prev_rev_iso = finding.reviewed_at.isoformat() if finding.reviewed_at else None

    if payload.expected_status is not None and prev_status != payload.expected_status:
        raise ConflictError(
            f"Finding '{finding_id_clean}' was already updated to '{prev_status}' by {finding.reviewed_by or 'another investigator'}. Refresh before submitting."
        )
    if payload.expected_reviewed_at is not None and prev_rev_iso != payload.expected_reviewed_at:
        raise ConflictError(
            f"Finding '{finding_id_clean}' was updated by {finding.reviewed_by or 'another investigator'} since you loaded this page. Refresh before submitting."
        )
    if prev_status == payload.verification_status and prev_notes_clean == notes_clean:
        raise ConflictError(
            f"Duplicate review submission ignored: finding '{finding_id_clean}' is already '{prev_status}' with identical notes."
        )

    now = datetime.now(timezone.utc)
    update_filters = [
        AnomalyFinding.finding_id == finding_id_clean,
        AnomalyFinding.case_id == finding.case_id,
        AnomalyFinding.verification_status == prev_status,
    ]
    if prev_raw_notes is None:
        update_filters.append(AnomalyFinding.investigator_notes.is_(None))
    else:
        update_filters.append(AnomalyFinding.investigator_notes == prev_raw_notes)

    try:
        updated_rows = (
            db.query(AnomalyFinding)
            .filter(*update_filters)
            .update(
                {
                    AnomalyFinding.verification_status: payload.verification_status,
                    AnomalyFinding.investigator_notes: notes_clean,
                    AnomalyFinding.reviewed_by: actor,
                    AnomalyFinding.reviewed_at: now,
                },
                synchronize_session=False,
            )
        )
        if updated_rows != 1:
            db.rollback()
            raise ConflictError(
                f"Concurrent update detected on finding '{finding_id_clean}'. Refresh and verify the latest status before retrying."
            )

        db.add(
            InvestigatorReview(
                review_id=f"REV-{uuid.uuid4().hex[:8].upper()}",
                case_id=finding.case_id,
                target_type="finding",
                target_id=finding_id_clean,
                decision=payload.verification_status,
                notes=notes_clean,
                reviewer=actor,
                previous_status=prev_status,
                new_status=payload.verification_status,
                is_investigator_approved=payload.verification_status == "Confirmed",
            )
        )
        record_audit(
            db,
            actor=actor,
            action="ANOMALY_REVIEWED",
            case_id=finding.case_id,
            details={
                "finding_id": finding_id_clean,
                "previous_status": prev_status,
                "new_status": payload.verification_status,
                "reviewed_at": now.isoformat(),
                "notes": notes_clean[:200],
            },
        )
        db.commit()
    except ConflictError:
        raise
    except OperationalError as exc:
        db.rollback()
        msg_low = str(exc).lower()
        if "locked" in msg_low or "busy" in msg_low or "snapshot" in msg_low:
            raise ConflictError(
                f"Concurrent update conflict while saving review for finding '{finding_id_clean}'. Refresh and verify the current decision."
            ) from exc
        raise

    db.expire_all()
    saved = db.query(AnomalyFinding).filter(AnomalyFinding.finding_id == finding_id_clean).first()
    if not saved:
        raise NotFoundError(f"Finding '{finding_id_clean}' not found after update.")
    return _serialize_finding(saved)


@router.post("/cases/{case_id}/anomalies/{finding_id}/review")
def review_case_anomaly_finding(
    case_id: str,
    finding_id: str,
    payload: AnomalyReviewRequest,
    db: Session = Depends(get_db),
    actor: str = Depends(get_actor),
) -> dict[str, Any]:
    return _apply_anomaly_review(
        db,
        finding_id=finding_id,
        expected_case_id=case_id,
        payload=payload,
        actor=actor,
    )


@router.post("/anomalies/{finding_id}/review")
def review_anomaly_finding(
    finding_id: str,
    payload: AnomalyReviewRequest,
    db: Session = Depends(get_db),
    actor: str = Depends(get_actor),
) -> dict[str, Any]:
    return _apply_anomaly_review(
        db,
        finding_id=finding_id,
        expected_case_id=None,
        payload=payload,
        actor=actor,
    )


# --- Competing Hypotheses, Contradictions, Devil's Advocate, Evidence Shadow & Crash Test Simulation ---


@router.post("/cases/{case_id}/intelligence/recompute")
def recompute_case_intelligence(case_id: str, db: Session = Depends(get_db), actor: str = Depends(get_actor)) -> dict[str, Any]:
    if not db.query(Case).filter(Case.case_id == case_id).first():
        raise NotFoundError(f"Case '{case_id}' not found.")
    return correlate_case(db, case_id, actor=actor)


@router.get("/cases/{case_id}/hypotheses")
def list_case_hypotheses(case_id: str, db: Session = Depends(get_db), _actor: str = Depends(get_actor)) -> list[dict[str, Any]]:
    if not db.query(Case).filter(Case.case_id == case_id).first():
        raise NotFoundError(f"Case '{case_id}' not found.")
    hyps = db.query(InvestigationHypothesis).filter(InvestigationHypothesis.case_id == case_id).order_by(InvestigationHypothesis.confidence.desc()).all()
    if not hyps and not _active_jobs_for_case(db, case_id) and db.query(EvidenceFile).filter(EvidenceFile.case_id == case_id).count() > 0:
        hyps = generate_competing_hypotheses(db, case_id)
        db.commit()
    return [serialize_hypothesis(h) for h in hyps]


@router.post("/cases/{case_id}/hypotheses/generate")
def regenerate_case_hypotheses(case_id: str, db: Session = Depends(get_db), actor: str = Depends(get_actor)) -> list[dict[str, Any]]:
    if not db.query(Case).filter(Case.case_id == case_id).first():
        raise NotFoundError(f"Case '{case_id}' not found.")
    hyps = generate_competing_hypotheses(db, case_id)
    record_audit(db, actor=actor, action="HYPOTHESES_GENERATED", case_id=case_id, details={"count": len(hyps)})
    db.commit()
    return [serialize_hypothesis(h) for h in hyps]


@router.post("/cases/{case_id}/hypotheses", status_code=201)
def create_case_hypothesis(case_id: str, payload: HypothesisCreateRequest, db: Session = Depends(get_db), actor: str = Depends(get_actor)) -> dict[str, Any]:
    if not db.query(Case).filter(Case.case_id == case_id).first():
        raise NotFoundError(f"Case '{case_id}' not found.")
    valid_ev = {ef.evidence_id for ef in db.query(EvidenceFile).filter(EvidenceFile.case_id == case_id).all()}
    for ref in payload.supporting_evidence + payload.contradicting_evidence:
        if ref.evidence_id not in valid_ev:
            raise ValidationError(f"Evidence reference '{ref.evidence_id}' does not belong to case '{case_id}'.")
    supp = [r.model_dump() for r in payload.supporting_evidence]
    contra = [r.model_dump() for r in payload.contradicting_evidence]
    score, level, meth = compute_hypothesis_assessment(
        supporting_refs=supp,
        contradicting_refs=contra,
        missing_items=payload.missing_evidence,
        assumptions=payload.assumptions,
    )
    h = InvestigationHypothesis(
        hypothesis_id=f"HYP-{uuid.uuid4().hex[:8].upper()}",
        case_id=case_id,
        title=payload.title.strip(),
        description=payload.description.strip(),
        supporting_evidence_json=json.dumps(supp),
        contradicting_evidence_json=json.dumps(contra),
        assumptions_json=json.dumps(payload.assumptions),
        missing_evidence_json=json.dumps(payload.missing_evidence),
        unresolved_questions_json=json.dumps(payload.unresolved_questions),
        confidence=score,
        assessment_level=level,
        assessment_methodology=meth,
        version=1,
        status="active",
        is_machine_generated=False,
    )
    db.add(h)
    record_audit(db, actor=actor, action="HYPOTHESIS_CREATED", case_id=case_id, details={"hypothesis_id": h.hypothesis_id})
    db.commit()
    db.refresh(h)
    return serialize_hypothesis(h)


@router.post("/hypotheses/{hypothesis_id}/review")
def review_hypothesis(hypothesis_id: str, payload: HypothesisReviewRequest, db: Session = Depends(get_db), actor: str = Depends(get_actor)) -> dict[str, Any]:
    h = db.query(InvestigationHypothesis).filter(InvestigationHypothesis.hypothesis_id == hypothesis_id).first()
    if not h or (payload.case_id and h.case_id != payload.case_id):
        raise NotFoundError(f"Hypothesis '{hypothesis_id}' not found.")
    prev = h.status
    h.status, h.review_notes, h.reviewed_by, h.reviewed_at = payload.status, payload.review_notes, actor, datetime.now(timezone.utc)
    h.version = int(h.version or 1) + 1
    db.add(
        InvestigatorReview(
            review_id=f"REV-{uuid.uuid4().hex[:8].upper()}",
            case_id=h.case_id,
            target_type="hypothesis",
            target_id=hypothesis_id,
            decision=payload.status,
            notes=payload.review_notes,
            reviewer=actor,
            previous_status=prev,
            new_status=payload.status,
            is_investigator_approved=payload.status == "investigator_confirmed",
        )
    )
    record_audit(db, actor=actor, action="HYPOTHESIS_REVIEWED", case_id=h.case_id, details={"hypothesis_id": hypothesis_id, "status": payload.status})
    db.commit()
    db.refresh(h)
    return serialize_hypothesis(h)


@router.get("/cases/{case_id}/contradictions")
def list_case_contradictions(
    case_id: str,
    resolution_status: str | None = Query(default=None),
    contradiction_type: str | None = Query(default=None),
    exclude_formatting_only: bool = Query(default=False),
    db: Session = Depends(get_db),
    _actor: str = Depends(get_actor),
) -> list[dict[str, Any]]:
    if not db.query(Case).filter(Case.case_id == case_id).first():
        raise NotFoundError(f"Case '{case_id}' not found.")
    ctrs = db.query(ContradictionRecord).filter(ContradictionRecord.case_id == case_id).all()
    if not ctrs and not _active_jobs_for_case(db, case_id) and db.query(EvidenceFile).filter(EvidenceFile.case_id == case_id).count() > 0:
        ctrs = detect_case_contradictions(db, case_id)
        db.commit()
    if resolution_status and resolution_status != "all":
        ctrs = [c for c in ctrs if c.resolution_status == resolution_status]
    if contradiction_type and contradiction_type != "all":
        ctrs = [c for c in ctrs if c.contradiction_type == contradiction_type]
    if exclude_formatting_only:
        ctrs = [c for c in ctrs if not c.is_formatting_or_tz_only]
    return [serialize_contradiction(c) for c in ctrs]


@router.post("/cases/{case_id}/contradictions/detect")
def rerun_contradiction_detection(case_id: str, db: Session = Depends(get_db), actor: str = Depends(get_actor)) -> list[dict[str, Any]]:
    if not db.query(Case).filter(Case.case_id == case_id).first():
        raise NotFoundError(f"Case '{case_id}' not found.")
    ctrs = detect_case_contradictions(db, case_id)
    record_audit(db, actor=actor, action="CONTRADICTIONS_DETECTED", case_id=case_id, details={"count": len(ctrs)})
    db.commit()
    return [serialize_contradiction(c) for c in ctrs]


@router.post("/contradictions/{contradiction_id}/review")
def review_contradiction(contradiction_id: str, payload: ContradictionReviewRequest, db: Session = Depends(get_db), actor: str = Depends(get_actor)) -> dict[str, Any]:
    c = db.query(ContradictionRecord).filter(ContradictionRecord.contradiction_id == contradiction_id).first()
    if not c or (payload.case_id and c.case_id != payload.case_id):
        raise NotFoundError(f"Contradiction '{contradiction_id}' not found.")
    prev = c.resolution_status
    c.resolution_status, c.resolution_notes, c.reviewed_by, c.reviewed_at = payload.resolution_status, payload.resolution_notes, actor, datetime.now(timezone.utc)
    db.add(
        InvestigatorReview(
            review_id=f"REV-{uuid.uuid4().hex[:8].upper()}",
            case_id=c.case_id,
            target_type="contradiction",
            target_id=contradiction_id,
            decision=payload.resolution_status,
            notes=payload.resolution_notes,
            reviewer=actor,
            previous_status=prev,
            new_status=payload.resolution_status,
            is_investigator_approved=payload.resolution_status in {"resolved_verified", "resolved_timezone_or_format"},
        )
    )
    record_audit(db, actor=actor, action="CONTRADICTION_REVIEWED", case_id=c.case_id, details={"contradiction_id": contradiction_id, "status": payload.resolution_status})
    db.commit()
    db.refresh(c)
    return serialize_contradiction(c)


@router.get("/cases/{case_id}/challenges")
def list_devils_advocate_challenges(case_id: str, status: str | None = Query(default=None), db: Session = Depends(get_db), _actor: str = Depends(get_actor)) -> list[dict[str, Any]]:
    if not db.query(Case).filter(Case.case_id == case_id).first():
        raise NotFoundError(f"Case '{case_id}' not found.")
    rows = db.query(DevilsAdvocateChallenge).filter(DevilsAdvocateChallenge.case_id == case_id).all()
    if not rows and not _active_jobs_for_case(db, case_id) and db.query(EvidenceFile).filter(EvidenceFile.case_id == case_id).count() > 0:
        rows = generate_devils_advocate_challenges(db, case_id)
        db.commit()
    if status and status != "all":
        rows = [r for r in rows if r.status == status]
    return [serialize_challenge(r) for r in rows]


@router.post("/cases/{case_id}/challenges/generate")
def regenerate_challenges(case_id: str, db: Session = Depends(get_db), actor: str = Depends(get_actor)) -> list[dict[str, Any]]:
    if not db.query(Case).filter(Case.case_id == case_id).first():
        raise NotFoundError(f"Case '{case_id}' not found.")
    rows = generate_devils_advocate_challenges(db, case_id)
    record_audit(db, actor=actor, action="CHALLENGES_GENERATED", case_id=case_id, details={"count": len(rows)})
    db.commit()
    return [serialize_challenge(r) for r in rows]


@router.post("/challenges/{challenge_id}/review")
def review_challenge(challenge_id: str, payload: ChallengeReviewRequest, db: Session = Depends(get_db), actor: str = Depends(get_actor)) -> dict[str, Any]:
    ch = db.query(DevilsAdvocateChallenge).filter(DevilsAdvocateChallenge.challenge_id == challenge_id).first()
    if not ch or (payload.case_id and ch.case_id != payload.case_id):
        raise NotFoundError(f"Challenge '{challenge_id}' not found.")
    prev = ch.status
    ch.status, ch.resolution_notes, ch.reviewed_by, ch.reviewed_at = payload.status, payload.resolution_notes, actor, datetime.now(timezone.utc)
    db.add(
        InvestigatorReview(
            review_id=f"REV-{uuid.uuid4().hex[:8].upper()}",
            case_id=ch.case_id,
            target_type="challenge",
            target_id=challenge_id,
            decision=payload.status,
            notes=payload.resolution_notes,
            reviewer=actor,
            previous_status=prev,
            new_status=payload.status,
            is_investigator_approved=payload.status in {"mitigated", "investigator_acknowledged"},
        )
    )
    record_audit(db, actor=actor, action="CHALLENGE_REVIEWED", case_id=ch.case_id, details={"challenge_id": challenge_id, "status": payload.status})
    db.commit()
    db.refresh(ch)
    return serialize_challenge(ch)


@router.get("/cases/{case_id}/evidence-gaps")
def list_evidence_gaps(case_id: str, impact_level: str | None = Query(default=None), status: str | None = Query(default=None), db: Session = Depends(get_db), _actor: str = Depends(get_actor)) -> list[dict[str, Any]]:
    if not db.query(Case).filter(Case.case_id == case_id).first():
        raise NotFoundError(f"Case '{case_id}' not found.")
    rows = db.query(EvidenceGap).filter(EvidenceGap.case_id == case_id).order_by(EvidenceGap.priority_score.desc()).all()
    if not rows and not _active_jobs_for_case(db, case_id) and db.query(EvidenceFile).filter(EvidenceFile.case_id == case_id).count() > 0:
        rows = detect_evidence_shadows(db, case_id)
        db.commit()
    if impact_level and impact_level != "all":
        rows = [r for r in rows if r.impact_level == impact_level]
    if status and status != "all":
        rows = [r for r in rows if r.status == status]
    return [serialize_evidence_gap(r) for r in rows]


@router.post("/cases/{case_id}/evidence-gaps/detect")
def rerun_evidence_gap_detector(case_id: str, db: Session = Depends(get_db), actor: str = Depends(get_actor)) -> list[dict[str, Any]]:
    if not db.query(Case).filter(Case.case_id == case_id).first():
        raise NotFoundError(f"Case '{case_id}' not found.")
    rows = detect_evidence_shadows(db, case_id)
    record_audit(db, actor=actor, action="EVIDENCE_SHADOWS_DETECTED", case_id=case_id, details={"count": len(rows)})
    db.commit()
    return [serialize_evidence_gap(r) for r in rows]


def _apply_evidence_gap_review(
    db: Session,
    *,
    gap_id: str,
    expected_case_id: str | None,
    payload: EvidenceGapReviewRequest,
    actor: str,
) -> dict[str, Any]:
    g = db.query(EvidenceGap).filter(EvidenceGap.gap_id == gap_id).first()
    scope_case = expected_case_id or payload.case_id
    if not g or (scope_case and g.case_id != scope_case) or (expected_case_id and payload.case_id and payload.case_id != expected_case_id):
        raise NotFoundError(f"Evidence gap '{gap_id}' not found.")
    prev = g.status
    g.status, g.notes, g.reviewed_by, g.reviewed_at = payload.status, payload.notes, actor, datetime.now(timezone.utc)
    db.add(
        InvestigatorReview(
            review_id=f"REV-{uuid.uuid4().hex[:8].upper()}",
            case_id=g.case_id,
            target_type="evidence_gap",
            target_id=gap_id,
            decision=payload.status,
            notes=payload.notes,
            reviewer=actor,
            previous_status=prev,
            new_status=payload.status,
            is_investigator_approved=payload.status == "acquired_or_resolved",
        )
    )
    record_audit(db, actor=actor, action="EVIDENCE_GAP_REVIEWED", case_id=g.case_id, details={"gap_id": gap_id, "status": payload.status})
    db.commit()
    db.refresh(g)
    return serialize_evidence_gap(g)


@router.post("/cases/{case_id}/evidence-gaps/{gap_id}/review")
def review_case_evidence_gap(
    case_id: str,
    gap_id: str,
    payload: EvidenceGapReviewRequest,
    db: Session = Depends(get_db),
    actor: str = Depends(get_actor),
) -> dict[str, Any]:
    return _apply_evidence_gap_review(db, gap_id=gap_id, expected_case_id=case_id, payload=payload, actor=actor)


@router.post("/evidence-gaps/{gap_id}/review")
def review_evidence_gap(gap_id: str, payload: EvidenceGapReviewRequest, db: Session = Depends(get_db), actor: str = Depends(get_actor)) -> dict[str, Any]:
    return _apply_evidence_gap_review(db, gap_id=gap_id, expected_case_id=None, payload=payload, actor=actor)


@router.post("/cases/{case_id}/simulations/run")
def execute_crash_test_simulation(case_id: str, payload: SimulationRunRequest, db: Session = Depends(get_db), actor: str = Depends(get_actor)) -> dict[str, Any]:
    if not db.query(Case).filter(Case.case_id == case_id).first():
        raise NotFoundError(f"Case '{case_id}' not found.")
    sim = run_crash_test_simulation(
        db,
        case_id,
        simulation_type=payload.simulation_type,
        configuration=payload.model_dump(),
        actor=actor,
    )
    record_audit(db, actor=actor, action="SIMULATION_EXECUTED", case_id=case_id, details={"simulation_id": sim.simulation_id, "type": payload.simulation_type})
    db.commit()
    db.refresh(sim)
    return serialize_simulation(sim)


@router.get("/cases/{case_id}/simulations")
def list_case_simulations(case_id: str, db: Session = Depends(get_db), _actor: str = Depends(get_actor)) -> list[dict[str, Any]]:
    if not db.query(Case).filter(Case.case_id == case_id).first():
        raise NotFoundError(f"Case '{case_id}' not found.")
    sims = db.query(SimulationRun).filter(SimulationRun.case_id == case_id).order_by(SimulationRun.created_at.desc()).all()
    return [serialize_simulation(s) for s in sims]


@router.get("/cases/{case_id}/robustness")
def get_case_robustness(case_id: str, db: Session = Depends(get_db), _actor: str = Depends(get_actor)) -> dict[str, Any]:
    if not db.query(Case).filter(Case.case_id == case_id).first():
        raise NotFoundError(f"Case '{case_id}' not found.")
    findings = db.query(AnomalyFinding).filter(AnomalyFinding.case_id == case_id).all()
    latest_sim = db.query(SimulationRun).filter(SimulationRun.case_id == case_id).order_by(SimulationRun.created_at.desc()).first()
    independent_corr = sum(1 for f in findings if len(json.loads(f.supporting_evidence_ids_json or "[]")) >= 2)
    single_source = sum(1 for f in findings if len(json.loads(f.supporting_evidence_ids_json or "[]")) == 1)
    return {
        "case_id": case_id,
        "findings_total": len(findings),
        "independently_corroborated_findings_count": independent_corr,
        "single_source_dependencies_count": single_source,
        "latest_simulation": serialize_simulation(latest_sim) if latest_sim else None,
        "note": "Robustness measures evidence dependency depth and uncertainty survival; CASEWEAVE intentionally provides no single universal truth score.",
    }


@router.get("/cases/{case_id}/reviews")
def list_investigator_reviews(
    case_id: str,
    target_type: str | None = Query(default=None),
    target_id: str | None = Query(default=None),
    db: Session = Depends(get_db),
    _actor: str = Depends(get_actor),
) -> list[dict[str, Any]]:
    if not db.query(Case).filter(Case.case_id == case_id).first():
        raise NotFoundError(f"Case '{case_id}' not found.")
    q = db.query(InvestigatorReview).filter(InvestigatorReview.case_id == case_id)
    if target_type and target_type != "all":
        q = q.filter(InvestigatorReview.target_type == target_type)
    if target_id:
        q = q.filter(InvestigatorReview.target_id == target_id)
    rows = q.order_by(InvestigatorReview.created_at.desc()).all()
    return [
        {
            "review_id": r.review_id,
            "case_id": r.case_id,
            "target_type": r.target_type,
            "target_id": r.target_id,
            "decision": r.decision,
            "notes": r.notes,
            "reviewer": r.reviewer,
            "previous_status": r.previous_status,
            "new_status": r.new_status,
            "is_investigator_approved": bool(r.is_investigator_approved),
            "created_at": r.created_at.isoformat() if r.created_at else None,
        }
        for r in rows
    ]


@router.post("/cases/{case_id}/reviews", status_code=201)
def create_investigator_review(
    case_id: str,
    payload: InvestigatorReviewCreateRequest,
    db: Session = Depends(get_db),
    actor: str = Depends(get_actor),
) -> dict[str, Any]:
    if not db.query(Case).filter(Case.case_id == case_id).first():
        raise NotFoundError(f"Case '{case_id}' not found.")
    notes_clean = (payload.notes or "").strip()
    if payload.decision == "rejected" and not notes_clean:
        raise ValidationError("Rejecting an item or AI interpretation requires a non-empty reason.")
    if payload.decision == "comment" and not notes_clean:
        raise ValidationError("Investigator comment cannot be empty.")
    if payload.target_type == "timeline_event":
        if not db.query(InvestigationEvent).filter(
            InvestigationEvent.case_id == case_id,
            InvestigationEvent.event_id == payload.target_id,
        ).first():
            raise NotFoundError(f"Timeline event '{payload.target_id}' not found in case '{case_id}'.")

    reviewer = (payload.reviewer or actor).strip() or actor
    last_rev = (
        db.query(InvestigatorReview)
        .filter(
            InvestigatorReview.case_id == case_id,
            InvestigatorReview.target_type == payload.target_type,
            InvestigatorReview.target_id == payload.target_id,
        )
        .order_by(InvestigatorReview.created_at.desc())
        .first()
    )
    prev_status = last_rev.new_status if last_rev else "unreviewed"
    new_status = prev_status if payload.decision == "comment" else payload.decision

    rev = InvestigatorReview(
        review_id=f"REV-{uuid.uuid4().hex[:8].upper()}",
        case_id=case_id,
        target_type=payload.target_type,
        target_id=payload.target_id,
        decision=payload.decision,
        notes=notes_clean,
        reviewer=reviewer,
        previous_status=prev_status,
        new_status=new_status,
        is_investigator_approved=payload.decision == "approved",
    )
    db.add(rev)
    record_audit(
        db,
        actor=reviewer,
        action=f"INVESTIGATOR_REVIEW_{payload.target_type.upper()}",
        case_id=case_id,
        details={
            "review_id": rev.review_id,
            "target_id": payload.target_id,
            "decision": payload.decision,
            "previous_status": prev_status,
            "new_status": new_status,
            "notes": notes_clean[:200],
        },
    )
    db.commit()
    db.refresh(rev)
    return {
        "review_id": rev.review_id,
        "case_id": rev.case_id,
        "target_type": rev.target_type,
        "target_id": rev.target_id,
        "decision": rev.decision,
        "notes": rev.notes,
        "reviewer": rev.reviewer,
        "previous_status": rev.previous_status,
        "new_status": rev.new_status,
        "is_investigator_approved": bool(rev.is_investigator_approved),
        "created_at": rev.created_at.isoformat() if rev.created_at else None,
    }


@router.post("/cases/{case_id}/assistant/query")
def query_assistant(case_id: str, payload: AssistantQueryRequest, db: Session = Depends(get_db), actor: str = Depends(get_actor)) -> dict[str, Any]:
    if not db.query(Case).filter(Case.case_id == case_id).first():
        raise NotFoundError(f"Case '{case_id}' not found.")
    ans = answer_case_question(
        db,
        case_id,
        payload.question,
        load_settings(),
        include_approach3=True,
        persist_decision=payload.persist_justification,
        actor=actor,
    )
    a3_info = ans.get("approach3_justification") or {}
    record_audit(
        db,
        actor=actor,
        action="ASSISTANT_QUERY",
        case_id=case_id,
        details={
            "mode": ans["mode"],
            "citations": len(ans["citations"]),
            "decision_id": a3_info.get("decision_id"),
            "abstained": ans.get("abstained"),
        },
        commit=True,
    )
    return ans


@router.post("/cases/{case_id}/workspaces/{workspace}/ai-interpret")
def interpret_workspace_endpoint(
    case_id: str,
    workspace: str,
    payload: WorkspaceAIInterpretRequest | None = None,
    db: Session = Depends(get_db),
    actor: str = Depends(get_actor),
) -> dict[str, Any]:
    if not db.query(Case).filter(Case.case_id == case_id).first():
        raise NotFoundError(f"Case '{case_id}' not found.")
    req_body = payload or WorkspaceAIInterpretRequest()
    ans = interpret_workspace(
        db,
        case_id,
        workspace,
        load_settings(),
        simulation_id=req_body.simulation_id,
        focus_question=req_body.focus_question,
    )
    record_audit(
        db,
        actor=actor,
        action="WORKSPACE_AI_INTERPRETED",
        case_id=case_id,
        details={
            "workspace": ans["workspace"],
            "mode": ans["mode"],
            "used_fallback": ans["used_fallback"],
            "citations": len(ans["citations"]),
        },
        commit=True,
    )
    return ans


@router.post("/cases/{case_id}/reports/generate")
def generate_report(case_id: str, format: str = Query(default="pdf", pattern="^(pdf|json|both)$"), db: Session = Depends(get_db), actor: str = Depends(get_actor)) -> dict[str, Any]:
    if not db.query(Case).filter(Case.case_id == case_id).first():
        raise NotFoundError(f"Case '{case_id}' not found.")
    try:
        if format == "json":
            out_path = generate_case_json_report(db, case_id, generated_by=actor)
            check = validate_generated_report(out_path, case_id)
            record_audit(db, actor=actor, action="JSON_REPORT_GENERATED", case_id=case_id, details={"filename": out_path.name, "validated": True}, commit=True)
            record_report_generation_decision(db, case_id=case_id, report_filename=out_path.name, validated=True, actor=actor)
            return {
                "filename": out_path.name,
                "format": "json",
                "case_id": case_id,
                "size_bytes": check["size_bytes"],
                "validated": True,
                "content_sha256": check.get("content_sha256"),
                "download_url": f"/api/reports/{out_path.name}",
                "created_at": datetime.now(timezone.utc).isoformat(),
            }
        out_path = generate_case_pdf_report(db, case_id, generated_by=actor)
        pdf_check = validate_generated_report(out_path, case_id)
        payload: dict[str, Any] = {
            "filename": out_path.name,
            "format": "pdf",
            "case_id": case_id,
            "size_bytes": pdf_check["size_bytes"],
            "validated": True,
            "page_count": pdf_check.get("page_count"),
            "download_url": f"/api/reports/{out_path.name}",
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        if format == "both":
            json_path = generate_case_json_report(db, case_id, generated_by=actor)
            json_check = validate_generated_report(json_path, case_id)
            payload["json_filename"] = json_path.name
            payload["json_download_url"] = f"/api/reports/{json_path.name}"
            payload["json_size_bytes"] = json_check["size_bytes"]
            payload["content_sha256"] = json_check.get("content_sha256")
        record_audit(db, actor=actor, action="REPORT_GENERATED", case_id=case_id, details={"filename": out_path.name, "format": format, "validated": True, "page_count": pdf_check.get("page_count")}, commit=True)
        record_report_generation_decision(db, case_id=case_id, report_filename=out_path.name, validated=True, actor=actor)
        return payload
    except CaseweaveError:
        raise
    except Exception as exc:
        raise CaseweaveError(f"Report generation failed validation: {sanitize_error_message(exc)}") from exc


@router.post("/cases/{case_id}/reports/generate-json")
def generate_json_report(case_id: str, db: Session = Depends(get_db), actor: str = Depends(get_actor)) -> dict[str, Any]:
    if not db.query(Case).filter(Case.case_id == case_id).first():
        raise NotFoundError(f"Case '{case_id}' not found.")
    try:
        out_path = generate_case_json_report(db, case_id, generated_by=actor)
        check = validate_generated_report(out_path, case_id)
        record_audit(db, actor=actor, action="JSON_REPORT_GENERATED", case_id=case_id, details={"filename": out_path.name, "validated": True}, commit=True)
        record_report_generation_decision(db, case_id=case_id, report_filename=out_path.name, validated=True, actor=actor)
        return {
            "filename": out_path.name,
            "format": "json",
            "case_id": case_id,
            "size_bytes": check["size_bytes"],
            "validated": True,
            "content_sha256": check.get("content_sha256"),
            "download_url": f"/api/reports/{out_path.name}",
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
    except CaseweaveError:
        raise
    except Exception as exc:
        raise CaseweaveError(f"JSON report generation failed validation: {sanitize_error_message(exc)}") from exc


@router.get("/cases/{case_id}/reports")
def list_case_reports(case_id: str, db: Session = Depends(get_db), _actor: str = Depends(get_actor)) -> list[dict[str, Any]]:
    if not db.query(Case).filter(Case.case_id == case_id).first():
        raise NotFoundError(f"Case '{case_id}' not found.")
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    items = []
    paths = list(REPORTS_DIR.glob(f"CASEWEAVE_v2_Report_{case_id}_*.pdf")) + list(REPORTS_DIR.glob(f"CASEWEAVE_v2_Report_{case_id}_*.json"))
    for p in sorted(paths, key=lambda f: f.stat().st_mtime, reverse=True):
        st = p.stat()
        if st.st_size <= 0:
            continue
        items.append({"filename": p.name, "format": p.suffix.lstrip("."), "case_id": case_id, "size_bytes": st.st_size, "download_url": f"/api/reports/{p.name}", "created_at": datetime.fromtimestamp(st.st_mtime, tz=timezone.utc).isoformat()})
    return items


@router.get("/reports/{filename}")
def download_report(filename: str, _actor: str = Depends(get_actor)) -> FileResponse:
    safe_target = ensure_safe_child_path(REPORTS_DIR, filename)
    if safe_target.is_symlink() or not safe_target.exists() or not safe_target.is_file() or safe_target.stat().st_size <= 0:
        raise NotFoundError(f"Report '{filename}' not found or empty.")
    media = "application/json" if safe_target.suffix.lower() == ".json" else "application/pdf"
    return FileResponse(
        path=str(safe_target),
        media_type=media,
        filename=safe_target.name,
        headers={
            "Content-Disposition": f'attachment; filename="{safe_target.name}"',
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
        },
    )


@router.get("/audit-logs")
def get_audit_logs(
    case_id: str | None = Query(default=None),
    evidence_id: str | None = Query(default=None),
    action: str | None = Query(default=None),
    actor: str | None = Query(default=None),
    since: str | None = Query(default=None),
    until: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    _actor: str = Depends(get_actor),
) -> list[dict[str, Any]]:
    q = db.query(AuditLog)
    if case_id and case_id != "all":
        q = q.filter(AuditLog.case_id == case_id)
    if evidence_id and evidence_id != "all":
        q = q.filter(AuditLog.evidence_id == evidence_id)
    if action and action != "all":
        q = q.filter(AuditLog.action.ilike(f"%{action.strip()}%"))
    if actor and actor != "all":
        q = q.filter(AuditLog.actor.ilike(f"%{actor.strip()}%"))
    if since:
        try:
            since_dt = datetime.fromisoformat(since.strip().replace("Z", "+00:00"))
            q = q.filter(AuditLog.created_at >= since_dt)
        except ValueError:
            raise ValidationError(f"Invalid 'since' timestamp: '{since}'. Use ISO-8601 format.")
    if until:
        try:
            until_dt = datetime.fromisoformat(until.strip().replace("Z", "+00:00"))
            q = q.filter(AuditLog.created_at <= until_dt)
        except ValueError:
            raise ValidationError(f"Invalid 'until' timestamp: '{until}'. Use ISO-8601 format.")
    rows = q.order_by(AuditLog.created_at.desc(), AuditLog.log_id.desc()).offset(offset).limit(limit).all()
    return [
        {
            "log_id": r.log_id,
            "case_id": r.case_id,
            "evidence_id": r.evidence_id,
            "actor": r.actor,
            "action": r.action,
            "details": json.loads(r.details_json or "{}"),
            "created_at": r.created_at.isoformat() if r.created_at else None,
        }
        for r in rows
    ]


@router.get("/audit-logs/meta")
def get_audit_logs_meta(
    case_id: str | None = Query(default=None),
    db: Session = Depends(get_db),
    _actor: str = Depends(get_actor),
) -> dict[str, Any]:
    q = db.query(AuditLog)
    if case_id and case_id != "all":
        q = q.filter(AuditLog.case_id == case_id)
    total = q.count()
    actions = sorted({r[0] for r in q.with_entities(AuditLog.action).distinct().all() if r[0]})
    actors = sorted({r[0] for r in q.with_entities(AuditLog.actor).distinct().all() if r[0]})
    return {"total": total, "actions": actions, "actors": actors}


# --- Sovereign AI & Hardware Telemetry ---

@router.get("/ai/status")
def get_sovereign_ai_status(_actor: str = Depends(get_actor)) -> dict[str, Any]:
    settings = load_settings()
    hw = collect_hardware_profile()
    return {
        "hardware": hw.to_dict(),
        "providers": inspect_all_providers(settings),
        "recommended_models": recommend_models_for_hardware(hw),
        "optional_tools": detect_optional_system_tools(),
    }


@router.get("/ai/hardware")
def get_hardware_status(_actor: str = Depends(get_actor)) -> dict[str, Any]:
    hw = collect_hardware_profile()
    return {"hardware": hw.to_dict(), "recommended_models": recommend_models_for_hardware(hw)}


@router.get("/ai/catalog")
def get_ai_model_catalog(_actor: str = Depends(get_actor)) -> list[dict[str, Any]]:
    return recommend_models_for_hardware(collect_hardware_profile())


# --- Dataset Management System ---

@router.get("/datasets/categories")
def get_dataset_categories(_actor: str = Depends(get_actor)) -> list[str]:
    return DATASET_CATEGORIES


@router.get("/datasets/audit-logs")
def get_datasets_audit(dataset_id: str | None = Query(default=None), limit: int = Query(default=100, ge=1, le=500), db: Session = Depends(get_db), _actor: str = Depends(get_actor)) -> list[dict[str, Any]]:
    return list_dataset_audit_logs(db, dataset_id=dataset_id, limit=limit)


@router.get("/datasets")
def get_datasets(
    category: str | None = Query(default=None),
    training_permitted: str | None = Query(default=None),
    download_status: str | None = Query(default=None),
    db: Session = Depends(get_db),
    _actor: str = Depends(get_actor),
) -> list[dict[str, Any]]:
    seed_default_dataset_catalog(db)
    return list_datasets(db, category=category, training_permitted=training_permitted, download_status=download_status)


@router.post("/datasets", status_code=201)
def create_dataset_entry(payload: DatasetCreateRequest, db: Session = Depends(get_db), actor: str = Depends(get_actor)) -> dict[str, Any]:
    return register_dataset(db, payload.model_dump(), actor=actor)


@router.get("/datasets/{dataset_id}")
def get_dataset(dataset_id: str, db: Session = Depends(get_db), _actor: str = Depends(get_actor)) -> dict[str, Any]:
    return get_dataset_detail(db, dataset_id)


@router.post("/datasets/{dataset_id}/import-local")
def import_dataset_local(dataset_id: str, payload: DatasetLocalImportRequest, db: Session = Depends(get_db), actor: str = Depends(get_actor)) -> dict[str, Any]:
    return import_local_dataset_files(db, dataset_id, local_path=payload.local_path, max_files=payload.max_files, actor=actor)


@router.post("/datasets/{dataset_id}/request-download")
def request_remote_dataset_download(dataset_id: str, db: Session = Depends(get_db), actor: str = Depends(get_actor)) -> dict[str, Any]:
    return request_dataset_download(db, dataset_id, actor=actor)


# --- Synthetic Benchmark & Licence-Gated Training Data Prep ---

@router.post("/benchmarks/run")
def execute_benchmark(db: Session = Depends(get_db), actor: str = Depends(get_actor)) -> dict[str, Any]:
    res = run_sovereign_benchmark(db, actor=actor)
    record_audit(db, actor=actor, action="BENCHMARK_EXECUTED", details={"run_id": res["run_id"], "passed": res["passed"], "duration_ms": res["duration_ms"]}, commit=True)
    return res


@router.get("/benchmarks")
def get_benchmarks(db: Session = Depends(get_db), _actor: str = Depends(get_actor)) -> list[dict[str, Any]]:
    return list_benchmark_runs(db)


@router.post("/benchmarks/seed-synthetic")
def seed_benchmark_case(db: Session = Depends(get_db), actor: str = Depends(get_actor)) -> dict[str, Any]:
    c = seed_synthetic_benchmark_case(db, load_settings(), actor=actor)
    return _serialize_case(c, db)


@router.post("/datasets/seed-advanced-synthetic")
def seed_advanced_synthetic(db: Session = Depends(get_db), actor: str = Depends(get_actor)) -> dict[str, Any]:
    res = seed_advanced_synthetic_case_and_dataset(db, load_settings(), actor=actor)
    record_audit(db, actor=actor, action="ADVANCED_SYNTHETIC_DATASET_SEEDED", case_id=ADVANCED_SYNTH_CASE_ID, details=res, commit=True)
    return res


@router.get("/cases/{case_id}/ground-truth-compare")
def compare_case_against_ground_truth(case_id: str, db: Session = Depends(get_db), _actor: str = Depends(get_actor)) -> dict[str, Any]:
    from ..config import DATASETS_DIR
    from ..intelligence.entity_extractor import normalize_entity_value

    if not db.query(Case).filter(Case.case_id == case_id).first():
        raise NotFoundError(f"Case '{case_id}' not found.")
    gt_path = DATASETS_DIR / "cw_synth_advanced_001_ground_truth" / "GROUND_TRUTH_SYNTHETIC.json"
    if case_id != ADVANCED_SYNTH_CASE_ID or not gt_path.exists():
        raise NotFoundError("No ground-truth manifest registered for this case.")
    gt = json.loads(gt_path.read_text(encoding="utf-8"))
    entities = db.query(Entity).filter(Entity.case_id == case_id).all()
    events = db.query(InvestigationEvent).filter(InvestigationEvent.case_id == case_id).all()
    files = db.query(EvidenceFile).filter(EvidenceFile.case_id == case_id).all()
    findings = db.query(AnomalyFinding).filter(AnomalyFinding.case_id == case_id).all()

    found_keys = {(e.entity_type, e.normalized_value) for e in entities}
    matched_entities = []
    missing_entities = []
    for item in gt.get("expected_entities", []):
        norm_expected = normalize_entity_value(item["type"], item["value"])
        if (item["type"], norm_expected) in found_keys or any(
            e.entity_type == item["type"] and norm_expected in (e.normalized_value, normalize_entity_value(e.entity_type, e.display_label))
            for e in entities
        ):
            matched_entities.append(item)
        else:
            missing_entities.append(item)
    cross_files = [e for e in entities if len(json.loads(e.source_evidence_ids_json or "[]")) >= 2]
    return {
        "case_id": case_id,
        "ground_truth_path": str(gt_path),
        "files_expected": gt.get("file_count"),
        "files_actual": len(files),
        "entities_expected": len(gt.get("expected_entities", [])),
        "entities_matched": len(matched_entities),
        "entity_recall": round(len(matched_entities) / max(1, len(gt.get("expected_entities", []))), 4),
        "missing_entities": missing_entities,
        "cross_file_entities_count": len(cross_files),
        "events_expected_min": gt.get("expected_min_events"),
        "events_actual": len(events),
        "anomalies_actual": len(findings),
    }


@router.post("/training/prepare-preview")
def prepare_training_preview(payload: TrainingPrepRequest, db: Session = Depends(get_db), actor: str = Depends(get_actor)) -> dict[str, Any]:
    res = prepare_training_examples(
        db,
        dataset_ids=payload.dataset_ids,
        include_synthetic_benchmark_cases=payload.include_synthetic_benchmark_cases,
        max_examples_per_category=payload.max_examples_per_category,
    )
    record_audit(db, actor=actor, action="TRAINING_DATA_PREPARED", details={"examples": res["examples_count"], "fine_tuning_started": False}, commit=True)
    return res
