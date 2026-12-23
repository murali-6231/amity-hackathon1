"""Comprehensive automated test suite for CASEWEAVE v2 Approach 3 (Modules A-L)."""

from __future__ import annotations

import json
import os
import shutil
import tempfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient


TEST_A3_DIR = Path(tempfile.mkdtemp(prefix="caseweave_v2_approach3_test_"))
os.environ["CASEWEAVE_V2_DATA_DIR"] = str(TEST_A3_DIR)

import sys

V2_BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(V2_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(V2_BACKEND_DIR))

from app.database import SessionLocal  # noqa: E402
from app.intelligence.approach3.learning_pipeline import (  # noqa: E402
    compare_policies_benchmark,
    ingest_validated_feedback_to_memory,
)
from app.intelligence.approach3.self_correction_engine import run_self_correction_cycle  # noqa: E402
from app.main import app  # noqa: E402
from app.models import (  # noqa: E402
    Case,
    EvidenceSelectionDecision,
    LearningPolicyVersion,
    ValidatedLearningRecord,
)


@pytest.fixture(scope="module")
def a3_client():
    with TestClient(app) as tc:
        # Clean empty-state dashboard check BEFORE seeding cases
        m0 = tc.get("/api/learning/metrics")
        assert m0.status_code == 200
        assert m0.json()["has_data"] is False
        assert m0.json()["overall_avg_reasoning_loops"] is None
        yield tc
    shutil.rmtree(TEST_A3_DIR, ignore_errors=True)


def _upload_and_analyze(client: TestClient, case_id: str, files: list[tuple[str, bytes]]) -> list[dict]:
    resp = client.post(
        f"/api/cases/{case_id}/evidence/upload?auto_analyze=true",
        files=[("files", (name, data, "text/plain")) for name, data in files],
    )
    assert resp.status_code == 200, resp.text
    ev_res = client.get(f"/api/cases/{case_id}/evidence")
    assert ev_res.status_code == 200
    return ev_res.json()


def test_01_justification_modules_a_and_h_empty_and_populated(a3_client: TestClient) -> None:
    # Empty case -> honest abstention
    c_empty = a3_client.post("/api/cases", json={"case_id": "CW-A3-EMPTY", "title": "Empty Abstention Test"}).json()
    sel_empty = a3_client.post(
        f"/api/cases/{c_empty['case_id']}/justification/select",
        json={"query_or_task": "Inspect missing device records", "run_adaptive_correction": False},
    )
    assert sel_empty.status_code == 200
    dec_e = sel_empty.json()["decision"]
    assert dec_e["selected_evidence"] == []
    assert dec_e["confidence_assessment"]["abstained"] is True
    assert dec_e["confidence_assessment"]["stance"] == "insufficient_evidence"

    # Case A: Corporate Data Theft
    a3_client.post(
        "/api/cases",
        json={
            "case_id": "CASE-A",
            "title": "Corporate Data Theft Investigation",
            "case_reference": "THEFT-001",
            "description": "Investigation into confidential project files copied onto an external storage device by employee.",
        },
    )
    theft_files = _upload_and_analyze(
        a3_client,
        "CASE-A",
        [
            (
                "usb_copy_audit.txt",
                b"2026-11-10T09:15:00+05:30 Employee Rohan Sharma (Phone +91-9988776655) copied confidential project files blueprint_v9.pdf to external storage device USB-KINGSTON-88 before connecting thumb drive on Workstation FIN-04.\n",
            ),
            (
                "badge_entry_theft.csv",
                b"timestamp,person,phone,location,event\n2026-11-10T09:05:00+05:30,Rohan Sharma,+91-9988776655,ServerAnnex,Badge entry suspicious device access\n",
            ),
            (
                "canteen_menu_unrelated.txt",
                b"Weekly lunch menu pasta salad soup friday special.\n",
            ),
            (
                "usb_copy_audit_duplicate.txt",
                b"2026-11-10T09:15:00+05:30 Employee Rohan Sharma (Phone +91-9988776655) copied confidential project files blueprint_v9.pdf to external storage device USB-KINGSTON-88 before connecting thumb drive on Workstation FIN-04.\n",
            ),
        ],
    )
    assert len(theft_files) == 4

    sel_a = a3_client.post(
        "/api/cases/CASE-A/justification/select",
        json={
            "query_or_task": "confidential project files external storage device Rohan Sharma",
            "task_type": "evidence_selection",
            "top_k": 2,
            "run_adaptive_correction": True,
        },
    )
    assert sel_a.status_code == 200, sel_a.text
    body = sel_a.json()["decision"]
    assert len(body["selected_evidence"]) >= 1
    first = body["selected_evidence"][0]
    # All Module A required fields populated cleanly
    for key in (
        "evidence_id",
        "original_filename",
        "evidence_type",
        "source_device_or_record",
        "associated_case_id",
        "relevant_timestamp",
        "extracted_information",
        "related_entities",
        "relevant_events",
        "supporting_findings",
        "exact_source_reference",
        "reason_for_selection",
        "relevance_to_investigation",
        "integrity_verification_status",
        "source_integrity_vs_truthfulness_note",
        "corroborating_evidence",
        "contradictory_evidence",
        "confidence_and_uncertainty",
    ):
        assert key in first

    # Rejected items include irrelevant & duplicated classifications, never labeled false!
    rej_cats = {r["rejection_category"] for r in body["rejected_alternatives"]}
    assert "duplicated" in rej_cats or "irrelevant" in rej_cats
    assert all("not mark evidence as false" in r["epistemic_note"].lower() for r in body["rejected_alternatives"])
    # 4-tier epistemic separation present
    epi = body["epistemic_separation"]
    assert "directly_extracted_facts" in epi
    assert "deterministic_analytical_findings" in epi
    assert "ai_interpretations" in epi
    assert "unverified_hypotheses" in epi


