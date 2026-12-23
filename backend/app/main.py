"""CASEWEAVE v2 FastAPI application entrypoint (isolated on 127.0.0.1:8001)."""

from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import datetime, timezone
import json
import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import Session

from .api.approach3_routes import router as approach3_router
from .api.routes import router as api_router
from .api.v1_compat import router as v1_compat_router
from .config import FRONTEND_DIST_DIR, ensure_directories, load_settings
from .core.audit import record_audit
from .core.errors import register_exception_handlers
from .core.logger import get_v2_logger
from .core.security import hash_password, is_allowed_local_password
from .database import SessionLocal, init_db
from .datasets import seed_default_dataset_catalog
from .intelligence.approach3.common import ensure_baseline_policy
from .models import EvidenceFile, JobStatus, User


_log = get_v2_logger()


def _sync_configured_local_user() -> None:
    """Provision or update the local_login account ONLY when an explicit non-default password is configured via env."""
    raw_password = os.environ.get("CASEWEAVE_V2_LOCAL_PASSWORD", "").strip()
    if not raw_password:
        return
    if not is_allowed_local_password(raw_password):
        _log.warning(
            "CASEWEAVE_V2_LOCAL_PASSWORD was rejected because it is shorter than 8 characters or matches a disallowed default credential."
        )
        return
    username = os.environ.get("CASEWEAVE_V2_LOCAL_USERNAME", "investigator").strip().lower() or "investigator"
    display_name = os.environ.get("CASEWEAVE_V2_LOCAL_DISPLAY_NAME", "Lead Investigator").strip() or "Lead Investigator"
    pwd_hash, salt = hash_password(raw_password)
    db = SessionLocal()
    try:
        existing = db.query(User).filter(User.username == username).first()
        if existing is None:
            db.add(User(username=username, display_name=display_name, role="investigator", password_hash=pwd_hash, salt=salt))
        else:
            existing.display_name = display_name
            existing.password_hash = pwd_hash
            existing.salt = salt
        db.commit()
    finally:
        db.close()


def _recover_interrupted_processing_jobs(db: Session) -> dict[str, int]:
    """Mark any orphaned Processing evidence and queued/running jobs as failed safely after a restart."""
    recovered_evidence = 0
    recovered_jobs = 0
    reason = (
        "Analysis was interrupted by an unexpected backend restart while processing. "
        "Original evidence in vault remains untouched; re-run 'Analyse Evidence' to retry."
    )
    try:
        orphaned_ev = db.query(EvidenceFile).filter(EvidenceFile.status == "Processing").all()
        for ev in orphaned_ev:
            ev.status = "Processing failed"
            ev.processing_progress = 100
            ev.processing_stage = "Interrupted by restart"
            ev.error_message = reason
            ev.plain_summary = reason
            try:
                warnings = json.loads(ev.warnings_json or "[]")
                if not isinstance(warnings, list):
                    warnings = []
            except Exception:
                warnings = []
            if reason not in warnings:
                warnings.append(reason)
            ev.warnings_json = json.dumps(warnings, ensure_ascii=False)
            try:
                meta = json.loads(ev.metadata_json or "{}")
                if not isinstance(meta, dict):
                    meta = {}
            except Exception:
                meta = {}
            meta["interrupted_by_restart"] = True
            meta["interruption_reason"] = reason
            ev.metadata_json = json.dumps(meta, ensure_ascii=False, default=str)
            record_audit(
                db,
                actor="System (Startup Recovery)",
                action="EVIDENCE_PROCESSING_INTERRUPTED",
                case_id=ev.case_id,
                evidence_id=ev.evidence_id,
                details={"reason": reason, "stage": "Interrupted by restart"},
            )
            recovered_evidence += 1

        now = datetime.now(timezone.utc)
        orphaned_jobs = db.query(JobStatus).filter(JobStatus.status.in_(["queued", "running"])).all()
        for job in orphaned_jobs:
            job.status = "failed"
            job.progress = 100
            job.message = reason
            job.finished_at = now
            if job.evidence_id is None:
                record_audit(
                    db,
                    actor="System (Startup Recovery)",
                    action="BACKGROUND_JOB_INTERRUPTED",
                    case_id=job.case_id,
                    details={"job_id": job.job_id, "reason": reason},
                )
            recovered_jobs += 1

        if recovered_evidence or recovered_jobs:
            db.commit()
    except Exception as exc:
        db.rollback()
        _log.error("Startup recovery of interrupted jobs failed: %s", exc)
        return {"recovered_evidence": 0, "recovered_jobs": 0}
    return {"recovered_evidence": recovered_evidence, "recovered_jobs": recovered_jobs}


@asynccontextmanager
async def lifespan(_app: FastAPI):
    ensure_directories()
    init_db()
    _sync_configured_local_user()
    db = SessionLocal()
    try:
        seed_default_dataset_catalog(db)
        ensure_baseline_policy(db)
        if load_settings().auth_mode == "local_login" and db.query(User).count() == 0:
            _log.warning("auth_mode='local_login' is active with zero configured local users; set CASEWEAVE_V2_LOCAL_PASSWORD to provision access.")
        recovery = _recover_interrupted_processing_jobs(db)
        if recovery["recovered_evidence"] or recovery["recovered_jobs"]:
            _log.warning(
                "Startup recovery marked %d orphaned evidence file(s) and %d orphaned job(s) as interrupted.",
                recovery["recovered_evidence"],
                recovery["recovered_jobs"],
            )
    finally:
        db.close()
    _log.info("CASEWEAVE v2 backend initialized on 127.0.0.1:8001")
    yield


def create_app() -> FastAPI:
    settings = load_settings()
    app = FastAPI(
        title="CASEWEAVE v2",
        description="Redesigned Local-First Digital Evidence Reconstruction & Investigation Platform",
        version="2.0.0",
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.allowed_localhost_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    register_exception_handlers(app)
    app.include_router(api_router)
    app.include_router(approach3_router)
    app.include_router(v1_compat_router)

    if FRONTEND_DIST_DIR.exists() and (FRONTEND_DIST_DIR / "index.html").exists():
        assets_dir = FRONTEND_DIST_DIR / "assets"
        if assets_dir.exists():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="v2-frontend-assets")

        @app.get("/", include_in_schema=False)
        def serve_spa():
            return FileResponse(str(FRONTEND_DIST_DIR / "index.html"))

    return app


app = create_app()
