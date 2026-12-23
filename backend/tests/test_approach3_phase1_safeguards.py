"""Phase 1 safeguard & bug-fix verification tests for CASEWEAVE v2 Approach 3."""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient


TEST_P1_DIR = Path(tempfile.mkdtemp(prefix="caseweave_v2_p1_safeguards_"))
os.environ["CASEWEAVE_V2_DATA_DIR"] = str(TEST_P1_DIR)
os.environ["CASEWEAVE_V2_DB_PATH"] = str(TEST_P1_DIR / "p1_safeguards.db")

V2_BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(V2_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(V2_BACKEND_DIR))

from app.ai.providers import AIProviderHealth, AIProviderResult  # noqa: E402
from app.config import RuntimeSettings  # noqa: E402
from app.core.vault import compute_sha256_file  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.intelligence.approach3.common import PAIRWISE_SCORER_ALGORITHM_ID, PAIRWISE_SCORER_ALGORITHM_LABEL  # noqa: E402
from app.intelligence.approach3.justification_engine import evaluate_and_justify_selection  # noqa: E402
from app.intelligence.approach3.learning_pipeline import (  # noqa: E402
    _abstract_learning_pattern,
    _assign_dataset_split,
    check_split_leakage,
    compare_policies_benchmark,
)
from app.main import app  # noqa: E402
from app.models import (  # noqa: E402
    AuditLog,
    Entity,
    EvidenceFile,
    EvidenceSelectionDecision,
    FeedbackContextSession,
    InvestigatorFeedbackEntry,
    LearningPolicyVersion,
    ValidatedLearningRecord,
)


@pytest.fixture(scope="module")
def p1_client():
    with TestClient(app) as tc:
        yield tc
    shutil.rmtree(TEST_P1_DIR, ignore_errors=True)


def _upload(client: TestClient, case_id: str, files: list[tuple[str, bytes]]) -> list[dict]:
    resp = client.post(
        f"/api/cases/{case_id}/evidence/upload?auto_analyze=true",
        files=[("files", (name, data, "text/plain")) for name, data in files],
    )
    assert resp.status_code == 200, resp.text
    ev_res = client.get(f"/api/cases/{case_id}/evidence")
    assert ev_res.status_code == 200
    return ev_res.json()