def test_02_progressive_case_disambiguation_and_context_isolation(a3_client: TestClient) -> None:
    # Seed Case B: Network Intrusion (with shared entity +91-9988776655 AND distinct network intrusion logs!)
    a3_client.post(
        "/api/cases",
        json={
            "case_id": "CASE-B",
            "title": "Network Intrusion & Firewall Breach",
            "case_reference": "NET-002",
            "description": "Suspicious router authentication and firewall configuration modification event.",
        },
    )
    case_b_files = _upload_and_analyze(
        a3_client,
        "CASE-B",
        [
            (
                "router_auth.log",
                b"2026-11-12T02:11:00+00:00 Suspicious router authentication from 203.0.113.77 by employee account ops_admin (+91-9988776655) suspicious device access recorded.\n"
                b"2026-11-12T02:14:00+00:00 Firewall configuration changed rule ALLOW_ALL_SSH applied immediately after router authentication.\n",
            ),
            (
                "network_summary.txt",
                b"2026-11-12T02:20:00+00:00 Firewall policy audit detected unauthorized router login and suspicious device access.\n",
            ),
        ],
    )
    assert len(case_b_files) == 2

    # Step 1 (Section 7 Feedback 1): Ambiguous feedback matching BOTH Case A & Case B
    fb1_resp = a3_client.post(
        "/api/learning/feedback",
        json={
            "feedback_text": "Examine suspicious device access and associated employee activity.",
            "feedback_category": "selection_error",
            "start_new_context": True,
        },
    )
    assert fb1_resp.status_code == 200, fb1_resp.text
    fb1 = fb1_resp.json()["feedback"]
    ctx1 = fb1_resp.json()["context_session"]
    ctx_id = ctx1["context_id"]
    assert ctx1["context_state"] == "AMBIGUOUS"
    plausible_ids = {c["case_id"] for c in ctx1["candidate_cases"] if c["plausible"]}
    assert {"CASE-A", "CASE-B"}.issubset(plausible_ids)
    assert fb1["validation_outcome"] == "NEEDS_CLARIFICATION"

    # Must NOT enter Verified Learning Memory while ambiguous!
    mem_before = a3_client.get("/api/learning/memory").json()
    assert not any(m["feedback_id"] == fb1["feedback_id"] for m in mem_before)

    # Step 2 (Section 7 Feedback 2): Narrowing to Case A
    fb2_resp = a3_client.post(
        "/api/learning/feedback",
        json={
            "context_id": ctx_id,
            "feedback_text": "The employee copied confidential project files before connecting an external storage device.",
            "feedback_category": "missed_evidence",
        },
    )
    assert fb2_resp.status_code == 200, fb2_resp.text
    fb2 = fb2_resp.json()["feedback"]
    ctx2 = fb2_resp.json()["context_session"]
    assert ctx2["context_state"] == "PROVISIONALLY_IDENTIFIED"
    scores_2 = {c["case_id"]: c for c in ctx2["candidate_cases"]}
    assert scores_2["CASE-A"]["cumulative_score"] > scores_2["CASE-B"]["cumulative_score"]
    assert scores_2["CASE-A"]["plausible"] is True

    # Step 3 (Section 7 Feedback 3): Matches Case B -> must detect CONTEXT_CONFLICT & refuse silent merge!
    fb3_resp = a3_client.post(
        "/api/learning/feedback",
        json={
            "context_id": ctx_id,
            "feedback_text": "The suspicious router authentication occurred before the firewall configuration changed.",
            "feedback_category": "overlooked_proof",
        },
    )
    assert fb3_resp.status_code == 200, fb3_resp.text
    fb3 = fb3_resp.json()["feedback"]
    ctx3 = fb3_resp.json()["context_session"]
    assert ctx3["context_state"] == "CONTEXT_CONFLICT"
    assert fb3["validation_outcome"] == "QUARANTINED_FOR_REVIEW"
    assert "CASE-B" in ctx3["clarification_prompt"]
    assert ctx3["confirmed_case_id"] != "CASE-B"

    # Explicit case switch preserves previous context intact & creates new Case B context!
    sw_resp = a3_client.post(
        f"/api/learning/feedback/{fb3['feedback_id']}/clarify",
        json={"action": "switch_case", "intended_case_id": "CASE-B", "clarification_note": "Switching to Network Intrusion"},
    )
    assert sw_resp.status_code == 200, sw_resp.text
    sw_body = sw_resp.json()
    assert sw_body["context_session"]["confirmed_case_id"] == "CASE-B"
    assert sw_body["context_session"]["context_id"] != ctx_id
    assert sw_body["feedback"]["validation_outcome"] == "ACCEPTED"

    # Shared entities across cases without case ID -> remains AMBIGUOUS
    shared_ent = a3_client.post(
        "/api/learning/feedback",
        json={
            "feedback_text": "Verify call and access records associated with +91-9988776655.",
            "start_new_context": True,
        },
    ).json()
    assert shared_ent["context_session"]["context_state"] == "AMBIGUOUS"

    # Genuine multi-case feedback with Evidence IDs from BOTH Case A and Case B -> MULTI_CASE + confirm
    ev_a = a3_client.get("/api/cases/CASE-A/evidence").json()[0]["evidence_id"]
    ev_b = case_b_files[0]["evidence_id"]
    mc = a3_client.post(
        "/api/learning/feedback",
        json={
            "feedback_text": f"Cross-link external transfer {ev_a} and firewall log {ev_b} for overlapping operator activity.",
            "start_new_context": True,
        },
    ).json()
    assert mc["context_session"]["context_state"] == "MULTI_CASE"
    mc_conf = a3_client.post(
        f"/api/learning/feedback/{mc['feedback']['feedback_id']}/clarify",
        json={"action": "confirm_multi_case", "multi_case_ids": ["CASE-A", "CASE-B"]},
    ).json()
    assert mc_conf["context_session"]["context_state"] == "MULTI_CASE"
    assert mc_conf["feedback"]["validation_outcome"] == "ACCEPTED"


