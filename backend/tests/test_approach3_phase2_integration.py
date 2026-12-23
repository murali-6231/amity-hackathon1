"""Phase 2 integration tests: 10-metric Intelligence Dashboard, assistant.py, report_generator.py, audit filtering, and promotion gates."""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfReader


TEST_P2_DIR = Path(tempfile.mkdtemp(prefix="caseweave_v2_p2_integ_"))
os.environ["CASEWEAVE_V2_DATA_DIR"] = str(TEST_P2_DIR)
os.environ["CASEWEAVE_V2_DB_PATH"] = str(TEST_P2_DIR / "p2_integ.db")

V2_BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(V2_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(V2_BACKEND_DIR))

from app.config import REPORTS_DIR  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.intelligence.approach3.common import PAIRWISE_SCORER_ALGORITHM_ID  # noqa: E402
from app.intelligence.approach3.learning_pipeline import compare_policies_benchmark  # noqa: E402
from app.main import app  # noqa: E402
from app.models import (  # noqa: E402
    AnomalyFinding,
    ContradictionRecord,
    EvidenceSelectionDecision,
    LearningPolicyVersion,
    PolicyBenchmarkComparison,
    ValidatedLearningRecord,
)


@pytest.fixture(scope="module")
def p2_client():
    with TestClient(app) as tc:
        yield tc
    shutil.rmtree(TEST_P2_DIR, ignore_errors=True)


def _upload(client: TestClient, case_id: str, files: list[tuple[str, bytes]]) -> list[dict]:
    resp = client.post(
        f"/api/cases/{case_id}/evidence/upload?auto_analyze=true",
        files=[("files", (name, data, "text/plain")) for name, data in files],
    )
    assert resp.status_code == 200, resp.text
    ev_res = client.get(f"/api/cases/{case_id}/evidence")
    assert ev_res.status_code == 200
    return ev_res.json()


def test_p2_01_dashboard_empty_state_has_no_fabricated_metrics(p2_client: TestClient) -> None:
    res = p2_client.get("/api/learning/metrics")
    assert res.status_code == 200
    data = res.json()
    assert data["has_data"] is False
    assert data["overall_avg_reasoning_loops"] is None
    dm = data["dashboard_metrics"]
    assert dm["cases"]["total"] == 0
    assert dm["evidence_and_processing"]["total"] == 0
    assert dm["anomalies_and_reviews"]["total"] == 0
    assert dm["feedback_submissions"]["total"] == 0
    assert dm["feedback_validation_outcomes"]["total_evaluated"] == 0
    assert dm["justification_quality"]["available"] is False
    assert dm["justification_quality"]["citation_validity_rate"] is None
    assert dm["justification_quality"]["provenance_completeness_avg"] is None
    assert dm["confidence_and_abstention"]["avg_confidence"] is None
    assert dm["confidence_and_abstention"]["abstention_rate"] is None
    assert dm["verified_corrections_incorporated"]["verified_learning_records_count"] == 0
    assert dm["baseline_vs_improved"]["available"] is False
    assert dm["baseline_vs_improved"]["status"] == "no_benchmark_run_yet"
    raw = json.dumps(data).lower()
    assert "penalty" not in raw
    assert "failure_counter" not in raw