def test_p1_01_confirm_multi_case_enforces_gateway_and_case_separation(p1_client: TestClient) -> None:
    p1_client.post("/api/cases", json={"case_id": "P1-A", "title": "Alpha Storage Case"})
    p1_client.post("/api/cases", json={"case_id": "P1-B", "title": "Beta Network Case"})
    p1_client.post("/api/cases", json={"case_id": "P1-C", "title": "Gamma Foreign Case"})

    ev_a = _upload(p1_client, "P1-A", [("alpha_usb.txt", b"2026-11-10T10:00:00Z Employee copied confidential archive to USB drive.\n")])[0]
    ev_b = _upload(p1_client, "P1-B", [("beta_fw.log", b"2026-11-10T10:15:00Z Firewall rule ALLOW_TEMP added on router gateway.\n")])[0]
    ev_c = _upload(p1_client, "P1-C", [("gamma_secret.txt", b"2026-11-10T10:30:00Z Separate payroll adjustment entry in Gamma.\n")])[0]

    # 1. Invalid nonexistent evidence ID must NOT be accepted on confirm_multi_case!
    bad_mc = p1_client.post(
        "/api/learning/feedback",
        json={
            "feedback_text": f"Cross-link {ev_a['evidence_id']} and {ev_b['evidence_id']} with fabricated EVD-FAKE-777.",
            "start_new_context": True,
        },
    ).json()
    bad_conf = p1_client.post(
        f"/api/learning/feedback/{bad_mc['feedback']['feedback_id']}/clarify",
        json={"action": "confirm_multi_case", "multi_case_ids": ["P1-A", "P1-B"]},
    ).json()
    assert bad_conf["feedback"]["validation_outcome"] != "ACCEPTED"
    assert "EVD-FAKE-777" in bad_conf["feedback"]["validation_report"]["dimensions"]["B_evidence_references"]["invalid_or_missing_ids"]

    # 2. Foreign unselected case P1-C evidence must be QUARANTINED_FOR_REVIEW
    cross_mc = p1_client.post(
        "/api/learning/feedback",
        json={
            "feedback_text": f"Cross-link {ev_a['evidence_id']}, {ev_b['evidence_id']}, and unselected {ev_c['evidence_id']}.",
            "start_new_context": True,
        },
    ).json()
    cross_conf = p1_client.post(
        f"/api/learning/feedback/{cross_mc['feedback']['feedback_id']}/clarify",
        json={"action": "confirm_multi_case", "multi_case_ids": ["P1-A", "P1-B"]},
    ).json()
    assert cross_conf["feedback"]["validation_outcome"] == "QUARANTINED_FOR_REVIEW"
    f_dim = cross_conf["feedback"]["validation_report"]["dimensions"]["F_cross_case_contamination"]
    assert f_dim["clean"] is False
    assert f_dim["passed"] is False

    # 3. Authority-only multi-case claim must NOT be accepted
    auth_mc = p1_client.post(
        "/api/learning/feedback",
        json={
            "feedback_text": f"Trust me override without evidence across {ev_a['evidence_id']} and {ev_b['evidence_id']}.",
            "start_new_context": True,
        },
    ).json()
    auth_conf = p1_client.post(
        f"/api/learning/feedback/{auth_mc['feedback']['feedback_id']}/clarify",
        json={"action": "confirm_multi_case", "multi_case_ids": ["P1-A", "P1-B"]},
    ).json()
    assert auth_conf["feedback"]["validation_outcome"] == "NEEDS_CLARIFICATION"

    # 4. Clean valid multi-case passes and keeps associated_case_id=None (no silent collapse to P1-A)
    ok_mc = p1_client.post(
        "/api/learning/feedback",
        json={
            "feedback_text": f"Compare USB archive event {ev_a['evidence_id']} and firewall change {ev_b['evidence_id']}.",
            "start_new_context": True,
        },
    ).json()
    ok_conf = p1_client.post(
        f"/api/learning/feedback/{ok_mc['feedback']['feedback_id']}/clarify",
        json={"action": "confirm_multi_case", "multi_case_ids": ["P1-A", "P1-B"]},
    ).json()
    assert ok_conf["feedback"]["validation_outcome"] == "ACCEPTED"
    assert ok_conf["feedback"]["multi_case_ids"] == ["P1-A", "P1-B"]
    assert ok_conf["feedback"]["associated_case_id"] is None


def test_p1_02_timeline_drift_warning_and_hard_flag(p1_client: TestClient) -> None:
    ev_a = p1_client.get("/api/cases/P1-A/evidence").json()[0]["evidence_id"]

    # +72h outside window (>48h soft, <30d hard) -> soft warning, STILL ACCEPTED
    drift = p1_client.post(
        "/api/learning/feedback",
        json={
            "feedback_text": f"Check clock offset in {ev_a} near 2026-11-13T10:00:00Z.",
            "explicit_case_id": "P1-A",
            "referenced_evidence": [{"evidence_id": ev_a, "source_location": "extracted_text"}],
            "start_new_context": True,
        },
    ).json()["feedback"]
    assert drift["validation_outcome"] == "ACCEPTED"
    d_drift = drift["validation_report"]["dimensions"]["D_timeline_validation"]
    assert d_drift["passed"] is True
    assert d_drift["timezone_drift_warning"] is True
    assert len(d_drift["drift_warnings"]) >= 1

    # +45 days outside window -> hard flag requiring investigator review (NOT auto-rejected!)
    hard = p1_client.post(
        "/api/learning/feedback",
        json={
            "feedback_text": f"Check event in {ev_a} supposedly on 2026-12-28T10:00:00Z.",
            "explicit_case_id": "P1-A",
            "referenced_evidence": [{"evidence_id": ev_a, "source_location": "extracted_text"}],
            "start_new_context": True,
        },
    ).json()["feedback"]
    assert hard["validation_outcome"] == "NEEDS_CLARIFICATION"
    d_hard = hard["validation_report"]["dimensions"]["D_timeline_validation"]
    assert d_hard["passed"] is False
    assert len(d_hard["issues"]) == 1


