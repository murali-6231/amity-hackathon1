"""Phase 9 security hardening, portable Ollama discovery, isolation, and reliability tests."""

from __future__ import annotations

import io
import json
import os
import secrets
import shutil
import stat
import tempfile
import zipfile
from pathlib import Path
import sys

import pytest
from fastapi.testclient import TestClient

TEST_P9_DIR = Path(tempfile.mkdtemp(prefix="caseweave_v2_p9_sec_"))
os.environ["CASEWEAVE_V2_DATA_DIR"] = str(TEST_P9_DIR)
os.environ["CASEWEAVE_V2_DB_PATH"] = str(TEST_P9_DIR / "p9_sec.db")

V2_BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(V2_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(V2_BACKEND_DIR))

from app import config as cfg  # noqa: E402
from app.ai.providers import OllamaLocalProvider  # noqa: E402
from app.core.audit import record_audit  # noqa: E402
from app.core.security import is_allowed_local_password  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.main import _recover_interrupted_processing_jobs, _sync_configured_local_user, app  # noqa: E402
from app.models import AuditLog, Case, EvidenceFile, JobStatus, User  # noqa: E402


@pytest.fixture(scope="module")
def p9_client():
    with TestClient(app) as tc:
        yield tc
    shutil.rmtree(TEST_P9_DIR, ignore_errors=True)