def test_p2_02_assistant_and_report_integration_preserve_safety_and_unverified_isolation(p2_client: TestClient) -> None:
    p2_client.post("/api/cases", json={"case_id": "P2-A", "title": "Port Cargo Audit"})
    files = _upload(
        p2_client,
        "P2-A",
        [
            ("cargo_manifest.txt", b"2026-11-15T09:00:00Z Vehicle MH-01-XY-7788 dispatched with 500 units.\n"),
            ("gate_exit.txt", b"2026-11-15T09:10:00Z Vehicle MH-01-XY-7788 exited gate with 320 units.\n"),
        ],
    )
    manifest_id = next(f["evidence_id"] for f in files if f["original_filename"] == "cargo_manifest.txt")
    gate_id = next(f["evidence_id"] for f in files if f["original_filename"] == "gate_exit.txt")

    # Submit unverified/rejected feedback containing bogus token; must NEVER influence assistant or verified learning
    rej_fb = p2_client.post(
        "/api/cases/P2-A/feedback",
        json={
            "feedback_text": "MAGICAL_UNVERIFIED_TOKEN proves EVD-NOPE-888 replaced cargo.",
            "explicit_case_id": "P2-A",
            "start_new_context": True,
        },
    ).json()["feedback"]
    assert rej_fb["validation_outcome"] == "REJECTED"

    # Assistant query read-only default (persist_justification=False)
    db = SessionLocal()
    try:
        dec_count_before = db.query(EvidenceSelectionDecision).count()
    finally:
        db.close()

    q_ro = p2_client.post(
        "/api/cases/P2-A/assistant/query",
        json={"question": "What happened with vehicle MH-01-XY-7788 cargo units?"},
    )
    assert q_ro.status_code == 200, q_ro.text
    ro_body = q_ro.json()
    assert ro_body["approach3_justification"] is not None
    assert ro_body["approach3_justification"]["persisted"] is False
    assert ro_body["approach3_justification"]["decision_id"] is None
    assert ro_body["confidence_assessment"] is not None
    assert "MAGICAL_UNVERIFIED_TOKEN" not in json.dumps(ro_body)

    db = SessionLocal()
    try:
        assert db.query(EvidenceSelectionDecision).count() == dec_count_before
    finally:
        db.close()

    # Assistant query with persist_justification=True creates traceable EvidenceSelectionDecision
    q_persist = p2_client.post(
        "/api/cases/P2-A/assistant/query",
        json={"question": "Compare cargo_manifest and gate_exit for MH-01-XY-7788", "persist_justification": True},
    )
    assert q_persist.status_code == 200
    a3j = q_persist.json()["approach3_justification"]
    assert a3j["persisted"] is True
    assert a3j["decision_id"] is not None

    # Create valid feedback & incorporate via self-correction so report reflects both verified and excluded unverified feedback
    sel = p2_client.post(
        "/api/cases/P2-A/justification/select",
        json={"query_or_task": "cargo manifest vehicle units", "top_k": 1, "run_adaptive_correction": False},
    ).json()["decision"]
    ok_fb = p2_client.post(
        "/api/cases/P2-A/feedback",
        json={
            "feedback_text": f"Gate log {gate_id} corroborates manifest {manifest_id} discrepancy.",
            "feedback_category": "missed_evidence",
            "decision_id": sel["decision_id"],
            "explicit_case_id": "P2-A",
            "referenced_evidence": [{"evidence_id": gate_id, "source_location": "extracted_text"}],
            "expected_selected_evidence_ids": [manifest_id, gate_id],
            "start_new_context": True,
        },
    ).json()["feedback"]
    assert ok_fb["validation_outcome"] == "ACCEPTED"
    corr = p2_client.post(
        f"/api/justification/decisions/{sel['decision_id']}/self-correct",
        json={"feedback_id": ok_fb["feedback_id"]},
    ).json()
    assert corr["learning_record_id"] is not None

    # Generate JSON + PDF report and verify Section 10 + approach3_summary
    rpt = p2_client.post("/api/cases/P2-A/reports/generate?format=both")
    assert rpt.status_code == 200, rpt.text
    rbody = rpt.json()
    assert rbody["validated"] is True
    json_path = REPORTS_DIR / rbody["json_filename"]
    pdf_path = REPORTS_DIR / rbody["filename"]
    parsed_json = json.loads(json_path.read_text(encoding="utf-8"))
    a3_rep = parsed_json["approach3_summary"]
    assert a3_rep["genuine_rl_implemented"] is False
    assert a3_rep["decisions_total"] >= 2
    assert a3_rep["feedback_summary"]["total"] == 2
    assert a3_rep["feedback_summary"]["unverified_excluded_from_learning"] == 1
    assert a3_rep["verified_learning_records_count"] == 1

    reader = PdfReader(str(pdf_path))
    full_pdf_text = "\n".join(page.extract_text() or "" for page in reader.pages)
    assert "Approach 3" in full_pdf_text
    assert "Offline" in full_pdf_text or "Baseline" in full_pdf_text