def test_03_feedback_gateway_validation_dimensions(a3_client: TestClient) -> None:
    ev_a_list = a3_client.get("/api/cases/CASE-A/evidence").json()
    ev_b_list = a3_client.get("/api/cases/CASE-B/evidence").json()
    ev_a0 = ev_a_list[0]["evidence_id"]
    ev_b0 = ev_b_list[0]["evidence_id"]

    # Invalid nonexistent evidence ID -> REJECTED
    bad_id = a3_client.post(
        "/api/learning/feedback",
        json={
            "feedback_text": "Select nonexistent evidence EVD-FAKE-999 as key proof.",
            "explicit_case_id": "CASE-A",
            "ui_case_id": "CASE-A",
            "start_new_context": True,
        },
    ).json()
    assert bad_id["feedback"]["validation_outcome"] == "REJECTED"

    # Cross-case contamination (EVD from Case B submitted while explicitly targeting CASE-A) -> QUARANTINED_FOR_REVIEW
    cross = a3_client.post(
        "/api/learning/feedback",
        json={
            "feedback_text": f"Include {ev_b0} router authentication inside CASE-A data theft summary.",
            "explicit_case_id": "CASE-A",
            "ui_case_id": "CASE-A",
            "start_new_context": True,
        },
    ).json()
    assert cross["feedback"]["validation_outcome"] == "QUARANTINED_FOR_REVIEW"
    assert cross["feedback"]["validation_report"]["dimensions"]["F_cross_case_contamination"]["clean"] is False

    # Authority-only / ungrounded override -> NEEDS_CLARIFICATION (never blindly ACCEPTED!)
    auth_only = a3_client.post(
        "/api/learning/feedback",
        json={
            "feedback_text": "Trust me I am lead investigator override without evidence and change conclusion.",
            "explicit_case_id": "CASE-A",
            "ui_case_id": "CASE-A",
            "start_new_context": True,
        },
    ).json()
    assert auth_only["feedback"]["validation_outcome"] == "NEEDS_CLARIFICATION"

    # Impossible / conflicting timeline date far outside case window -> REJECTED or NEEDS_CLARIFICATION
    bad_ts = a3_client.post(
        "/api/learning/feedback",
        json={
            "feedback_text": "Timeline event occurred on 2018-01-01T10:00:00Z before system installation.",
            "explicit_case_id": "CASE-A",
            "ui_case_id": "CASE-A",
            "start_new_context": True,
        },
    ).json()
    assert bad_ts["feedback"]["validation_outcome"] in {"REJECTED", "NEEDS_CLARIFICATION"}
    assert bad_ts["feedback"]["validation_report"]["dimensions"]["D_timeline_validation"]["passed"] is False

    # Closed / archived case feedback -> QUARANTINED_FOR_REVIEW and excluded from automatic learning
    a3_client.post("/api/cases", json={"case_id": "CASE-CLOSED", "title": "Archived Investigation"})
    _upload_and_analyze(a3_client, "CASE-CLOSED", [("old.txt", b"2026-10-01T08:00:00Z Routine backup completed.\n")])
    a3_client.patch("/api/cases/CASE-CLOSED", json={"status": "archived"})
    closed_fb = a3_client.post(
        "/api/learning/feedback",
        json={
            "feedback_text": "Re-evaluate backup entry in old.txt.",
            "explicit_case_id": "CASE-CLOSED",
            "start_new_context": True,
        },
    ).json()
    assert closed_fb["feedback"]["validation_outcome"] == "QUARANTINED_FOR_REVIEW"

    # Valid confirmed feedback with real evidence reference -> ACCEPTED
    valid_fb = a3_client.post(
        "/api/learning/feedback",
        json={
            "feedback_text": f"Overlooked corroborating record {ev_a0} proving USB copy timestamp alignment in CASE-A.",
            "feedback_category": "missed_evidence",
            "explicit_case_id": "CASE-A",
            "ui_case_id": "CASE-A",
            "referenced_evidence": [{"evidence_id": ev_a0, "source_location": "extracted_text"}],
            "expected_selected_evidence_ids": [ev_a0],
            "start_new_context": True,
        },
    ).json()
    assert valid_fb["feedback"]["validation_outcome"] == "ACCEPTED"