def test_portable_tool_binary_discovery_and_oserror_resilience(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # Nested staging checkout pattern: <root>/.tools/ollama/ollama.exe with V2_ROOT two levels down
    root_dir = tmp_path / "SBH"
    staged_v2 = root_dir / "staging_phase5c" / "caseweave_v2"
    staged_v2.mkdir(parents=True)
    exe_name = "ollama.exe" if os.name == "nt" else "ollama"
    parent_tools = root_dir / ".tools" / "ollama"
    parent_tools.mkdir(parents=True)
    expected_parent_bin = parent_tools / exe_name
    expected_parent_bin.write_bytes(b"stub-ollama-binary")

    monkeypatch.setattr(cfg.shutil, "which", lambda _name: None)
    monkeypatch.setattr(cfg, "V2_ROOT", staged_v2)
    monkeypatch.delenv("CASEWEAVE_V2_TOOLS_DIR", raising=False)
    monkeypatch.delenv("CASEWEAVE_TOOLS_DIR", raising=False)

    found = cfg.resolve_tool_binary("ollama")
    assert found is not None
    assert Path(found).resolve() == expected_parent_bin.resolve()

    # Env override takes precedence over parent .tools
    override_dir = tmp_path / "custom_tools"
    override_bin = override_dir / "ollama" / exe_name
    override_bin.parent.mkdir(parents=True)
    override_bin.write_bytes(b"override-ollama")
    monkeypatch.setenv("CASEWEAVE_V2_TOOLS_DIR", str(override_dir))
    assert Path(cfg.resolve_tool_binary("ollama") or "").resolve() == override_bin.resolve()

    # OSError / PermissionError on inaccessible directories does not crash resolution
    orig_exists = Path.exists

    def flaky_exists(self: Path) -> bool:
        if "custom_tools" in str(self):
            raise PermissionError("sandbox blocked")
        return orig_exists(self)

    monkeypatch.setattr(Path, "exists", flaky_exists)
    fallback_found = cfg.resolve_tool_binary("ollama")
    assert fallback_found is not None
    assert Path(fallback_found).resolve() == expected_parent_bin.resolve()


def test_host_approved_ollama_discovery_when_requested() -> None:
    if os.environ.get("CASEWEAVE_EXPECT_HOST_OLLAMA") != "1":
        return
    resolved = cfg.resolve_tool_binary("ollama")
    assert resolved is not None, "Expected staging to discover approved local Ollama binary"
    assert resolved.lower().endswith("ollama.exe")
    assert Path(resolved).exists()
    health = OllamaLocalProvider().check_health(
        cfg.RuntimeSettings(ollama_enabled=True, ollama_model="qwen2.5:1.5b")
    )
    assert health.binary_installed is True
    tools = cfg.detect_optional_system_tools()
    assert tools["ffmpeg"]["available"] is True


def test_sec01_evidence_download_inline_restrictions_vault_containment_and_headers(p9_client: TestClient) -> None:
    assert p9_client.post("/api/cases", json={"case_id": "P9-SEC1", "title": "Download Security"}).status_code == 201

    valid_png = (
        b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
        b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc```\x00\x00"
        b"\x00\x04\x00\x01\xf6\x178U\x00\x00\x00\x00IEND\xaeB`\x82"
    )
    svg_xss = b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'
    html_xss = b"<!doctype html><html><body><script>alert(2)</script></body></html>"

    up = p9_client.post(
        "/api/cases/P9-SEC1/evidence/upload?auto_analyze=false&sync=true",
        files=[
            ("files", ("photo.png", valid_png, "image/png")),
            ("files", ("vector.svg", svg_xss, "image/svg+xml")),
            ("files", ("page.html", html_xss, "text/html")),
        ],
    )
    assert up.status_code == 200
    items = {item["original_filename"]: item["evidence_id"] for item in up.json()["uploaded"]}

    # Safe raster PNG allows inline with nosniff + no-store
    r_png = p9_client.get(f"/api/evidence/{items['photo.png']}/download?inline=true")
    assert r_png.status_code == 200
    assert r_png.headers["content-disposition"].lower().startswith("inline;")
    assert r_png.headers.get("x-content-type-options", "").lower() == "nosniff"
    assert r_png.headers.get("cache-control", "").lower() == "no-store"

    # SVG and HTML must never be served inline even if ?inline=true is supplied
    for fname in ("vector.svg", "page.html"):
        r_active = p9_client.get(f"/api/evidence/{items[fname]}/download?inline=true")
        assert r_active.status_code == 200
        assert r_active.headers["content-disposition"].lower().startswith("attachment;")
        assert r_active.headers.get("x-content-type-options", "").lower() == "nosniff"
        assert r_active.headers.get("cache-control", "").lower() == "no-store"

    # Tampered DB stored_vault_path pointing outside VAULT_DIR must be rejected
    outside_secret = TEST_P9_DIR / "outside_secret.txt"
    outside_secret.write_text("TOP SECRET OUTSIDE VAULT", encoding="utf-8")
    db = SessionLocal()
    try:
        ev = db.query(EvidenceFile).filter(EvidenceFile.evidence_id == items["page.html"]).first()
        assert ev is not None
        original_vp = ev.stored_vault_path
        ev.stored_vault_path = str(outside_secret)
        db.commit()
        r_escape = p9_client.get(f"/api/evidence/{items['page.html']}/download")
        assert r_escape.status_code == 404
        ev.stored_vault_path = original_vp
        db.commit()
    finally:
        db.close()

    # Report generation + headers + path traversal rejection
    rep = p9_client.post("/api/cases/P9-SEC1/reports/generate-json")
    assert rep.status_code == 200
    r_rep = p9_client.get(rep.json()["download_url"])
    assert r_rep.status_code == 200
    assert r_rep.headers["content-disposition"].lower().startswith("attachment;")
    assert r_rep.headers.get("x-content-type-options", "").lower() == "nosniff"
    assert r_rep.headers.get("cache-control", "").lower() == "no-store"
    assert p9_client.get("/api/reports/..%2F..%2Fp9_sec.db").status_code in {400, 404}


def test_sec02_zip_symlink_and_traversal_and_dataset_containment(p9_client: TestClient) -> None:
    assert p9_client.post("/api/cases", json={"case_id": "P9-ZIP", "title": "Archive Guardrails"}).status_code == 201

    # 1. ZIP containing a POSIX symlink entry + normal note
    buf_sym = io.BytesIO()
    with zipfile.ZipFile(buf_sym, "w") as zf:
        sym_info = zipfile.ZipInfo("leak_link.txt")
        sym_info.create_system = 3  # Unix
        sym_info.external_attr = (stat.S_IFLNK | 0o777) << 16
        zf.writestr(sym_info, str(TEST_P9_DIR / "p9_sec.db"))
        zf.writestr("safe_note.txt", "2026-06-01T10:00:00Z Investigator checked terminal WS-09.\n")

    up_sym = p9_client.post(
        "/api/cases/P9-ZIP/evidence/upload?auto_analyze=true&sync=true",
        files=[("files", ("with_symlink.zip", buf_sym.getvalue(), "application/zip"))],
    )
    assert up_sym.status_code == 200
    ev_sym = up_sym.json()["uploaded"][0]
    assert ev_sym["status"] == "Partially analysed"
    assert any("symlink" in w.lower() for w in ev_sym["warnings"])
    extract_folder = cfg.WORKING_DIR / "P9-ZIP" / f"{ev_sym['evidence_id']}_extracted"
    assert not (extract_folder / "leak_link.txt").exists()
    assert not (extract_folder / "leak_link.txt").is_symlink()

    # 2. ZIP path traversal must trigger zip_security_gate
    buf_trav = io.BytesIO()
    with zipfile.ZipFile(buf_trav, "w") as zf:
        zf.writestr("../../outside_p9.txt", "malicious escape")
    up_trav = p9_client.post(
        "/api/cases/P9-ZIP/evidence/upload?auto_analyze=true&sync=true",
        files=[("files", ("traversal.zip", buf_trav.getvalue(), "application/zip"))],
    )
    assert up_trav.status_code == 200
    ev_trav = up_trav.json()["uploaded"][0]
    assert ev_trav["status"] == "Processing failed"
    assert ev_trav["extraction_method"] == "zip_security_gate"
    assert not (cfg.WORKING_DIR / "outside_p9.txt").exists()

    # 3. Dataset local import outside allowlisted DATASETS_DIR must be rejected by ValidationError (422)
    datasets = p9_client.get("/api/datasets").json()
    assert len(datasets) >= 1
    ds_id = datasets[0]["dataset_id"]
    outside_ds = TEST_P9_DIR / "not_allowlisted.csv"
    outside_ds.write_text("col\nval\n", encoding="utf-8")
    r_ds = p9_client.post(
        f"/api/datasets/{ds_id}/import-local",
        json={"local_path": str(outside_ds)},
    )
    assert r_ds.status_code == 422
    assert r_ds.json().get("error") == "VALIDATION_ERROR"


def test_auth_loopback_cors_and_cross_case_isolation(p9_client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    # Non-localhost AI endpoint rejected with ValidationError (422)
    bad_url = p9_client.patch("/api/settings", json={"ollama_base_url": "https://remote-llm.example.com:11434"})
    assert bad_url.status_code == 422

    # CORS rejects untrusted external origin, permits localhost
    r_bad_cors = p9_client.get("/api/health", headers={"Origin": "https://evil.example.com"})
    assert r_bad_cors.status_code == 200
    assert "access-control-allow-origin" not in {k.lower() for k in r_bad_cors.headers.keys()}
    r_ok_cors = p9_client.get("/api/health", headers={"Origin": "http://127.0.0.1:8001"})
    assert r_ok_cors.headers.get("access-control-allow-origin") == "http://127.0.0.1:8001"

    # Tampered settings.json non-localhost URL sanitized on load_settings()
    orig_settings_raw = cfg.SETTINGS_FILE.read_text(encoding="utf-8")
    try:
        tampered = json.loads(orig_settings_raw)
        tampered["ollama_base_url"] = "http://10.0.0.5:11434"
        tampered["ollama_enabled"] = True
        cfg.SETTINGS_FILE.write_text(json.dumps(tampered), encoding="utf-8")
        reloaded = cfg.load_settings()
        assert cfg.is_localhost_url(reloaded.ollama_base_url)
        assert reloaded.ollama_enabled is False
    finally:
        cfg.SETTINGS_FILE.write_text(orig_settings_raw, encoding="utf-8")

    # Local login must refuse enabling without configured user, reject weak defaults, and enforce explicit credentials
    no_user_enable = p9_client.patch("/api/settings", json={"auth_mode": "local_login"})
    assert no_user_enable.status_code == 422
    assert no_user_enable.json().get("error") == "VALIDATION_ERROR"

    assert is_allowed_local_password("password") is False
    assert is_allowed_local_password("12345678") is False
    assert is_allowed_local_password("short") is False

    # Unset or weak CASEWEAVE_V2_LOCAL_PASSWORD must leave users table empty
    monkeypatch.delenv("CASEWEAVE_V2_LOCAL_PASSWORD", raising=False)
    _sync_configured_local_user()
    monkeypatch.setenv("CASEWEAVE_V2_LOCAL_PASSWORD", "password")
    _sync_configured_local_user()
    db_chk = SessionLocal()
    try:
        assert db_chk.query(User).count() == 0
    finally:
        db_chk.close()

    # Configure explicit random password via env, verify local_login works and rejects invalid/weak creds
    ephemeral_pw = secrets.token_urlsafe(16)
    assert is_allowed_local_password(ephemeral_pw) is True
    monkeypatch.setenv("CASEWEAVE_V2_LOCAL_PASSWORD", ephemeral_pw)
    _sync_configured_local_user()

    assert p9_client.patch("/api/settings", json={"auth_mode": "local_login"}).status_code == 200
    try:
        assert p9_client.get("/api/cases").status_code == 401
        assert p9_client.get("/api/cases", headers={"Authorization": "Bearer forged.token.value"}).status_code == 401
        assert p9_client.post("/api/auth/login", json={"username": "investigator", "password": "password"}).status_code == 401
        assert p9_client.get("/api/health").status_code == 200
        login = p9_client.post("/api/auth/login", json={"username": "investigator", "password": ephemeral_pw})
        assert login.status_code == 200
        token = login.json()["token"]
        assert p9_client.get("/api/cases", headers={"Authorization": f"Bearer {token}"}).status_code == 200
        assert p9_client.patch("/api/settings", json={"auth_mode": "demo"}, headers={"Authorization": f"Bearer {token}"}).status_code == 200
    finally:
        cfg.update_settings({"auth_mode": "demo"})

    # Cross-case isolation & SQL injection literal safety
    sqli_title = "Case '; DROP TABLE cases; --"
    assert p9_client.post("/api/cases", json={"case_id": "P9-ISO-A", "title": sqli_title}).status_code == 201
    assert p9_client.post("/api/cases", json={"case_id": "P9-ISO-B", "title": "Isolated Target B"}).status_code == 201

    assert p9_client.post(
        "/api/cases/P9-ISO-A/evidence/upload?auto_analyze=true&sync=true",
        files=[("files", ("spoof.png", b"NOT A PNG PLAIN TEXT SPOOF", "image/png"))],
    ).status_code == 200
    assert p9_client.post("/api/cases/P9-ISO-A/anomalies/detect").status_code == 200
    anomalies_a = p9_client.get("/api/cases/P9-ISO-A/anomalies").json()
    assert len(anomalies_a) >= 1
    fid = anomalies_a[0]["finding_id"]
    assert p9_client.post(
        f"/api/cases/P9-ISO-B/anomalies/{fid}/review",
        json={"verification_status": "Confirmed", "investigator_notes": "Cross case attempt"},
    ).status_code == 404
    body_mis = p9_client.post(
        f"/api/cases/P9-ISO-A/anomalies/{fid}/review",
        json={"case_id": "P9-ISO-B", "verification_status": "Confirmed", "investigator_notes": "Body mismatch"},
    )
    assert body_mis.status_code == 422
    assert body_mis.json().get("error") == "VALIDATION_ERROR"

    # Feedback route mismatch rejected with ValidationError (422)
    fb_mismatch = p9_client.post(
        "/api/cases/P9-ISO-B/feedback",
        json={"feedback_text": "check iso", "explicit_case_id": "P9-ISO-A"},
    )
    assert fb_mismatch.status_code == 422

    # SQL injection search returns literal match without corrupting cases table
    search_resp = p9_client.get("/api/cases", params={"search": "DROP TABLE cases"})
    assert search_resp.status_code == 200
    assert any(c["case_id"] == "P9-ISO-A" and c["title"] == sqli_title for c in search_resp.json())


def test_audit_redaction_and_startup_interrupted_job_recovery(p9_client: TestClient) -> None:
    db = SessionLocal()
    try:
        record_audit(
            db,
            actor="SecurityTester",
            action="P9_REDACTION_CHECK",
            details={
                "safe_key": "ok",
                "raw_text": "SENSITIVE RAW EVIDENCE",
                "extracted_text": "SENSITIVE EXTRACT",
                "password": "secret-password",
                "token": "secret-bearer-token",
            },
            commit=True,
        )
        log = (
            db.query(AuditLog)
            .filter(AuditLog.action == "P9_REDACTION_CHECK")
            .order_by(AuditLog.log_id.desc())
            .first()
        )
        assert log is not None
        details = json.loads(log.details_json)
        assert details["safe_key"] == "ok"
        assert details["raw_text"] == "[REDACTED]"
        assert details["extracted_text"] == "[REDACTED]"
        assert details["password"] == "[REDACTED]"
        assert details["token"] == "[REDACTED]"

        # Inject orphaned Processing evidence & Running job, verify startup recovery marks both terminal
        cid = "P9-RECOV"
        db.add(Case(case_id=cid, title="Recovery Test"))
        db.add(
            EvidenceFile(
                evidence_id="EVD-P9-REC",
                case_id=cid,
                original_filename="stuck.log",
                safe_filename="stuck.log",
                stored_vault_path="x",
                working_copy_path="y",
                sha256_hash="0" * 64,
                status="Processing",
            )
        )
        db.add(
            JobStatus(
                job_id="JOB-P9-REC",
                case_id=cid,
                evidence_id="EVD-P9-REC",
                job_type="evidence_analysis",
                status="running",
                progress=45,
                message="In progress before crash",
            )
        )
        db.commit()

        rec = _recover_interrupted_processing_jobs(db)
        assert rec["recovered_evidence"] >= 1
        assert rec["recovered_jobs"] >= 1

        ev = db.query(EvidenceFile).filter(EvidenceFile.evidence_id == "EVD-P9-REC").first()
        jb = db.query(JobStatus).filter(JobStatus.job_id == "JOB-P9-REC").first()
        assert ev is not None and ev.status == "Processing failed"
        assert jb is not None and jb.status == "failed"
    finally:
        db.close()
