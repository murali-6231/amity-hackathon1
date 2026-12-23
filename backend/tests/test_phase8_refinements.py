"""Reproducible regression tests for Phase 8 refinements (F-01 generic entity/disambiguation & F-03 statement contradiction)."""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

TEST_P8_DIR = Path(tempfile.mkdtemp(prefix="caseweave_v2_p8_refinements_"))
os.environ["CASEWEAVE_V2_DATA_DIR"] = str(TEST_P8_DIR)
os.environ["CASEWEAVE_V2_DB_PATH"] = str(TEST_P8_DIR / "p8_refinements.db")

V2_BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(V2_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(V2_BACKEND_DIR))

from app.intelligence.entity_extractor import extract_entities_from_text  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture(scope="module")
def p8_client():
    with TestClient(app) as tc:
        yield tc
    shutil.rmtree(TEST_P8_DIR, ignore_errors=True)


def test_f01_generic_note_words_not_unique_entities_and_preserve_ambiguity(p8_client: TestClient) -> None:
    # Direct extractor check: device_note prose and generic single tokens must not produce unique entities
    ents = extract_entities_from_text(
        "",
        structured_hints={
            "person": "Meera Nair",
            "badge_id": "9941",
            "device_note": "Routine night shift",
            "device_status": "active",
            "device_id": "WS-09",
            "device": "Routine",
            "location": "Normal",
            "account_id": "Pending",
        },
    )
    labels = {e.display_label.lower() for e in ents}
    assert "routine night shift" not in labels
    assert "routine" not in labels
    assert "active" not in labels
    assert "normal" not in labels
    assert "pending" not in labels
    assert any(e.entity_type == "device_id" and e.display_label == "WS-09" for e in ents)

    # End-to-end disambiguation check across two unrelated cases
    assert p8_client.post("/api/cases", json={"case_id": "P8-C1", "title": "Harbour Access"}).status_code == 201
    assert p8_client.post("/api/cases", json={"case_id": "P8-C2", "title": "Billing Audit"}).status_code == 201
    assert p8_client.post(
        "/api/cases/P8-C1/evidence/upload?auto_analyze=true&sync=true",
        files=[(
            "files",
            (
                "badge_access.csv",
                b"timestamp,person,badge_id,door,result,device_note\n"
                b"2026-12-10T22:20:15Z,Meera Nair,9941,ServerRoom-Door2,GRANTED,Routine night shift\n",
                "text/csv",
            ),
        )],
    ).status_code == 200
    assert p8_client.post(
        "/api/cases/P8-C2/evidence/upload?auto_analyze=true&sync=true",
        files=[(
            "files",
            (
                "payroll.txt",
                b"2026-12-10T10:00:00Z Finance clerk approved vendor payout INV-BETA-88.\n",
                "text/plain",
            ),
        )],
    ).status_code == 200

    # Generic feedback referencing "routine" must remain AMBIGUOUS & NEEDS_CLARIFICATION (never narrowed or confirmed)
    fb = p8_client.post(
        "/api/learning/feedback",
        json={
            "feedback_text": "Please review the routine transaction note attached later.",
            "start_new_context": True,
        },
    )
    assert fb.status_code == 200, fb.text
    body = fb.json()
    assert body["context_session"]["context_state"] == "AMBIGUOUS"
    assert body["feedback"]["validation_outcome"] == "NEEDS_CLARIFICATION"
    assert body["feedback"]["associated_case_id"] is None
    # Verify "routine" is never reported as a matched unique entity
    for cand in body["context_session"]["candidate_cases"]:
        assert "routine" not in [m.lower() for m in cand.get("matched_entities", [])]

    # Specific unique entity match ("Meera Nair") still narrows cleanly to P8-C1
    fb_spec = p8_client.post(
        "/api/learning/feedback",
        json={
            "feedback_text": "Check the access record for Meera Nair at ServerRoom-Door2.",
            "start_new_context": True,
        },
    ).json()
    assert fb_spec["context_session"]["context_state"] == "PROVISIONALLY_IDENTIFIED"
    assert fb_spec["context_session"]["candidate_cases"][0]["case_id"] == "P8-C1"