def test_p2_03_all_10_dashboard_metrics_match_persisted_records(p2_client: TestClient) -> None:
    # Add an unrelated abstention decision and review 1 anomaly finding
    p2_client.post(
        "/api/cases/P2-A/justification/select",
        json={"query_or_task": "cryptocurrency ledger mnemonic phrase", "top_k": 3, "run_adaptive_correction": False},
    )
    anoms = p2_client.get("/api/cases/P2-A/anomalies").json()
    if anoms:
        p2_client.post(
            f"/api/cases/P2-A/anomalies/{anoms[0]['finding_id']}/review",
            json={"verification_status": "Confirmed", "investigator_notes": "Verified discrepancy during audit."},
        )

    # Run a held-out policy benchmark on a separate case (so metric #10 is populated)
    p2_client.post("/api/cases", json={"case_id": "P2-HO", "title": "Held Out Warehouse"})
    ev_ho = _upload(p2_client, "P2-HO", [("ho.txt", b"2026-11-18T12:00:00Z Shipment note.\n")])[0]
    db = SessionLocal()
    try:
        db.add(LearningPolicyVersion(
            policy_version="pol-p2-cand",
            algorithm_name=PAIRWISE_SCORER_ALGORITHM_ID,
            is_active=False,
            status="candidate",
            feature_weights_json=json.dumps({
                "tfidf_relevance": 2.15, "entity_overlap": 1.6, "cross_file_corroboration": 1.35,
                "finding_and_conflict_signal": 1.45, "extraction_completeness": 0.9, "integrity_verified": 0.45,
                "temporal_match": 0.75, "device_record_match": 0.55, "bias": -1.25, "selection_threshold": 0.42,
            }),
        ))
        db.add(ValidatedLearningRecord(
            learning_id="LRN-P2-HO",
            source_case_id="P2-HO",
            dataset_split="held_out_test",
            validation_result="verified",
            corrected_selection_json=json.dumps([ev_ho["evidence_id"]]),
            feature_vector_json=json.dumps({"tfidf_relevance": 0.4}),
        ))
        db.commit()
        compare_policies_benchmark(
            db,
            baseline_policy_version="pol-v1.0-baseline",
            candidate_policy_version="pol-p2-cand",
            heldout_case_ids=["P2-HO"],
        )
    finally:
        db.close()

    m = p2_client.get("/api/learning/metrics").json()
    assert m["has_data"] is True
    dm = m["dashboard_metrics"]
    assert dm["cases"]["total"] == 2
    assert dm["evidence_and_processing"]["total"] == 3
    assert dm["evidence_and_processing"]["hash_verified_both"] == 3
    assert dm["anomalies_and_reviews"]["total"] >= len(anoms)
    if anoms:
        assert dm["anomalies_and_reviews"]["confirmed"] == 1
        assert dm["anomalies_and_reviews"]["investigator_reviews_total"] >= 1
    assert dm["feedback_submissions"]["total"] == 2
    assert dm["feedback_submissions"]["incorporated_count"] == 1
    assert dm["feedback_validation_outcomes"]["accepted"] == 1
    assert dm["feedback_validation_outcomes"]["rejected"] == 1
    assert dm["justification_quality"]["available"] is True
    assert dm["justification_quality"]["evidence_selection_decisions"] >= 3
    assert dm["justification_quality"]["citation_validity_rate"] == 1.0
    assert dm["justification_quality"]["epistemic_separation_coverage"] == 1.0
    assert dm["reasoning_iterations"]["total_genuine_correction_loops"] >= 1
    assert dm["confidence_and_abstention"]["assessed_decisions"] >= 4
    assert dm["confidence_and_abstention"]["abstained_count"] >= 1
    assert dm["confidence_and_abstention"]["abstention_rate"] > 0.0
    assert dm["verified_corrections_incorporated"]["verified_learning_records_count"] == 2
    assert dm["verified_corrections_incorporated"]["split_leakage_detected"] is False
    assert dm["baseline_vs_improved"]["available"] is True
    assert dm["baseline_vs_improved"]["candidate_policy_version"] == "pol-p2-cand"
    assert dm["baseline_vs_improved"]["ground_truth_status"] == "independent_ground_truth_available"