def test_p1_03_override_requires_justification_and_history_is_immutable(p1_client: TestClient) -> None:
    ev_b = p1_client.get("/api/cases/P1-B/evidence").json()[0]["evidence_id"]
    bad_fb = p1_client.post(
        "/api/learning/feedback",
        json={
            "feedback_text": f"Wrong case ref {ev_b} submitted against P1-A.",
            "explicit_case_id": "P1-A",
            "start_new_context": True,
        },
    ).json()["feedback"]
    assert bad_fb["validation_outcome"] == "QUARANTINED_FOR_REVIEW"

    # Override without justification -> blocked (422)
    r_block = p1_client.post(
        f"/api/learning/feedback/{bad_fb['feedback_id']}/review",
        json={"decision": "accept", "associated_case_id": "P1-A", "override_reason": "short"},
    )
    assert r_block.status_code == 422

    # Override with explicit written justification -> succeeds and records audit + reason
    reason = "Authorised senior review confirmed temporary cross-reference comparison only."
    r_ok = p1_client.post(
        f"/api/learning/feedback/{bad_fb['feedback_id']}/review",
        json={"decision": "accept", "associated_case_id": "P1-A", "override_reason": reason},
    )
    assert r_ok.status_code == 200
    assert r_ok.json()["feedback"]["validation_override_reason"] == reason
    assert r_ok.json()["feedback"]["validation_report"]["override_applied"] is True

    # Lifecycle history is append-only and chronological
    hist = p1_client.get(f"/api/learning/feedback/{bad_fb['feedback_id']}/history")
    assert hist.status_code == 200
    statuses = [h["to_status"] for h in hist.json()]
    assert statuses[0] == "submitted"
    assert statuses[1] == "under_validation"
    assert "quarantined_for_review" in statuses
    assert statuses[-1] == "accepted"

    db = SessionLocal()
    try:
        ov_audit = db.query(AuditLog).filter(AuditLog.action == "FEEDBACK_OVERRIDE_REVIEW").first()
        assert ov_audit is not None
    finally:
        db.close()


def test_p1_04_immutable_snapshots_and_8_stage_revisions(p1_client: TestClient) -> None:
    ev_a2 = _upload(
        p1_client,
        "P1-A",
        [("alpha_badge.csv", b"timestamp,event\n2026-11-10T09:50:00Z,Badge swipe ServerRoom by analyst.\n")],
    )
    by_name = {f["original_filename"]: f["evidence_id"] for f in ev_a2}
    usb_id = by_name["alpha_usb.txt"]
    badge_id = by_name["alpha_badge.csv"]

    # Record vault hash pre-operations
    db = SessionLocal()
    try:
        ef_usb = db.query(EvidenceFile).filter(EvidenceFile.evidence_id == usb_id).first()
        pre_hash = compute_sha256_file(Path(ef_usb.stored_vault_path))
    finally:
        db.close()

    sel = p1_client.post(
        "/api/cases/P1-A/justification/select",
        json={"query_or_task": "confidential archive USB drive", "top_k": 1, "run_adaptive_correction": False},
    ).json()["decision"]
    initial_sel_ids = list(sel["initial_snapshot"]["selected_evidence_ids"])
    assert len(initial_sel_ids) == 1

    fb = p1_client.post(
        "/api/cases/P1-A/feedback",
        json={
            "feedback_text": f"Badge swipe {badge_id} preceded USB copy {usb_id}.",
            "proposed_correction_text": f"Include both {usb_id} and {badge_id} in the evidence selection.",
            "feedback_category": "missed_evidence",
            "decision_id": sel["decision_id"],
            "explicit_case_id": "P1-A",
            "referenced_evidence": [{"evidence_id": badge_id, "source_location": "extracted_text"}],
            "expected_selected_evidence_ids": [usb_id, badge_id],
            "start_new_context": True,
        },
    ).json()["feedback"]
    assert fb["original_conclusion_snapshot"]["decision_id"] == sel["decision_id"]
    assert fb["proposed_correction_text"].startswith("Include both")

    corr = p1_client.post(
        f"/api/justification/decisions/{sel['decision_id']}/self-correct",
        json={"feedback_id": fb["feedback_id"]},
    ).json()
    dec_after = corr["decision"]
    assert dec_after["has_been_revised"] is True
    # Immutable initial snapshot MUST match pre-revision selection!
    assert dec_after["initial_snapshot"]["selected_evidence_ids"] == initial_sel_ids
    rev_iters = [it for it in corr["iterations"] if it["counts_as_correction_loop"]]
    assert len(rev_iters) >= 1
    assert rev_iters[0]["previous_conclusion"]["selected_evidence_ids"] == initial_sel_ids
    assert badge_id in rev_iters[0]["revised_conclusion"]["selected_evidence_ids"]
    assert rev_iters[0]["workflow_stage"] in {"revise", "independently_validate"}

    # Verify vault hash untouched after Approach 3 pipeline + report generation
    rpt = p1_client.post("/api/cases/P1-A/reports/generate-json")
    assert rpt.status_code == 200
    db = SessionLocal()
    try:
        ef_usb = db.query(EvidenceFile).filter(EvidenceFile.evidence_id == usb_id).first()
        post_hash = compute_sha256_file(Path(ef_usb.stored_vault_path))
        assert post_hash == pre_hash
    finally:
        db.close()


