"""Focused regression tests for CASEWEAVE v2 Phase 6 backend repairs (D-01 through D-11)."""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
import warnings
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import exc as sa_exc

TEST_P6_DIR = Path(tempfile.mkdtemp(prefix="caseweave_v2_p6_repairs_"))
os.environ["CASEWEAVE_V2_DATA_DIR"] = str(TEST_P6_DIR)
os.environ["CASEWEAVE_V2_DB_PATH"] = str(TEST_P6_DIR / "p6_repairs.db")

V2_BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(V2_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(V2_BACKEND_DIR))

from app.ai.providers import get_ai_provider, scan_local_gguf_models  # noqa: E402
from app.config import DATASETS_DIR, MODELS_DIR, RuntimeSettings, detect_optional_system_tools, load_settings  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.extractors.audio import find_valid_whisper_model_dir  # noqa: E402
from app.main import app  # noqa: E402
from app.models import (  # noqa: E402
    AuditLog,
    FeedbackContextSession,
    FeedbackStatusEvent,
    InvestigatorFeedbackEntry,
    JobStatus,
)


@pytest.fixture(scope="module")
def p6_client():
    with TestClient(app) as tc:
        yield tc
    shutil.rmtree(TEST_P6_DIR, ignore_errors=True)


def test_d01_dataset_import_allowlist_and_d02b_d09_case_isolation(p6_client: TestClient) -> None:
    assert p6_client.post("/api/cases", json={"case_id": "P6-ISO-A", "title": "Iso Alpha"}).status_code == 201
    assert p6_client.post("/api/cases", json={"case_id": "P6-ISO-B", "title": "Iso Beta"}).status_code == 201
    up = p6_client.post(
        "/api/cases/P6-ISO-A/evidence/upload?auto_analyze=true&sync=true",
        files=[("files", ("iso_a.txt", b"2026-11-10T10:00:00Z Alice copied file.\n", "text/plain"))],
    )
    assert up.status_code == 200
    ev_a = up.json()["uploaded"][0]["evidence_id"]

    # D-01: reject import path outside DATASETS_DIR
    reg = p6_client.post(
        "/api/datasets",
        json={"name": "P6 Guard Pack", "publisher": "QA", "category": "Documents", "licence_name": "CC0"},
    ).json()
    outside = TEST_P6_DIR / "outside_approved_root"
    outside.mkdir(parents=True, exist_ok=True)
    (outside / "secret.txt").write_text("blocked", encoding="utf-8")
    assert p6_client.post(f"/api/datasets/{reg['dataset_id']}/import-local", json={"local_path": str(outside)}).status_code == 422

    # Approved path inside DATASETS_DIR succeeds
    inside = DATASETS_DIR / "p6_approved_sample"
    inside.mkdir(parents=True, exist_ok=True)
    (inside / "ok.txt").write_text("2026-11-10T10:00:00Z allowed\n", encoding="utf-8")
    assert p6_client.post(f"/api/datasets/{reg['dataset_id']}/import-local", json={"local_path": str(inside)}).status_code == 200

    # D-02b: route case_id must match explicit_case_id, ui_case_id, and decision_id
    assert p6_client.post("/api/cases/P6-ISO-A/feedback", json={"feedback_text": "bad explicit", "explicit_case_id": "P6-ISO-B"}).status_code == 422
    assert p6_client.post("/api/cases/P6-ISO-A/feedback", json={"feedback_text": "bad ui", "ui_case_id": "P6-ISO-B"}).status_code == 422
    dec_b = p6_client.post("/api/cases/P6-ISO-B/justification/select", json={"query_or_task": "check B"}).json()["decision"]["decision_id"]
    assert p6_client.post("/api/cases/P6-ISO-A/feedback", json={"feedback_text": "foreign dec", "decision_id": dec_b}).status_code == 404
    ok_fb = p6_client.post(
        "/api/cases/P6-ISO-A/feedback",
        json={"feedback_text": f"Valid note on {ev_a}", "explicit_case_id": "P6-ISO-A", "referenced_evidence": [{"evidence_id": ev_a}]},
    )
    assert ok_fb.status_code == 200
    assert ok_fb.json()["feedback"]["associated_case_id"] == "P6-ISO-A"

    # D-09: case-scoped evidence-gap route + optional case_id scoping on legacy review routes
    assert p6_client.post("/api/demo/seed").status_code == 200
    gaps = p6_client.get("/api/cases/CW-DEMO-001/evidence-gaps").json()
    gid = gaps[0]["gap_id"]
    assert p6_client.post(f"/api/cases/P6-ISO-B/evidence-gaps/{gid}/review", json={"status": "accepted_limitation", "notes": "x"}).status_code == 404
    assert p6_client.post(f"/api/evidence-gaps/{gid}/review", json={"status": "accepted_limitation", "notes": "x", "case_id": "P6-ISO-B"}).status_code == 404
    assert p6_client.post(f"/api/cases/CW-DEMO-001/evidence-gaps/{gid}/review", json={"status": "accepted_limitation", "notes": "ok"}).status_code == 200

    hid = p6_client.get("/api/cases/CW-DEMO-001/hypotheses").json()[0]["hypothesis_id"]
    cid = p6_client.get("/api/cases/CW-DEMO-001/contradictions").json()[0]["contradiction_id"]
    chid = p6_client.get("/api/cases/CW-DEMO-001/challenges").json()[0]["challenge_id"]
    assert p6_client.post(f"/api/hypotheses/{hid}/review", json={"status": "needs_verification", "review_notes": "x", "case_id": "P6-ISO-B"}).status_code == 404
    assert p6_client.post(f"/api/contradictions/{cid}/review", json={"resolution_status": "under_review", "resolution_notes": "x", "case_id": "P6-ISO-B"}).status_code == 404
    assert p6_client.post(f"/api/challenges/{chid}/review", json={"status": "requires_verification", "resolution_notes": "x", "case_id": "P6-ISO-B"}).status_code == 404