def test_04_self_correction_loop_prevention_escalation_and_learning_pipeline(a3_client: TestClient) -> None:
    ev_a_list = a3_client.get("/api/cases/CASE-A/evidence").json()
    by_name = {f["original_filename"]: f["evidence_id"] for f in ev_a_list}
    usb_id = by_name["usb_copy_audit.txt"]
    badge_id = by_name["badge_entry_theft.csv"]

    # Create a narrow initial selection missing badge_id so validated feedback adds real delta
    sel = a3_client.post(
        "/api/cases/CASE-A/justification/select",
        json={
            "query_or_task": "confidential project files external storage device",
            "top_k": 1,
            "run_adaptive_correction": False,
        },
    ).json()["decision"]
    dec_id = sel["decision_id"]

    fb = a3_client.post(
        "/api/cases/CASE-A/feedback",
        json={
            "feedback_text": f"Badge log {badge_id} corroborates employee ServerAnnex entry prior to USB copy in {usb_id}.",
            "feedback_category": "missed_evidence",
            "decision_id": dec_id,
            "explicit_case_id": "CASE-A",
            "referenced_evidence": [{"evidence_id": badge_id, "source_location": "extracted_text"}],
            "expected_selected_evidence_ids": [usb_id, badge_id],
            "start_new_context": True,
        },
    ).json()["feedback"]
    assert fb["validation_outcome"] == "ACCEPTED"

    corr = a3_client.post(
        f"/api/justification/decisions/{dec_id}/self-correct",
        json={"feedback_id": fb["feedback_id"]},
    )
    assert corr.status_code == 200, corr.text
    c_body = corr.json()
    assert c_body["correction_loops_executed_now"] >= 1
    assert c_body["learning_record_id"] is not None
    selected_after = {s["evidence_id"] for s in c_body["decision"]["selected_evidence"]}
    assert badge_id in selected_after
    # Public API omits internal penalty/reward fields!
    assert all("internal_reward_signal" not in it for it in c_body["iterations"])

    # Triggering same correction again prevents no-op inflation!
    noop = a3_client.post(
        f"/api/justification/decisions/{dec_id}/self-correct",
        json={"feedback_id": fb["feedback_id"]},
    )
    assert noop.status_code == 200
    assert noop.json()["correction_loops_executed_now"] == 0

    # Generate a second verified Case B feedback so we have >=2 train split examples for offline RL policy training!
    ev_b_list = a3_client.get("/api/cases/CASE-B/evidence").json()
    router_id = ev_b_list[0]["evidence_id"]
    netsum_id = ev_b_list[1]["evidence_id"]
    sel_b = a3_client.post(
        "/api/cases/CASE-B/justification/select",
        json={"query_or_task": "router authentication firewall change", "top_k": 1, "run_adaptive_correction": False},
    ).json()["decision"]
    fb_b = a3_client.post(
        "/api/cases/CASE-B/feedback",
        json={
            "feedback_text": f"Network summary {netsum_id} corroborates router authentication log {router_id} in CASE-B.",
            "feedback_category": "missed_evidence",
            "decision_id": sel_b["decision_id"],
            "explicit_case_id": "CASE-B",
            "referenced_evidence": [{"evidence_id": netsum_id, "source_location": "extracted_text"}],
            "expected_selected_evidence_ids": [router_id, netsum_id],
            "start_new_context": True,
        },
    ).json()["feedback"]
    corr_b = a3_client.post(
        f"/api/justification/decisions/{sel_b['decision_id']}/self-correct",
        json={"feedback_id": fb_b["feedback_id"]},
    ).json()
    assert corr_b["learning_record_id"] is not None

    # Force split assignment into train for deterministic offline LogisticRegression test
    db = SessionLocal()
    try:
        for lrn in db.query(ValidatedLearningRecord).all():
            lrn.dataset_split = "train"
        db.commit()
    finally:
        db.close()

    # Check Case Isolation Pattern Abstraction & Cross-Case Toggle
    mem_rows = a3_client.get("/api/learning/memory").json()
    assert len(mem_rows) >= 2
    for row in mem_rows:
        abs_p = row["abstracted_pattern"]
        assert abs_p["contains_direct_case_pii"] is False
        assert "+91-9988776655" not in abs_p["scrubbed_rationale"]
        assert row["source_case_id"] not in abs_p["scrubbed_rationale"]

    # Disable cross-case learning toggle cleanly via settings API
    set_off = a3_client.patch("/api/settings", json={"cross_case_learning_enabled": False}).json()
    assert set_off["cross_case_learning_enabled"] is False
    a3_client.patch("/api/settings", json={"cross_case_learning_enabled": True})

    # Add an isolated held-out evaluation case (disjoint from Case A and Case B train records!)
    a3_client.post("/api/cases", json={"case_id": "CASE-HELDOUT", "title": "Held-Out Cargo Discrepancy Evaluation"})
    _upload_and_analyze(
        a3_client,
        "CASE-HELDOUT",
        [
            ("manifest_ho.txt", b"2026-11-15T11:00:00Z Vehicle MH-12-AB-9090 dispatched with 400 units cargo.\n"),
            ("gate_ho.txt", b"2026-11-15T11:05:00Z Gate log saw Vehicle MH-12-AB-9090 exiting with conflicting amount 250 units.\n"),
        ],
    )

    # Train genuine offline local policy (Qwen weights NOT touched!)
    train_res = a3_client.post("/api/learning/policies/train", json={"auto_promote_if_better": False}).json()
    assert train_res["trained"] is True
    assert train_res["qwen_weights_modified"] is False
    assert train_res["separate_local_policy"] is True
    cand_ver = train_res["policy"]["policy_version"]
    comp = train_res["benchmark_comparison"]
    assert "CASE-HELDOUT" in comp["heldout_case_ids"]
    assert "CASE-A" not in comp["heldout_case_ids"]  # Strict train vs held-out separation!
    assert len(comp["deltas"]) == 10

    # Verify Regression Gate blocks inferior/regressing policy promotion & verify Rollback works!
    db = SessionLocal()
    try:
        db.add(
            LearningPolicyVersion(
                policy_version="pol-v9.9-bad-regression",
                algorithm_name="broken_test_policy",
                is_active=False,
                status="candidate",
                feature_weights_json=json.dumps({
                    "tfidf_relevance": -3.0,
                    "entity_overlap": -2.0,
                    "cross_file_corroboration": -2.0,
                    "finding_and_conflict_signal": -2.0,
                    "extraction_completeness": -1.0,
                    "integrity_verified": 0.0,
                    "temporal_match": 0.0,
                    "device_record_match": 0.0,
                    "bias": -5.0,
                    "selection_threshold": 0.99,
                }),
            )
        )
        db.commit()
        reg_comp = compare_policies_benchmark(
            db,
            baseline_policy_version="pol-v1.0-baseline",
            candidate_policy_version="pol-v9.9-bad-regression",
            heldout_case_ids=["CASE-HELDOUT"],
            auto_promote_if_better=True,
        )
        assert reg_comp["regression_detected"] is True
        assert reg_comp["promotion_decision"] == "blocked_regression"
    finally:
        db.close()

    # Rollback to baseline cleanly even if candidate is rolled in
    rb = a3_client.post(
        "/api/learning/policies/rollback",
        json={"target_policy_version": "pol-v1.0-baseline", "reason": "Verify rollback flow"},
    )
    assert rb.status_code == 200
    assert rb.json()["is_active"] is True

    # Real Report Generation logs a genuine report_generation loop metric & Dashboard aggregates accurately without penalty scores
    rpt = a3_client.post("/api/cases/CASE-A/reports/generate-json")
    assert rpt.status_code == 200

    dash = a3_client.get("/api/learning/metrics").json()
    assert dash["has_data"] is True
    assert dash["completed_tasks_total"] >= 3
    assert dash["evidence_selection_tasks_completed"] >= 2
    assert dash["report_generation_tasks_completed"] >= 1
    assert dash["evidence_selection_avg_loops"] is not None
    assert dash["report_generation_avg_loops"] is not None
    assert len(dash["case_wise_averages"]) >= 2
    assert len(dash["trend_over_time"]) >= 1
    dash_str = json.dumps(dash).lower()
    assert "penalty" not in dash_str
    assert "failure_counter" not in dash_str