def test_p1_05_case_disjoint_splits_non_circular_benchmark_and_honest_labeling(p1_client: TestClient) -> None:
    # Deterministic case-level split regardless of feedback_id seed
    splits = {_assign_dataset_split("CASE-SAME-123", f"FDBK-{i}") for i in range(25)}
    assert len(splits) == 1

    # Detect leakage if DB ever contains same case in two splits & block training
    db = SessionLocal()
    try:
        db.add(ValidatedLearningRecord(
            learning_id="LRN-LEAK-1",
            source_case_id="CASE-LEAK-X",
            dataset_split="train",
            validation_result="verified",
        ))
        db.add(ValidatedLearningRecord(
            learning_id="LRN-LEAK-2",
            source_case_id="CASE-LEAK-X",
            dataset_split="held_out_test",
            validation_result="verified",
        ))
        db.commit()
        leak = check_split_leakage(db)
        assert leak["leakage_detected"] is True
        assert "CASE-LEAK-X" in leak["overlapping_cases"]
        # Cleanup synthetic leak rows
        db.query(ValidatedLearningRecord).filter(ValidatedLearningRecord.source_case_id == "CASE-LEAK-X").delete()
        db.commit()
    finally:
        db.close()

    # 1. Truly unlabeled held-out case (no anomalies, contradictions, or held-out feedback)
    #    must return insufficient_ground_truth (never self-score as 1.0!)
    p1_client.post("/api/cases", json={"case_id": "P1-UNLABELED", "title": "Unlabeled Plain Note Case"})
    ev_unl = _upload(p1_client, "P1-UNLABELED", [("plain_note.txt", b"Ordinary office inventory check without anomalies or conflicts.\n")])[0]
    from app.models import AnomalyFinding, ContradictionRecord

    db = SessionLocal()
    try:
        # Remove any auto-generated formatting/missing-ts anomaly so the case genuinely has zero labels
        db.query(AnomalyFinding).filter(AnomalyFinding.case_id == "P1-UNLABELED").delete()
        db.query(ContradictionRecord).filter(ContradictionRecord.case_id == "P1-UNLABELED").delete()
        db.add(LearningPolicyVersion(
            policy_version="pol-test-cand",
            algorithm_name=PAIRWISE_SCORER_ALGORITHM_ID,
            is_active=False,
            status="candidate",
            feature_weights_json=json.dumps({
                "tfidf_relevance": 2.2,
                "entity_overlap": 1.6,
                "cross_file_corroboration": 1.35,
                "finding_and_conflict_signal": 1.45,
                "extraction_completeness": 0.9,
                "integrity_verified": 0.45,
                "temporal_match": 0.75,
                "device_record_match": 0.55,
                "bias": -1.25,
                "selection_threshold": 0.42,
            }),
        ))
        db.commit()
        comp = compare_policies_benchmark(
            db,
            baseline_policy_version="pol-v1.0-baseline",
            candidate_policy_version="pol-test-cand",
            heldout_case_ids=["P1-UNLABELED"],
        )
        assert comp["promotion_decision"] == "insufficient_ground_truth"
        assert comp["candidate_metrics"]["ground_truth_status"] == "insufficient_ground_truth"
        assert comp["candidate_metrics"]["evidence_selection_accuracy"] is None
        assert comp["candidate_metrics"]["feedback_incorporation_accuracy"] is None
        assert "evidence_selection_accuracy" in comp["candidate_metrics"]["unmeasured_metrics"]

        # 2. Now attach independent held_out_test ground-truth feedback record and re-benchmark
        db.add(ValidatedLearningRecord(
            learning_id="LRN-HO-INDEP",
            source_case_id="P1-UNLABELED",
            dataset_split="held_out_test",
            validation_result="verified",
            corrected_selection_json=json.dumps([ev_unl["evidence_id"]]),
            feature_vector_json=json.dumps({"tfidf_relevance": 0.5, "entity_overlap": 0.1}),
        ))
        db.commit()
        comp_labeled = compare_policies_benchmark(
            db,
            baseline_policy_version="pol-v1.0-baseline",
            candidate_policy_version="pol-test-cand",
            heldout_case_ids=["P1-UNLABELED"],
        )
        assert comp_labeled["candidate_metrics"]["ground_truth_status"] == "independent_ground_truth_available"
        assert comp_labeled["candidate_metrics"]["ground_truth_sources"]["P1-UNLABELED"] == "heldout_feedback"
        assert comp_labeled["candidate_metrics"]["evidence_selection_accuracy"] is not None
        assert comp_labeled["candidate_metrics"]["feedback_incorporation_accuracy"] is not None
    finally:
        db.close()

    # Honest policy metadata & human-gated promote endpoint
    pols = p1_client.get("/api/learning/policies").json()["policies"]
    cand = next(p for p in pols if p["policy_version"] == "pol-test-cand")
    assert cand["algorithm_label"] == PAIRWISE_SCORER_ALGORITHM_LABEL
    assert cand["genuine_rl_implemented"] is False

    prom = p1_client.post(
        "/api/learning/policies/promote",
        json={"candidate_policy_version": "pol-test-cand", "reason": "Human approved test promotion"},
    )
    assert prom.status_code == 200
    assert prom.json()["is_active"] is True

    # Rollback to baseline cleanly
    p1_client.post("/api/learning/policies/rollback", json={"target_policy_version": "pol-v1.0-baseline", "reason": "Reset"})

    # Reject promoting an unbenchmarked or regression-rejected policy
    db = SessionLocal()
    try:
        db.add(LearningPolicyVersion(
            policy_version="pol-test-unbench",
            algorithm_name=PAIRWISE_SCORER_ALGORITHM_ID,
            is_active=False,
            status="candidate",
        ))
        db.commit()
    finally:
        db.close()
    assert p1_client.post(
        "/api/learning/policies/promote",
        json={"candidate_policy_version": "pol-test-unbench", "reason": "Should fail"},
    ).status_code == 422


