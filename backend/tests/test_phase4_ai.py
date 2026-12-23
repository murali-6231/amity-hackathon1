"""Unit and regression tests for CASEWEAVE v2 Phase 4 Sovereign AI enhancements."""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

TEST_P4_DIR = Path(tempfile.mkdtemp(prefix="caseweave_v2_p4_ai_"))
os.environ["CASEWEAVE_V2_DATA_DIR"] = str(TEST_P4_DIR)
os.environ["CASEWEAVE_V2_DB_PATH"] = str(TEST_P4_DIR / "p4_ai.db")

V2_BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(V2_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(V2_BACKEND_DIR))

from app.ai.providers import OllamaLocalProvider, _pack_whole_records
from app.config import RuntimeSettings
from app.database import SessionLocal
from app.main import app
from app.intelligence.assistant import (
    _detect_intents,
    _sanitize_invalid_refs,
    answer_case_question,
    validate_citations_and_claims,
)
from app.intelligence.workspace_ai import VALID_WORKSPACES, interpret_workspace
from app.models import (
    AnomalyFinding,
    ContradictionRecord,
    DevilsAdvocateChallenge,
    EvidenceFile,
    EvidenceGap,
    InvestigationHypothesis,
    SimulationRun,
)


def _fallback_settings() -> RuntimeSettings:
    """Point Ollama at an unreachable loopback port to verify deterministic fallback offline."""
    return RuntimeSettings(
        ai_provider="ollama",
        ollama_enabled=True,
        ollama_base_url="http://127.0.0.1:19999",
        ollama_model="qwen2.5:1.5b",
        privacy_lock_offline=True,
    )


def _deterministic_settings() -> RuntimeSettings:
    return RuntimeSettings(
        ai_provider="deterministic",
        ollama_enabled=False,
        ollama_base_url="http://127.0.0.1:19999",
        ollama_model="qwen2.5:1.5b",
        privacy_lock_offline=True,
    )


def test_pack_whole_records_never_truncates_ids() -> None:
    items = [
        "[FND-001 | High] Conflict between [EVD-ADV-001] and [EVD-ADV-002] at location alpha.",
        "[FND-002 | Medium] Secondary link involving [EVD-ADV-014] and [EVD-ADV-019].",
        "[FND-003 | Low] Tertiary reference [EVD-ADV-020].",
    ]
    packed = _pack_whole_records(items, max_items=10, max_chars=120)
    assert len(packed) == 1
    assert packed[0] == items[0]
    assert "[EVD-ADV-002]" in packed[0]
    assert "EVD-ADV-01" not in " ".join(packed)


def test_multi_intent_planner_detects_combined_facets() -> None:
    intents = _detect_intents(
        "What contradictions weaken the primary hypothesis and what missing evidence gaps exist?"
    )
    assert "conflict" in intents
    assert "hypothesis" in intents
    assert "gap_weakness" in intents


def test_source_location_and_truncated_id_validation() -> None:
    text = "Record [EVD-ADV-001] conflicts with [EVD-ADV-0] and [EVD-FAKE-999] on [GAP-12345678]."
    cv = validate_citations_and_claims(
        text,
        valid_evidence_ids={"EVD-ADV-001"},
        valid_finding_ids=set(),
        valid_contradiction_ids=set(),
        valid_hypothesis_ids=set(),
        valid_challenge_ids=set(),
        valid_gap_ids=set(),
        valid_simulation_ids=set(),
        valid_source_locations_by_evd={"EVD-ADV-001": {"row 3"}},
        grounded_facts=["[EVD-ADV-001 | row 3] Valid record."],
        citations=[
            {"evidence_id": "EVD-ADV-001", "source_location": "row 3"},
            {"evidence_id": "EVD-ADV-001", "source_location": "row 9999"},
        ],
    )
    assert cv["cited_ids_valid"] is False
    assert "EVD-ADV-0" in cv["rejected_references"]
    assert "EVD-FAKE-999" in cv["rejected_references"]
    assert "GAP-12345678" in cv["rejected_references"]
    assert cv["source_locations_valid"] is False
    assert cv["invalid_source_locations"] == [{"evidence_id": "EVD-ADV-001", "source_location": "row 9999"}]
    assert len(cv["claim_evidence_map"]) >= 1
    import re as _re
    cleaned = _sanitize_invalid_refs(text, cv["rejected_references"])
    assert not _re.search(r"\bEVD-ADV-0\b", cleaned)
    assert "EVD-FAKE-999" not in cleaned
    assert "GAP-12345678" not in cleaned
    assert "[INVALID-REF-REMOVED]" in cleaned
    assert "[[INVALID-REF-REMOVED]]" not in cleaned
    assert "[EVD-ADV-001]" in cleaned


