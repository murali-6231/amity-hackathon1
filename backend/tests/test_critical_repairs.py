"""Automated tests for CASEWEAVE v2 Critical Repairs (Human Verification, Anomalies, Reports).

Runs 100% hermetically against an isolated temporary SQLite database, vault, working, and
reports directories so real cases (CW-DEMO-001, CW-SYNTH-ADVANCED-001, CASE-003, CASE-004)
are never modified or polluted.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import uuid
from pathlib import Path

from fastapi.testclient import TestClient
from pypdf import PdfReader
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

V2_BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(V2_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(V2_BACKEND_DIR))

from app.api import routes as routes_mod  # noqa: E402
from app.core import vault as vault_mod  # noqa: E402
from app.database import Base, get_db  # noqa: E402
from app.intelligence import report_generator as rg_mod  # noqa: E402
from app.main import create_app  # noqa: E402


def _make_isolated_client(tmp_path: Path):
    data_dir = tmp_path / "data"
    vault_dir = data_dir / "storage" / "vault"
    working_dir = data_dir / "storage" / "working"
    reports_dir = data_dir / "storage" / "reports"
    for d in (vault_dir, working_dir, reports_dir):
        d.mkdir(parents=True, exist_ok=True)

    db_file = data_dir / "isolated_repair_test.db"
    engine = create_engine(f"sqlite:///{db_file}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    def _override_get_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    orig_routes_sl = routes_mod.SessionLocal
    orig_rg_reports = rg_mod.REPORTS_DIR
    orig_routes_reports = routes_mod.REPORTS_DIR
    orig_vault_dir = vault_mod.VAULT_DIR
    orig_working_dir = vault_mod.WORKING_DIR

    routes_mod.SessionLocal = TestingSession
    rg_mod.REPORTS_DIR = reports_dir
    routes_mod.REPORTS_DIR = reports_dir
    vault_mod.VAULT_DIR = vault_dir
    vault_mod.WORKING_DIR = working_dir

    app = create_app()
    app.dependency_overrides[get_db] = _override_get_db
    client = TestClient(app)

    def _cleanup():
        routes_mod.SessionLocal = orig_routes_sl
        rg_mod.REPORTS_DIR = orig_rg_reports
        routes_mod.REPORTS_DIR = orig_routes_reports
        vault_mod.VAULT_DIR = orig_vault_dir
        vault_mod.WORKING_DIR = orig_working_dir
        engine.dispose()

    return client, TestingSession, reports_dir, _cleanup


def test_human_verification_anomalies_and_reports_end_to_end(tmp_path: Path) -> None:
    client, SessionCls, reports_dir, cleanup = _make_isolated_client(tmp_path)
    try:
        # 1. Create two isolated cases to also verify strict zero cross-case leakage
        c1 = client.post("/api/cases", json={"title": "Repair Verification Alpha", "description": "Isolated test case A"}).json()
        c2 = client.post("/api/cases", json={"title": "Repair Verification Beta", "description": "Isolated test case B"}).json()
        cid1, cid2 = c1["case_id"], c2["case_id"]

        # Upload a file with mismatched extension (.txt containing PNG magic header) + duplicate content into Case 1
        fake_png = b"\x89PNG\r\n\x1a\n" + b"synthetic-mismatch-payload-" + uuid.uuid4().hex.encode()
        up1 = client.post(
            f"/api/cases/{cid1}/evidence/upload?auto_analyze=true&sync=true",
            files=[
                ("files", ("disguised_note.txt", fake_png, "text/plain")),
                ("files", ("duplicate_copy.txt", fake_png, "text/plain")),
            ],
        )
        assert up1.status_code == 200
        ev_ids_1 = [x["evidence_id"] for x in up1.json()["uploaded"]]
        assert len(ev_ids_1) == 2

        # Upload distinct file into Case 2
        up2 = client.post(
            f"/api/cases/{cid2}/evidence/upload?auto_analyze=true&sync=true",
            files=[("files", ("beta_secret_log.txt", b"2026-12-22 10:00:00 BETA_UNIQUE_MARKER_XYZ\n", "text/plain"))],
        )
        assert up2.status_code == 200

        # 2. Verify anomaly detection endpoint + filters (case-isolated!)
        anoms = client.get(f"/api/cases/{cid1}/anomalies").json()
        assert len(anoms) >= 2
        categories = {a["category"] for a in anoms}
        assert "File Signature Mismatch" in categories
        assert "Duplicate Evidence" in categories
        for a in anoms:
            assert a["case_id"] == cid1

        # Rejecting without reason must fail with HTTP 422 (ValidationError)
        fid = anoms[0]["finding_id"]
        bad_rej = client.post(f"/api/anomalies/{fid}/review", json={"verification_status": "Rejected", "investigator_notes": "   "})
        assert bad_rej.status_code == 422

        # Reject with mandatory reason -> Revisit and Confirm -> Check history & persistence
        r1 = client.post(f"/api/anomalies/{fid}/review", json={"verification_status": "Rejected", "investigator_notes": "Known benign test file."})
        assert r1.status_code == 200
        assert r1.json()["verification_status"] == "Rejected"
        assert r1.json()["reviewed_by"]
        assert r1.json()["reviewed_at"]

        r2 = client.post(f"/api/anomalies/{fid}/review", json={"verification_status": "Confirmed", "investigator_notes": "Re-examined hash header; confirmed mismatch."})
        assert r2.status_code == 200
        assert r2.json()["verification_status"] == "Confirmed"

        # Verify status & category filters work
        confirmed_only = client.get(f"/api/cases/{cid1}/anomalies?verification_status=Confirmed").json()
        assert any(a["finding_id"] == fid for a in confirmed_only)
        cat_only = client.get(f"/api/cases/{cid1}/anomalies", params={"category": anoms[0]["category"]}).json()
        assert cat_only and all(a["category"] == anoms[0]["category"] for a in cat_only)

        # Re-running anomaly detection preserves prior review decision and timestamp
        redet = client.post(f"/api/cases/{cid1}/anomalies/detect")
        assert redet.status_code == 200
        matched = [a for a in redet.json() if a["category"] == anoms[0]["category"] and a["title"] == anoms[0]["title"]]
        assert len(matched) == 1
        assert matched[0]["verification_status"] == "Confirmed"
        assert matched[0]["reviewed_by"]

        # 3. Verify Human Review workflow for AI Interpretations (cannot bypass blank rejection reason)
        bad_ai_rej = client.post(
            f"/api/cases/{cid1}/reviews",
            json={"target_type": "ai_interpretation", "target_id": "hypothesis_arena", "decision": "rejected", "notes": ""},
        )
        assert bad_ai_rej.status_code == 422

        ai_rev_1 = client.post(
            f"/api/cases/{cid1}/reviews",
            json={"target_type": "ai_interpretation", "target_id": "hypothesis_arena", "decision": "requires_verification", "notes": "Verify date offsets."},
        )
        assert ai_rev_1.status_code == 201
        ai_rev_2 = client.post(
            f"/api/cases/{cid1}/reviews",
            json={"target_type": "ai_interpretation", "target_id": "hypothesis_arena", "decision": "approved", "notes": "Checked against EVD headers."},
        )
        assert ai_rev_2.status_code == 201

        # Verify review history persists directly in a fresh DB session (simulating backend restart)
        with SessionCls() as fresh_db:
            from app.models import InvestigatorReview
            saved_revs = fresh_db.query(InvestigatorReview).filter(InvestigatorReview.case_id == cid1).all()
            assert len(saved_revs) >= 4
            f_revs = [r for r in saved_revs if r.target_type == "finding"]
            assert any(r.previous_status == "Rejected" and r.new_status == "Confirmed" for r in f_revs)

        # Verify filtered review endpoint & audit logs
        ai_revs = client.get(f"/api/cases/{cid1}/reviews?target_type=ai_interpretation&target_id=hypothesis_arena").json()
        assert len(ai_revs) == 2
        audits = client.get(f"/api/audit-logs?case_id={cid1}").json()
        actions = {a["action"] for a in audits}
        assert "ANOMALY_REVIEWED" in actions
        assert "ANOMALIES_DETECTED" in actions
        assert "INVESTIGATOR_REVIEW_AI_INTERPRETATION" in actions

        # 4. Verify v1_compat exposes reviewedBy & reviewedAt on challenge/contradiction/gap
        ch_list = client.get(f"/api/v1/cases/{cid1}/challenges").json()["challenges"]
        if ch_list:
            assert "reviewedBy" in ch_list[0] and "reviewedAt" in ch_list[0]
        gap_list = client.get(f"/api/v1/cases/{cid1}/evidence-shadow").json()["prioritizedGaps"]
        if gap_list:
            assert "reviewedBy" in gap_list[0] and "reviewedAt" in gap_list[0]

        # 5. Generate PDF + JSON twice rapidly -> verify collision-safe distinct filenames, validity, content & zero leakage
        gen_both_1 = client.post(f"/api/cases/{cid1}/reports/generate?format=both")
        assert gen_both_1.status_code == 200
        b1 = gen_both_1.json()
        assert b1["validated"] is True
        assert b1["page_count"] >= 1
        assert len(b1["content_sha256"]) == 64

        gen_both_2 = client.post(f"/api/cases/{cid1}/reports/generate?format=both")
        assert gen_both_2.status_code == 200
        b2 = gen_both_2.json()
        assert b1["filename"] != b2["filename"]
        assert b1["json_filename"] != b2["json_filename"]

        # Download & validate PDF contents
        dl_pdf = client.get(b1["download_url"])
        assert dl_pdf.status_code == 200
        assert "attachment" in dl_pdf.headers.get("content-disposition", "").lower()
        assert dl_pdf.content.startswith(b"%PDF-")
        pdf_path = reports_dir / b1["filename"]
        pdf_text = "\n".join(pg.extract_text() or "" for pg in PdfReader(str(pdf_path)).pages)
        assert cid1 in pdf_text
        assert "5A. Automated Anomalies & Findings" in pdf_text
        assert matched[0]["finding_id"] in pdf_text
        assert "Review Audit Trail" in pdf_text
        assert "Known benign test file." in pdf_text
        assert "BETA_UNIQUE_MARKER_XYZ" not in pdf_text
        assert cid2 not in pdf_text

        # Download & validate JSON export contents
        dl_json = client.get(b1["json_download_url"])
        assert dl_json.status_code == 200
        assert "attachment" in dl_json.headers.get("content-disposition", "").lower()
        data = json.loads(dl_json.content.decode("utf-8"))
        assert data["case"]["case_id"] == cid1
        assert data["epistemic_summary"]["investigator_confirmed_findings_count"] >= 1
        assert data["epistemic_summary"]["ai_interpretation_reviews_count"] == 2
        assert len(data["machine_generated_findings"]) == len(anoms)
        assert len(data["investigator_approved_conclusions"]["review_audit_trail"]) >= 4
        assert "BETA_UNIQUE_MARKER_XYZ" not in json.dumps(data)

        # Path traversal guard on /api/reports/{filename}
        trav = client.get("/api/reports/..%5C..%5Csettings.json")
        assert trav.status_code in {400, 403, 404}
    finally:
        cleanup()


def test_anomaly_confirm_reject_validation_concurrency_and_restart_persistence(tmp_path: Path) -> None:
    import sqlite3
    from concurrent.futures import ThreadPoolExecutor
    from app.models import AnomalyFinding, AuditLog, InvestigatorReview

    client, SessionCls, _reports_dir, cleanup = _make_isolated_client(tmp_path)
    db_file = tmp_path / "data" / "isolated_repair_test.db"
    try:
        c1 = client.post("/api/cases", json={"title": "Anomaly Lifecycle Alpha"}).json()["case_id"]
        c2 = client.post("/api/cases", json={"title": "Anomaly Lifecycle Beta"}).json()["case_id"]

        fake_png = b"\x89PNG\r\n\x1a\n" + b"anom-lifecycle-payload-" + uuid.uuid4().hex.encode()
        up1 = client.post(
            f"/api/cases/{c1}/evidence/upload?auto_analyze=true&sync=true",
            files=[
                ("files", ("alpha_fake.txt", fake_png, "text/plain")),
                ("files", ("alpha_dup.txt", fake_png, "text/plain")),
            ],
        )
        assert up1.status_code == 200
        up2 = client.post(
            f"/api/cases/{c2}/evidence/upload?auto_analyze=true&sync=true",
            files=[("files", ("beta_fake.txt", fake_png + b"-b", "text/plain"))],
        )
        assert up2.status_code == 200

        anoms_1 = client.get(f"/api/cases/{c1}/anomalies").json()
        anoms_2 = client.get(f"/api/cases/{c2}/anomalies").json()
        assert len(anoms_1) >= 3
        assert len(anoms_2) >= 1
        fid_confirm = anoms_1[0]["finding_id"]
        fid_reject = anoms_1[1]["finding_id"]
        fid_concurrent = anoms_1[2]["finding_id"]
        fid_cross = anoms_2[0]["finding_id"]

        # 1. Invalid finding IDs & empty/non-existent cases fail cleanly
        assert client.post("/api/anomalies/FND-NONEXISTENT-999/review", json={"verification_status": "Confirmed", "investigator_notes": "x"}).status_code == 404
        assert client.post(f"/api/cases/{c1}/anomalies/FND-DOES-NOT-EXIST/review", json={"verification_status": "Confirmed", "investigator_notes": ""}).status_code == 404
        assert client.post("/api/cases/NO-SUCH-CASE/anomalies/FND-ANY/review", json={"verification_status": "Confirmed", "investigator_notes": ""}).status_code == 404

        # 2. Cross-case review attempts must be blocked and leave the target case untouched
        r_cross_path = client.post(
            f"/api/cases/{c1}/anomalies/{fid_cross}/review",
            json={"verification_status": "Confirmed", "investigator_notes": "cross path attempt"},
        )
        assert r_cross_path.status_code == 404
        r_cross_body = client.post(
            f"/api/anomalies/{fid_cross}/review",
            json={"case_id": c1, "verification_status": "Rejected", "investigator_notes": "cross body attempt"},
        )
        assert r_cross_body.status_code == 404
        b_after = client.get(f"/api/cases/{c2}/anomalies").json()
        assert next(x for x in b_after if x["finding_id"] == fid_cross)["verification_status"] == "Requires verification"

        # 3. Successful Confirm via case-scoped route + duplicate confirm rejected with 409
        ok_conf = client.post(
            f"/api/cases/{c1}/anomalies/{fid_confirm}/review",
            json={
                "case_id": c1,
                "verification_status": "Confirmed",
                "investigator_notes": "Confirmed disguised PNG header.",
                "expected_status": "Requires verification",
                "expected_reviewed_at": None,
            },
        )
        assert ok_conf.status_code == 200
        c_data = ok_conf.json()
        assert c_data["verification_status"] == "Confirmed"
        assert c_data["reviewed_by"]
        assert c_data["reviewed_at"]

        dup_conf = client.post(
            f"/api/cases/{c1}/anomalies/{fid_confirm}/review",
            json={
                "case_id": c1,
                "verification_status": "Confirmed",
                "investigator_notes": "Confirmed disguised PNG header.",
            },
        )
        assert dup_conf.status_code == 409

        # 4. Successful Reject with reason + duplicate reject blocked + empty reason rejected (422)
        bad_rej = client.post(
            f"/api/cases/{c1}/anomalies/{fid_reject}/review",
            json={"case_id": c1, "verification_status": "Rejected", "investigator_notes": "   "},
        )
        assert bad_rej.status_code == 422

        ok_rej = client.post(
            f"/api/cases/{c1}/anomalies/{fid_reject}/review",
            json={
                "case_id": c1,
                "verification_status": "Rejected",
                "investigator_notes": "Benign duplicate copy intentionally exported for backup.",
                "expected_status": "Requires verification",
            },
        )
        assert ok_rej.status_code == 200
        rej_data = ok_rej.json()
        assert rej_data["verification_status"] == "Rejected"
        assert rej_data["investigator_notes"] == "Benign duplicate copy intentionally exported for backup."
        assert rej_data["reviewed_at"]

        dup_rej = client.post(
            f"/api/cases/{c1}/anomalies/{fid_reject}/review",
            json={
                "case_id": c1,
                "verification_status": "Rejected",
                "investigator_notes": "Benign duplicate copy intentionally exported for backup.",
            },
        )
        assert dup_rej.status_code == 409

        # 5. Stale optimistic concurrency check prevents silent overwrite (409)
        stale = client.post(
            f"/api/cases/{c1}/anomalies/{fid_confirm}/review",
            json={
                "case_id": c1,
                "verification_status": "Rejected",
                "investigator_notes": "Stale tab tried to reject already-confirmed finding.",
                "expected_status": "Requires verification",
            },
        )
        assert stale.status_code == 409

        # 6. Concurrent review attempts against the same finding: exactly one succeeds (200), one conflicts (409)
        def _submit_concurrent(status_val: str, note_val: str) -> int:
            resp = client.post(
                f"/api/cases/{c1}/anomalies/{fid_concurrent}/review",
                json={
                    "case_id": c1,
                    "verification_status": status_val,
                    "investigator_notes": note_val,
                    "expected_status": "Requires verification",
                },
            )
            return resp.status_code

        with ThreadPoolExecutor(max_workers=2) as pool:
            f1 = pool.submit(_submit_concurrent, "Confirmed", "Concurrent A confirmed.")
            f2 = pool.submit(_submit_concurrent, "Rejected", "Concurrent B rejected.")
            statuses = sorted([f1.result(), f2.result()])
        assert statuses == [200, 409]

        # 7. Re-running anomaly detection preserves finding_id, decisions, timestamps, notes & review history!
        redet = client.post(f"/api/cases/{c1}/anomalies/detect")
        assert redet.status_code == 200
        after_det = {x["finding_id"]: x for x in redet.json()}
        assert fid_confirm in after_det and after_det[fid_confirm]["verification_status"] == "Confirmed"
        assert fid_reject in after_det and after_det[fid_reject]["verification_status"] == "Rejected"
        assert after_det[fid_reject]["investigator_notes"] == "Benign duplicate copy intentionally exported for backup."

        # Check rejected anomaly is preserved in findings list & summary counts but excluded from pending/top_findings Review Needed
        sum_c1 = client.get(f"/api/cases/{c1}/summary").json()
        assert sum_c1["counts"]["confirmed_anomalies"] >= 1
        assert sum_c1["counts"]["rejected_anomalies"] >= 1
        assert all(tf["finding_id"] != fid_reject for tf in sum_c1["top_findings"])

        # 8. Re-open DB directly (simulating restart) and verify rows, InvestigatorReview history, & AuditLog records
        cleanup()
        conn = sqlite3.connect(str(db_file))
        try:
            row_c = conn.execute("SELECT verification_status, reviewed_by, reviewed_at, investigator_notes FROM anomaly_findings WHERE finding_id = ?", (fid_confirm,)).fetchone()
            row_r = conn.execute("SELECT verification_status, reviewed_by, reviewed_at, investigator_notes FROM anomaly_findings WHERE finding_id = ?", (fid_reject,)).fetchone()
            assert row_c is not None and row_c[0] == "Confirmed" and row_c[1] and row_c[2]
            assert row_r is not None and row_r[0] == "Rejected" and row_r[1] and row_r[2] and "backup" in row_r[3]
            revs_c = conn.execute("SELECT COUNT(*) FROM investigator_reviews WHERE target_type='finding' AND target_id=?", (fid_confirm,)).fetchone()[0]
            revs_r = conn.execute("SELECT COUNT(*) FROM investigator_reviews WHERE target_type='finding' AND target_id=?", (fid_reject,)).fetchone()[0]
            revs_conc = conn.execute("SELECT COUNT(*) FROM investigator_reviews WHERE target_type='finding' AND target_id=?", (fid_concurrent,)).fetchone()[0]
            assert revs_c == 1 and revs_r == 1 and revs_conc == 1
            aud_cnt = conn.execute("SELECT COUNT(*) FROM audit_logs WHERE case_id=? AND action='ANOMALY_REVIEWED'", (c1,)).fetchone()[0]
            assert aud_cnt == 3
        finally:
            conn.close()
    finally:
        cleanup()