def test_p1_06_citation_guard_long_text_truncation_abstention_pii_and_context_switch(p1_client: TestClient) -> None:
    # 1. Long text > 1800 chars + >20 rejected alternatives + tightened abstention
    p1_client.post("/api/cases", json={"case_id": "P1-DEEP", "title": "Deep Document & Volume Test"})
    padding = ("Routine telemetry line without incident data.\n" * 80)  # >3600 chars
    deep_doc = (padding + "2026-11-20T08:00:00Z Unique artifact ZYPHRTOKEN99 found deep inside log.\n").encode("utf-8")
    bulk_files = [("deep_log.txt", deep_doc)] + [
        (f"filler_{i:02d}.txt", f"2026-11-20T09:{i:02d}:00Z Filler entry {i} unrelated topic.\n".encode("utf-8"))
        for i in range(22)
    ]
    _upload(p1_client, "P1-DEEP", bulk_files)

    sel_deep = p1_client.post(
        "/api/cases/P1-DEEP/justification/select",
        json={"query_or_task": "ZYPHRTOKEN99", "top_k": 1, "run_adaptive_correction": False},
    ).json()["decision"]
    assert sel_deep["selected_evidence"][0]["original_filename"] == "deep_log.txt"
    assert "ZYPHRTOKEN99" in sel_deep["selected_evidence"][0]["extracted_information"]
    assert len(sel_deep["rejected_alternatives"]) == 20
    assert sel_deep["total_rejected_count"] == 22
    assert sel_deep["rejected_truncated"] is True

    # Unrelated query against files with extracted events -> MUST abstain (avg_rel < 0.25)
    abst = p1_client.post(
        "/api/cases/P1-DEEP/justification/select",
        json={"query_or_task": "quantum cryptocurrency wallet seed phrase", "top_k": 3, "run_adaptive_correction": False},
    ).json()["decision"]
    assert abst["confidence_assessment"]["abstained"] is True
    assert abst["confidence_assessment"]["stance"] == "insufficient_evidence"

    # 2. LLM output citation guard strips fabricated [EVD-FAKE-999]
    fake_provider = MagicMock()
    fake_provider.check_health.return_value = AIProviderHealth(
        provider_id="ollama", display_name="Mock", available=True, enabled=True,
        sovereign_local_only=True, endpoint="http://127.0.0.1:11434",
        active_model="mock", model_version="1.5B", licence="test",
    )
    fake_provider.generate_grounded_summary.return_value = AIProviderResult(
        ok=True, provider_id="ollama", model_used="mock",
        text="See [EVD-FAKE-999] for proof regarding ZYPHRTOKEN99.",
    )
    db = SessionLocal()
    try:
        with patch("app.intelligence.approach3.justification_engine.get_ai_provider", return_value=fake_provider):
            guarded = evaluate_and_justify_selection(
                db,
                "P1-DEEP",
                "ZYPHRTOKEN99",
                settings=RuntimeSettings(ai_provider="ollama", ollama_enabled=True),
                persist=False,
            )
        assert guarded["ai_citation_validation"]["sanitized"] is True
        assert "EVD-FAKE-999" in guarded["ai_citation_validation"]["rejected_references"]
        assert "EVD-FAKE-999" not in guarded["epistemic_separation"]["ai_interpretations"][0].split("[Citation Guard")[0]
    finally:
        db.close()

    # 3. PII scrubbing word boundaries ("Mark" must not corrupt "market" or "benchmark")
    ent = Entity(
        entity_id="ENT-TEST-MARK",
        case_id="P1-DEEP",
        entity_type="person",
        value="Mark",
        normalized_value="mark",
        display_label="Mark",
    )
    ent_phone = Entity(
        entity_id="ENT-TEST-PH",
        case_id="P1-DEEP",
        entity_type="phone",
        value="+91 9876543210",
        normalized_value="+919876543210",
        display_label="+91 9876543210",
    )
    pat = _abstract_learning_pattern(
        "Mark checked market benchmark logs using +919876543210.",
        case_id="P1-DEEP",
        source_files=[],
        original_ids=[],
        corrected_ids=[],
        entities=[ent, ent_phone],
        task_type="evidence_selection",
    )
    scrub = pat["scrubbed_rationale"]
    assert "market" in scrub
    assert "benchmark" in scrub
    assert "<PERSON>" in scrub
    assert "+919876543210" not in scrub

    # 4. CONTEXT_CONFLICT switch cleanup when confirmed_case_id IS already set
    db = SessionLocal()
    try:
        sess = FeedbackContextSession(
            context_id="FCTX-CONF-TEST",
            ui_active_case_id="P1-A",
            confirmed_case_id="P1-A",
            context_state="CONTEXT_CONFLICT",
            clarification_prompt="Conflict detected",
            sequence_count=1,
        )
        db.add(sess)
        db.flush()
        db.add(InvestigatorFeedbackEntry(
            feedback_id="FDBK-CONF-TEST",
            context_id="FCTX-CONF-TEST",
            sequence_number=1,
            ui_case_id="P1-A",
            feedback_text="Check beta_fw.log firewall rule change.",
            status="quarantined_for_review",
            validation_outcome="QUARANTINED_FOR_REVIEW",
        ))
        db.commit()
    finally:
        db.close()

    sw = p1_client.post(
        "/api/learning/feedback/FDBK-CONF-TEST/clarify",
        json={"action": "switch_case", "intended_case_id": "P1-B"},
    )
    assert sw.status_code == 200
    db = SessionLocal()
    try:
        old_sess = db.query(FeedbackContextSession).filter(FeedbackContextSession.context_id == "FCTX-CONF-TEST").first()
        assert old_sess.context_state == "CONFIRMED"
        assert old_sess.confirmed_case_id == "P1-A"
        assert old_sess.clarification_prompt == ""
    finally:
        db.close()