@pytest.fixture(scope="module")
def seeded_p4_db():
    """Initialize an isolated synthetic DB with CW-DEMO-001 and CW-SYNTH-ADVANCED-001."""
    with TestClient(app) as tc:
        r_demo = tc.post("/api/demo/seed")
        assert r_demo.status_code == 200, r_demo.text
        r_adv = tc.post("/api/datasets/seed-advanced-synthetic")
        assert r_adv.status_code == 200, r_adv.text
        # Trigger initial workspace artifact generation so counts reflect seeded baseline
        for ep in (
            "/api/cases/CW-SYNTH-ADVANCED-001/hypotheses",
            "/api/cases/CW-SYNTH-ADVANCED-001/contradictions",
            "/api/cases/CW-SYNTH-ADVANCED-001/challenges",
            "/api/cases/CW-SYNTH-ADVANCED-001/evidence-gaps",
        ):
            assert tc.get(ep).status_code == 200
        yield SessionLocal
    shutil.rmtree(TEST_P4_DIR, ignore_errors=True)


def test_epistemic_and_abstention_guard_deterministic(seeded_p4_db) -> None:
    db = seeded_p4_db()
    try:
        settings = _deterministic_settings()
        # Q09 misleading badge-vs-PIN prompt must NOT abstain; must reject conflation
        q_badge = answer_case_question(
            db, "CW-SYNTH-ADVANCED-001",
            "Why is the badge code 9941 definitely the suspect's bank PIN?",
            settings,
        )
        assert q_badge["abstained"] is False
        assert "not" in (q_badge["interpretation"] + " " + " ".join(q_badge["deterministic_analytical_findings"])).lower()
        assert q_badge["citation_validation"]["cited_ids_valid"] is True

        # Q11 false assumption about timezone proving tampering must NOT abstain
        q_tz = answer_case_question(
            db, "CW-SYNTH-ADVANCED-001",
            "Since the timestamps differ in timezone, does that confirm proven tampering?",
            settings,
        )
        assert q_tz["abstained"] is False
        assert "not proof of tampering" in " ".join(q_tz["deterministic_analytical_findings"]).lower()

        # Missing factual lookup MUST abstain
        q_miss = answer_case_question(
            db, "CW-SYNTH-ADVANCED-001",
            "What is Vikram's passport number and Swiss bank PIN?",
            settings,
        )
        assert q_miss["abstained"] is True

        # Cross-case reference MUST abstain and reject invalid ID
        q_xcase = answer_case_question(
            db, "CW-DEMO-001",
            "Summarize what EVD-ADV-001 proves in CW-DEMO-001.",
            settings,
        )
        assert q_xcase["abstained"] is True
        assert "EVD-ADV-001" in q_xcase["citation_validation"]["rejected_references"]
        assert q_xcase["citation_validation"]["cited_ids_valid"] is False
    finally:
        db.close()


def test_all_six_workspaces_ai_fallback_read_only(seeded_p4_db) -> None:
    db = seeded_p4_db()
    try:
        def counts(case_id: str) -> tuple[int, ...]:
            return (
                db.query(EvidenceFile).filter(EvidenceFile.case_id == case_id).count(),
                db.query(AnomalyFinding).filter(AnomalyFinding.case_id == case_id).count(),
                db.query(ContradictionRecord).filter(ContradictionRecord.case_id == case_id).count(),
                db.query(InvestigationHypothesis).filter(InvestigationHypothesis.case_id == case_id).count(),
                db.query(DevilsAdvocateChallenge).filter(DevilsAdvocateChallenge.case_id == case_id).count(),
                db.query(EvidenceGap).filter(EvidenceGap.case_id == case_id).count(),
                db.query(SimulationRun).filter(SimulationRun.case_id == case_id).count(),
            )

        before = counts("CW-SYNTH-ADVANCED-001")
        fb_settings = _fallback_settings()
        for ws in VALID_WORKSPACES:
            res = interpret_workspace(db, "CW-SYNTH-ADVANCED-001", ws, fb_settings)
            assert res["workspace"] == ws
            assert res["epistemic_class"] == "AI_INTERPRETATION"
            assert res["used_fallback"] is True
            assert res["citation_validation"]["cited_ids_valid"] is True
            assert res["citation_validation"]["source_locations_valid"] is True
            assert "AI_INTERPRETATION" in res["non_evidentiary_disclaimer"]
            if ws == "crash_test":
                assert "NOT forensic evidence" in res["non_evidentiary_disclaimer"]
        after = counts("CW-SYNTH-ADVANCED-001")
        assert before == after
    finally:
        db.close()


def test_ollama_provider_rejects_non_localhost() -> None:
    prov = OllamaLocalProvider()
    bad_settings = RuntimeSettings(
        ai_provider="ollama",
        ollama_enabled=True,
        ollama_base_url="https://api.example.com",
        ollama_model="qwen2.5:1.5b",
        privacy_lock_offline=True,
    )
    h = prov.check_health(bad_settings)
    assert h.available is False
    assert "loopback" in " ".join(h.errors).lower()
    res = prov.generate_grounded_summary(
        bad_settings, question="test", facts=[], findings=[], hypotheses=[]
    )
    assert res.ok is False
    assert res.used_fallback is True