def test_f03_statement_denial_vs_structured_access_contradiction(p8_client: TestClient) -> None:
    assert p8_client.post("/api/cases", json={"case_id": "P8-CTR-1", "title": "Denial Conflict Test"}).status_code == 201
    up = p8_client.post(
        "/api/cases/P8-CTR-1/evidence/upload?auto_analyze=true&sync=true",
        files=[
            (
                "files",
                (
                    "chat.txt",
                    b"[10/12/2026, 22:45:00] Meera Nair: Actually I never entered the server room at 22:20.\n",
                    "text/plain",
                ),
            ),
            (
                "files",
                (
                    "badge.csv",
                    b"timestamp,person,badge_id,door,result,device_note\n"
                    b"2026-12-10T22:20:15Z,Meera Nair,9941,ServerRoom-Door2,GRANTED,Reader-Core\n"
                    b"2026-12-10T22:21:00Z,Meera Nair,9941,ServerRoom-Door3,DENIED,Reader-West\n",
                    "text/csv",
                ),
            ),
        ],
    )
    assert up.status_code == 200
    ev_by_name = {e["original_filename"]: e["evidence_id"] for e in up.json()["uploaded"]}

    ctrs = p8_client.post("/api/cases/P8-CTR-1/contradictions/detect").json()
    stmt_ctrs = [c for c in ctrs if c["contradiction_type"] == "statement_vs_event"]
    # Exactly the GRANTED record should conflict; the DENIED swipe must not falsely contradict denial of entry
    assert len(stmt_ctrs) == 1, f"Expected 1 statement_vs_event contradiction, got {stmt_ctrs}"
    c = stmt_ctrs[0]
    assert c["resolution_status"] == "unresolved"
    assert c["is_formatting_or_tz_only"] is False
    assert "do not establish intent or guilt" in c["description"].lower()
    assert c["side_a_references"][0]["evidence_id"] == ev_by_name["chat.txt"]
    assert c["side_a_references"][0]["source_location"]
    assert c["side_a_references"][0]["event_id"]
    assert c["side_b_references"][0]["evidence_id"] == ev_by_name["badge.csv"]
    assert c["side_b_references"][0]["source_location"]
    assert c["side_b_references"][0]["event_id"]
    assert "GRANTED" in c["side_b_summary"]

    # Approach 1/2 /api/v1 compatibility check preserves both sides & evidence references
    v1_ctr = p8_client.get("/api/v1/cases/P8-CTR-1/contradictions").json()
    v1_stmt = [x for x in v1_ctr["contradictions"] if x["category"] == "STATEMENT_VS_EVENT"]
    assert len(v1_stmt) == 1
    assert ev_by_name["chat.txt"] in v1_stmt[0]["sideA"]["evidenceIds"]
    assert ev_by_name["badge.csv"] in v1_stmt[0]["sideB"]["evidenceIds"]

    # Next-day plain-text interview statement denial also triggers with temporal verification note
    assert p8_client.post("/api/cases", json={"case_id": "P8-CTR-2", "title": "Next-Day Plaintext Denial"}).status_code == 201
    up2 = p8_client.post(
        "/api/cases/P8-CTR-2/evidence/upload?auto_analyze=true&sync=true",
        files=[
            (
                "files",
                (
                    "interview_statement.txt",
                    b"2026-12-11T10:15:00Z Statement by Rohan Patel: I denied entering ServerRoom-Door2 at 22:20.\n",
                    "text/plain",
                ),
            ),
            (
                "files",
                (
                    "door_log.csv",
                    b"timestamp,person,checkpoint,access\n"
                    b"2026-12-10T22:20:00Z,Rohan Patel,ServerRoom-Door2,GRANTED\n",
                    "text/csv",
                ),
            ),
        ],
    )
    assert up2.status_code == 200
    ev2 = {e["original_filename"]: e["evidence_id"] for e in up2.json()["uploaded"]}
    ctrs2 = p8_client.post("/api/cases/P8-CTR-2/contradictions/detect").json()
    stmt2 = [c for c in ctrs2 if c["contradiction_type"] == "statement_vs_event"]
    assert len(stmt2) == 1
    assert stmt2[0]["side_a_references"][0]["evidence_id"] == ev2["interview_statement.txt"]
    assert stmt2[0]["side_b_references"][0]["evidence_id"] == ev2["door_log.csv"]
    assert "verify the exact date/time window" in stmt2[0]["description"].lower()