def test_d02_d04_d05_d11_provider_pending_and_tombstone_delete(p6_client: TestClient) -> None:
    # D-02: deterministic mode is never silently overridden to ollama
    assert get_ai_provider(RuntimeSettings(ai_provider="deterministic", ollama_enabled=True)).provider_id == "deterministic"
    assert get_ai_provider(RuntimeSettings(ai_provider="ollama", ollama_enabled=True)).provider_id == "ollama"

    # D-04: analyze-pending does not re-analyze already processed files
    assert p6_client.post("/api/cases", json={"case_id": "P6-DEL-01", "title": "Delete Tombstone Case"}).status_code == 201
    up = p6_client.post(
        "/api/cases/P6-DEL-01/evidence/upload?auto_analyze=true&sync=true",
        files=[("files", ("del.txt", b"2026-11-11T09:00:00Z Bob connected from 192.0.2.25.\n", "text/plain"))],
    )
    ev_id = up.json()["uploaded"][0]["evidence_id"]
    pend = p6_client.post("/api/cases/P6-DEL-01/analyze-pending?sync=true").json()
    assert pend["status"] == "no_pending"
    assert pend["processed"] == 0

    # D-05 + D-11: deleting a case deletes jobs, tombstones feedback/contexts, preserves audit trail, emits 0 SAWarnings
    fb = p6_client.post(
        "/api/cases/P6-DEL-01/feedback",
        json={"feedback_text": f"Check {ev_id} before delete", "explicit_case_id": "P6-DEL-01", "referenced_evidence": [{"evidence_id": ev_id}]},
    ).json()
    fb_id = fb["feedback"]["feedback_id"]
    ctx_id = fb["context_session"]["context_id"]

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always", sa_exc.SAWarning)
        assert p6_client.delete("/api/cases/P6-DEL-01").status_code == 200
        sa_warnings = [w for w in caught if issubclass(w.category, sa_exc.SAWarning)]
    assert sa_warnings == []

    db = SessionLocal()
    try:
        assert db.query(JobStatus).filter(JobStatus.case_id == "P6-DEL-01").count() == 0
        ctx = db.query(FeedbackContextSession).filter(FeedbackContextSession.context_id == ctx_id).first()
        ent = db.query(InvestigatorFeedbackEntry).filter(InvestigatorFeedbackEntry.feedback_id == fb_id).first()
        assert ctx is not None and ctx.case_deleted is True
        assert ent is not None and ent.case_deleted is True and ent.status == "case_deleted_archived"
        assert db.query(FeedbackStatusEvent).filter(FeedbackStatusEvent.feedback_id == fb_id, FeedbackStatusEvent.to_status == "case_deleted_archived").count() == 1
        assert db.query(AuditLog).filter(AuditLog.case_id == "P6-DEL-01").count() >= 1
    finally:
        db.close()

    # Hidden from active lists; visible via include_deleted=true
    assert all(x["feedback_id"] != fb_id for x in p6_client.get("/api/learning/feedback").json())
    assert any(x["feedback_id"] == fb_id for x in p6_client.get("/api/learning/feedback?include_deleted=true").json())
    assert all(x["context_id"] != ctx_id for x in p6_client.get("/api/learning/contexts").json())
    assert any(x["context_id"] == ctx_id for x in p6_client.get("/api/learning/contexts?include_deleted=true").json())

    # Re-creating same case_id does not inherit tombstoned feedback or allow mutation
    assert p6_client.post("/api/cases", json={"case_id": "P6-DEL-01", "title": "Fresh Case Same ID"}).status_code == 201
    assert p6_client.get("/api/learning/feedback?case_id=P6-DEL-01").json() == []
    assert p6_client.post("/api/learning/feedback", json={"feedback_text": "reuse", "context_id": ctx_id}).status_code == 422
    assert p6_client.post(f"/api/learning/feedback/{fb_id}/review", json={"decision": "accept", "associated_case_id": "P6-DEL-01"}).status_code == 422
    assert p6_client.post(f"/api/learning/feedback/{fb_id}/clarify", json={"action": "confirm_case", "intended_case_id": "P6-DEL-01"}).status_code == 422
    rpt_meta = p6_client.post("/api/cases/P6-DEL-01/reports/generate?format=json").json()
    rpt_dl = p6_client.get(rpt_meta["download_url"])
    assert rpt_dl.status_code == 200
    rpt_body = rpt_dl.json()
    assert rpt_body["approach3_summary"]["feedback_summary"]["total"] == 0
    metrics = p6_client.get("/api/learning/metrics").json()
    assert metrics["dashboard_metrics"]["feedback_submissions"]["tombstoned_deleted_case_count"] >= 1


def test_d06_d07_d08_jobs_404_whisper_timeout_and_junction_oserror(p6_client: TestClient) -> None:
    # D-06
    assert p6_client.get("/api/cases/DOES-NOT-EXIST-999/jobs").status_code == 404

    # D-07
    resp = p6_client.patch("/api/settings", json={"whisper_timeout_seconds": 210})
    assert resp.status_code == 200
    assert resp.json()["whisper_timeout_seconds"] == 210
    assert load_settings().whisper_timeout_seconds == 210
    p6_client.patch("/api/settings", json={"whisper_timeout_seconds": 120})

    # D-08
    orig_exists = Path.exists
    models_str = str(MODELS_DIR).lower()

    def _fail_models(self: Path) -> bool:
        if models_str in str(self).lower():
            raise OSError("simulated inaccessible junction")
        return orig_exists(self)

    with patch.object(Path, "exists", autospec=True, side_effect=_fail_models):
        assert scan_local_gguf_models() == []
        assert find_valid_whisper_model_dir() is None
        assert detect_optional_system_tools()["whisper_cli"]["model_weights_ready"] is False