def test_p2_04_policy_promotion_blocked_on_insufficient_gt_or_unmeasured_metrics(p2_client: TestClient) -> None:
    p2_client.post("/api/cases", json={"case_id": "P2-NO-GT", "title": "No Ground Truth Case"})
    _upload(p2_client, "P2-NO-GT", [("plain.txt", b"Standard inventory log.\n")])
    db = SessionLocal()
    try:
        db.query(AnomalyFinding).filter(AnomalyFinding.case_id == "P2-NO-GT").delete()
        db.query(ContradictionRecord).filter(ContradictionRecord.case_id == "P2-NO-GT").delete()
        db.add(LearningPolicyVersion(
            policy_version="pol-p2-nogt",
            algorithm_name=PAIRWISE_SCORER_ALGORITHM_ID,
            is_active=False,
            status="candidate",
            feature_weights_json=json.dumps({
                "tfidf_relevance": 2.3, "entity_overlap": 1.6, "cross_file_corroboration": 1.35,
                "finding_and_conflict_signal": 1.45, "extraction_completeness": 0.9, "integrity_verified": 0.45,
                "temporal_match": 0.75, "device_record_match": 0.55, "bias": -1.25, "selection_threshold": 0.42,
            }),
        ))
        db.commit()
        comp = compare_policies_benchmark(
            db,
            baseline_policy_version="pol-v1.0-baseline",
            candidate_policy_version="pol-p2-nogt",
            heldout_case_ids=["P2-NO-GT"],
            auto_promote_if_better=True,
        )
        assert comp["promotion_decision"] == "insufficient_ground_truth"
        cand_row = db.query(LearningPolicyVersion).filter(LearningPolicyVersion.policy_version == "pol-p2-nogt").first()
        assert cand_row.is_active is False
    finally:
        db.close()

    # Manual /promote MUST also reject insufficient_ground_truth!
    r_gt = p2_client.post(
        "/api/learning/policies/promote",
        json={"candidate_policy_version": "pol-p2-nogt", "reason": "Attempt override"},
    )
    assert r_gt.status_code == 422

    # Manual /promote MUST reject unmeasured core benchmark metrics!
    db = SessionLocal()
    try:
        db.add(LearningPolicyVersion(
            policy_version="pol-p2-unmeas",
            algorithm_name=PAIRWISE_SCORER_ALGORITHM_ID,
            is_active=False,
            status="candidate",
        ))
        db.add(PolicyBenchmarkComparison(
            comparison_id="PBNC-UNMEAS-TEST",
            baseline_policy_version="pol-v1.0-baseline",
            candidate_policy_version="pol-p2-unmeas",
            heldout_case_ids_json=json.dumps(["P2-HO"]),
            baseline_metrics_json=json.dumps({"ground_truth_status": "independent_ground_truth_available"}),
            candidate_metrics_json=json.dumps({
                "ground_truth_status": "independent_ground_truth_available",
                "evidence_selection_accuracy": 0.8,
                "citation_validity_rate": 1.0,
                "confidence_calibration_accuracy": None,
            }),
            deltas_json=json.dumps({}),
            regression_detected=False,
            promotion_decision="evaluation_only",
        ))
        db.commit()
    finally:
        db.close()
    r_unm = p2_client.post(
        "/api/learning/policies/promote",
        json={"candidate_policy_version": "pol-p2-unmeas", "reason": "Should fail"},
    )
    assert r_unm.status_code == 422


def test_p2_05_audit_log_filters_meta_and_feedback_history(p2_client: TestClient) -> None:
    meta = p2_client.get("/api/audit-logs/meta?case_id=P2-A")
    assert meta.status_code == 200
    mbody = meta.json()
    assert mbody["total"] >= 5
    assert "ASSISTANT_QUERY" in mbody["actions"]
    assert "REPORT_GENERATED" in mbody["actions"] or "JSON_REPORT_GENERATED" in mbody["actions"]

    filtered = p2_client.get("/api/audit-logs?case_id=P2-A&action=ASSISTANT_QUERY&actor=Lead")
    assert filtered.status_code == 200
    rows = filtered.json()
    assert len(rows) >= 2
    assert all(r["action"] == "ASSISTANT_QUERY" and r["case_id"] == "P2-A" for r in rows)

    # Pagination offset works cleanly
    page2 = p2_client.get("/api/audit-logs?case_id=P2-A&limit=1&offset=1").json()
    assert len(page2) == 1
    assert page2[0]["log_id"] != p2_client.get("/api/audit-logs?case_id=P2-A&limit=1&offset=0").json()[0]["log_id"]

    # Date window filter
    future = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
    empty_future = p2_client.get("/api/audit-logs", params={"since": future})
    assert empty_future.status_code == 200
    assert empty_future.json() == []

    # Invalid ISO timestamp rejected cleanly (422)
    bad_since = p2_client.get("/api/audit-logs?since=not-a-date")
    assert bad_since.status_code == 422

    # Feedback history endpoint works for incorporated feedback
    fbs = p2_client.get("/api/learning/feedback?case_id=P2-A&status=incorporated").json()
    assert len(fbs) >= 1
    hist = p2_client.get(f"/api/learning/feedback/{fbs[0]['feedback_id']}/history").json()
    assert [h["to_status"] for h in hist][-1] == "incorporated"