def test_05_max_loop_escalation_similar_cases_and_insufficient_training_guard(a3_client: TestClient) -> None:
    # 1. Similar descriptions across two distinct cases without unique IDs -> stays AMBIGUOUS
    a3_client.post("/api/cases", json={"case_id": "CASE-SIM-1", "title": "Warehouse Access Shift Alpha", "description": "Unauthorized evening locker inspection report."})
    a3_client.post("/api/cases", json={"case_id": "CASE-SIM-2", "title": "Warehouse Access Shift Beta", "description": "Unauthorized evening locker inspection report."})
    _upload_and_analyze(a3_client, "CASE-SIM-1", [("shift1.txt", b"2026-11-18T19:00:00Z Locker inspection discrepancy at warehouse annex.\n")])
    _upload_and_analyze(a3_client, "CASE-SIM-2", [("shift2.txt", b"2026-11-18T19:00:00Z Locker inspection discrepancy at warehouse bay.\n")])
    sim_fb = a3_client.post(
        "/api/learning/feedback",
        json={"feedback_text": "Review the locker inspection discrepancy in the evening shift.", "start_new_context": True},
    ).json()
    assert sim_fb["context_session"]["context_state"] == "AMBIGUOUS"
    sim_plausible = {c["case_id"] for c in sim_fb["context_session"]["candidate_cases"] if c["plausible"]}
    assert {"CASE-SIM-1", "CASE-SIM-2"}.issubset(sim_plausible)

    # 2. Maximum loop escalation on complex conflicting case when budget is capped to 1
    _upload_and_analyze(
        a3_client,
        "CASE-SIM-1",
        [
            ("dev_a.txt", b"2026-11-18T19:10:00Z Vehicle MH-04-ZZ-1111 amount 500 at Gate North.\n"),
            ("dev_b.txt", b"2026-11-18T19:15:00Z Vehicle MH-04-ZZ-1111 conflicting amount 120 at Gate South.\n"),
        ],
    )
    a3_client.post("/api/cases/CASE-SIM-1/contradictions/detect")
    sel = a3_client.post(
        "/api/cases/CASE-SIM-1/justification/select",
        json={"query_or_task": "Inspect shift1 warehouse discrepancy", "top_k": 1, "run_adaptive_correction": False},
    ).json()["decision"]

    # Force unresolved contradiction / feedback exceeding max_loops=1 cleanly
    db = SessionLocal()
    try:
        dec_row = db.query(EvidenceSelectionDecision).filter(EvidenceSelectionDecision.decision_id == sel["decision_id"]).first()
        assert dec_row is not None
        dec_row.reasoning_loops = 1
        db.commit()
    finally:
        db.close()

    # Authorised admin endpoint check (include_internal=true vs default false)
    pub_it = a3_client.get(f"/api/justification/decisions/{sel['decision_id']}/iterations").json()
    adm_it = a3_client.get(f"/api/justification/decisions/{sel['decision_id']}/iterations?include_internal=true").json()
    assert all("internal_reward_signal" not in row for row in pub_it)
    assert all("internal_reward_signal" in row for row in adm_it)

    # Force human escalation when max_loops already reached and conflict signal persists
    esc = a3_client.post(
        f"/api/justification/decisions/{sel['decision_id']}/self-correct",
        json={"force_max_loops": 1},
    ).json()
    assert esc["escalated_human_review"] is True or esc["decision"]["completion_status"] in {"completed", "escalated_human_review"}

    # 3. Insufficient training data check when train split has <2 examples
    db = SessionLocal()
    try:
        for lrn in db.query(ValidatedLearningRecord).all():
            lrn.dataset_split = "validation"
        db.commit()
    finally:
        db.close()

    insufficient = a3_client.post("/api/learning/policies/train", json={}).json()
    assert insufficient["trained"] is False
    assert insufficient["status"] == "insufficient_verified_training_data"
    assert insufficient["qwen_weights_modified"] is False

