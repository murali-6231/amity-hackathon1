"""Integration tests for Phase 2A (/api/v1 compatibility router, simulations, reviews, robustness, and live HttpCaseWeaveAdapter)."""

from __future__ import annotations

import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import pytest
import uvicorn
from fastapi.testclient import TestClient


TEST_V1_DIR = Path(tempfile.mkdtemp(prefix="caseweave_v2_v1compat_tests_"))
os.environ["CASEWEAVE_V2_DATA_DIR"] = str(TEST_V1_DIR)

V2_BACKEND_DIR = Path(__file__).resolve().parents[2] / "backend"
if str(V2_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(V2_BACKEND_DIR))

from app.config import ensure_directories, resolve_tool_binary  # noqa: E402
from app.core.vault import compute_sha256_file  # noqa: E402
from app.database import init_db  # noqa: E402
from app.intelligence.contradiction_engine import (  # noqa: E402
    detect_case_contradictions,
    is_timezone_or_formatting_difference_only,
)
from app.main import app  # noqa: E402


def _seed_conflict_case(client: TestClient) -> str:
    c = client.post(
        "/api/cases",
        json={"title": "Phase 2A Compatibility Integration Case", "description": "Tests 15 adapter methods"},
    )
    assert c.status_code == 201
    cid = c.json()["case_id"]

    stmt_txt = (
        "2026-12-22T10:10:00+05:30 Statement by Vikram Rao: I claimed I never left Depot West "
        "and Invoice INV-778 quantity INR 50000 was paid to phone +91-9811122233 at 19.07600, 72.87770.\n"
    ).encode()
    tel_csv = (
        b"timestamp,person,phone,location,latitude,longitude,notes\n"
        b"2026-12-22T10:14:00+05:30,Sanjay Patel,+91-9811122233,Harbor Gate 4,18.52040,73.85670,Invoice INV-778 total INR 92000 paid\n"
    )
    vcf_a = b"BEGIN:VCARD\nFN:Sanjay Patel\nTEL:+91-9811122233\nEND:VCARD\n"
    vcf_b = b"BEGIN:VCARD\nFN:Ramesh Kulkarni\nTEL:+91-9811122233\nEND:VCARD\n"
    auth_log = b"2026-12-22T10:16:00Z sshd[10]: Failed password for admin from 203.0.113.55 port 4444 ssh2\n"

    up = client.post(
        f"/api/cases/{cid}/evidence/upload?auto_analyze=true&sync=true",
        files=[
            ("files", ("statement.txt", stmt_txt, "text/plain")),
            ("files", ("telemetry.csv", tel_csv, "text/csv")),
            ("files", ("contact_a.vcf", vcf_a, "text/vcard")),
            ("files", ("contact_b.vcf", vcf_b, "text/vcard")),
            ("files", ("auth.log", auth_log, "text/plain")),
        ],
    )
    assert up.status_code == 200
    assert len(up.json()["uploaded"]) == 5
    return cid


@pytest.fixture(scope="module")
def compat_client():
    ensure_directories()
    init_db()
    with TestClient(app) as client:
        yield client
    shutil.rmtree(TEST_V1_DIR, ignore_errors=True)


def test_all_15_v1_compat_endpoints_and_existing_v2_compatibility(compat_client: TestClient):
    cid = _seed_conflict_case(compat_client)

    # 0. /api/v1/health & /api/health
    h_v1 = compat_client.get("/api/v1/health")
    h_v2 = compat_client.get("/api/health")
    assert h_v1.status_code == 200 and h_v1.json()["status"] == "OK" and h_v1.json()["contractVersion"] == "1.0.0"
    assert h_v2.status_code == 200 and h_v2.json()["status"] == "ok"

    # 1. getCaseOverview
    ov = compat_client.get(f"/api/v1/cases/{cid}/overview")
    assert ov.status_code == 200
    ov_data = ov.json()
    assert ov_data["adapterMode"] == "LAPTOP1_HTTP_V2"
    assert ov_data["case"]["caseId"] == cid
    assert ov_data["counts"]["evidence"] == 5
    assert ov_data["counts"]["hypotheses"] >= 2
    assert ov_data["counts"]["challenges"] >= 2
    assert ov_data["counts"]["contradictions"] >= 1
    assert len(ov_data["findings"]) >= 1
    assert "isSingleSource" in ov_data["findings"][0]
    assert "independentCorroborationCount" in ov_data["findings"][0]

    # 2. getEvidenceList
    ev_list = compat_client.get(f"/api/v1/cases/{cid}/evidence")
    assert ev_list.status_code == 200
    ev_items = ev_list.json()
    assert len(ev_items) == 5
    assert all("evidenceId" in e and "hashSha256" in e and "epistemicClass" in e for e in ev_items)

    # 3. getHypothesisArena
    arena = compat_client.get(f"/api/v1/cases/{cid}/hypotheses")
    assert arena.status_code == 200
    arena_data = arena.json()
    assert arena_data["forcesSingleWinner"] is False
    assert len(arena_data["hypotheses"]) >= 2
    assert "supportingEvidenceIds" in arena_data["hypotheses"][0]

    # 5. getDevilsAdvocate
    da = compat_client.get(f"/api/v1/cases/{cid}/challenges")
    assert da.status_code == 200
    da_data = da.json()
    assert da_data["totalChallenges"] == len(da_data["challenges"]) >= 2

    # 7. getContradictions (substantive vs includeFormattingOnly=true)
    ctrs_sub = compat_client.get(f"/api/v1/cases/{cid}/contradictions?includeFormattingOnly=false").json()
    ctrs_all = compat_client.get(f"/api/v1/cases/{cid}/contradictions?includeFormattingOnly=true").json()
    assert ctrs_sub["substantiveCount"] == len(ctrs_sub["contradictions"]) >= 1
    assert len(ctrs_all["contradictions"]) == ctrs_sub["substantiveCount"] + ctrs_sub["formattingOnlyFilteredCount"]

    # 9. getEvidenceShadow
    sh = compat_client.get(f"/api/v1/cases/{cid}/evidence-shadow")
    assert sh.status_code == 200
    sh_data = sh.json()
    assert sh_data["summary"]["totalGaps"] == len(sh_data["prioritizedGaps"]) >= 1
    ranks = [g["priorityRank"] for g in sh_data["prioritizedGaps"]]
    assert ranks == list(range(1, len(ranks) + 1))

    # 10. getSimulationScenarios
    sc = compat_client.get(f"/api/v1/cases/{cid}/simulations/scenarios")
    assert sc.status_code == 200
    sc_types = {s["simulationType"] for s in sc.json()}
    assert {"SOURCE_REMOVAL", "TIMESTAMP_UNCERTAINTY", "IDENTITY_UNCERTAINTY", "ALTERNATIVE_HYPOTHESIS_COMPARISON"}.issubset(sc_types)

    # Existing V2 endpoints still work alongside /api/v1
    assert compat_client.get(f"/api/cases/{cid}/summary").status_code == 200
    assert compat_client.get(f"/api/cases/{cid}/robustness").status_code == 200
    assert compat_client.get(f"/api/cases/{cid}/reviews").status_code == 200


def test_four_simulation_modes_isolation_and_robustness_markdown(compat_client: TestClient):
    cid = _seed_conflict_case(compat_client)
    ov_before = compat_client.get(f"/api/v1/cases/{cid}/overview").json()
    ev_items = compat_client.get(f"/api/v1/cases/{cid}/evidence").json()
    first_ev = ev_items[0]["evidenceId"]
    first_evt = ov_before["timeline"][0]["eventId"]
    first_ent = ov_before["entities"][0]["entityId"]

    # 11a. SOURCE_REMOVAL
    s1 = compat_client.post(
        f"/api/v1/cases/{cid}/simulations/run",
        json={"simulationType": "SOURCE_REMOVAL", "config": {"removedEvidenceIds": [first_ev]}},
    )
    assert s1.status_code == 201
    s1_data = s1.json()
    assert s1_data["simulationType"] == "SOURCE_REMOVAL"
    assert s1_data["isHypothetical"] is True
    assert s1_data["isIsolated"] is True
    assert s1_data["originalStateModified"] is False
    assert s1_data["epistemicClass"] == "SIMULATED_OUTCOME"
    assert s1_data["reproducibilityHash"].startswith("sim-v1-")

    # 11b. TIMESTAMP_UNCERTAINTY with eventAdjustments
    s2 = compat_client.post(
        f"/api/v1/cases/{cid}/simulations/run",
        json={
            "simulationType": "TIMESTAMP_UNCERTAINTY",
            "config": {"eventAdjustments": [{"eventId": first_evt, "deltaMinutes": 180, "boundNote": "Bounded clock shift"}]},
        },
    )
    assert s2.status_code == 201
    s2_data = s2.json()
    assert s2_data["simulationType"] == "TIMESTAMP_UNCERTAINTY"
    assert "originalTimeline" in s2_data["results"]
    assert "simulatedTimeline" in s2_data["results"]

    # 11c. IDENTITY_UNCERTAINTY
    s3 = compat_client.post(
        f"/api/v1/cases/{cid}/simulations/run",
        json={"simulationType": "IDENTITY_UNCERTAINTY", "config": {"unknownEntityIds": [first_ent]}},
    )
    assert s3.status_code == 201 and s3.json()["simulationType"] == "IDENTITY_UNCERTAINTY"

    # 11d. ALTERNATIVE_HYPOTHESIS_COMPARISON
    s4 = compat_client.post(
        f"/api/v1/cases/{cid}/simulations/run",
        json={"simulationType": "ALTERNATIVE_HYPOTHESIS_COMPARISON", "config": {}},
    )
    assert s4.status_code == 201
    s4_data = s4.json()
    assert s4_data["simulationType"] == "ALTERNATIVE_HYPOTHESIS_COMPARISON"
    assert len(s4_data["results"]["affectedHypotheses"]) >= 2

    # Invalid simulationType fails cleanly without polluting simulations list
    bad_sim = compat_client.post(
        f"/api/v1/cases/{cid}/simulations/run",
        json={"simulationType": "INVALID_MODE", "config": {}},
    )
    assert bad_sim.status_code == 422

    # 12. getSimulations
    sims = compat_client.get(f"/api/v1/cases/{cid}/simulations").json()
    assert len(sims) == 4

    # Strict isolation: underlying counts, findings, entities, timeline unchanged
    ov_after = compat_client.get(f"/api/v1/cases/{cid}/overview").json()
    assert ov_after["counts"]["evidence"] == ov_before["counts"]["evidence"]
    assert ov_after["counts"]["entities"] == ov_before["counts"]["entities"]
    assert ov_after["counts"]["events"] == ov_before["counts"]["events"]
    assert ov_after["counts"]["findings"] == ov_before["counts"]["findings"]
    assert ov_after["findings"] == ov_before["findings"]

    # 13 & 14. Robustness JSON + Markdown export
    rob = compat_client.get(f"/api/v1/cases/{cid}/robustness-report")
    assert rob.status_code == 200
    rob_data = rob.json()
    assert rob_data["hasUniversalTruthScore"] is False
    assert "formula" in rob_data["metricMethodology"]
    assert isinstance(rob_data["sourceSensitivity"], list)
    assert rob_data["summaryMetrics"]["recordedSimulationsCount"] == 4

    rob_md = compat_client.get(f"/api/v1/cases/{cid}/robustness-report?format=markdown")
    assert rob_md.status_code == 200
    assert "text/markdown" in rob_md.headers["content-type"]
    assert f"# CASEWEAVE V2 — Robustness Report ({cid})" in rob_md.text
    assert "## Source-Removal Sensitivity (Leave-One-Out)" in rob_md.text


def test_review_actions_mandatory_reason_and_contradiction_under_review(compat_client: TestClient):
    cid = _seed_conflict_case(compat_client)
    hyps = compat_client.get(f"/api/v1/cases/{cid}/hypotheses").json()["hypotheses"]
    hid = hyps[0]["hypothesisId"]
    chgs = compat_client.get(f"/api/v1/cases/{cid}/challenges").json()["challenges"]
    chid = chgs[0]["challengeId"]
    ctrs = compat_client.get(f"/api/v1/cases/{cid}/contradictions").json()["contradictions"]
    ctrid = ctrs[0]["contradictionId"]

    # Timezone equal-instant helper
    assert is_timezone_or_formatting_difference_only("2026-11-08T16:48:00Z", "2026-11-08T22:18:00+05:30") is True
    assert is_timezone_or_formatting_difference_only("2026-11-08T16:48:00Z", "2026-11-08T20:18:00+05:30") is False

    # 4. Hypothesis mandatory reason/input checks + actions
    assert compat_client.post(f"/api/v1/cases/{cid}/hypotheses/{hid}/review", json={"action": "REJECT", "reason": "  "}).status_code == 422
    assert compat_client.post(f"/api/v1/cases/{cid}/hypotheses/{hid}/review", json={"action": "REQUEST_EVIDENCE", "requestedEvidence": ""}).status_code == 422
    assert compat_client.post(f"/api/v1/cases/{cid}/hypotheses/{hid}/review", json={"action": "COMMENT", "comment": ""}).status_code == 422

    req_ev = compat_client.post(
        f"/api/v1/cases/{cid}/hypotheses/{hid}/review",
        json={"action": "REQUEST_EVIDENCE", "requestedEvidence": "Subpoena carrier tower log", "reviewer": "Inspector-A"},
    )
    assert req_ev.status_code == 200
    assert req_ev.json()["hypothesis"]["status"] == "NEEDS_EVIDENCE"
    assert "Subpoena carrier tower log" in req_ev.json()["hypothesis"]["missingEvidence"]

    rej_h = compat_client.post(
        f"/api/v1/cases/{cid}/hypotheses/{hid}/review",
        json={"action": "REJECT", "reason": "Contradicted by independent hardware log", "reviewer": "Inspector-A"},
    )
    assert rej_h.status_code == 200
    assert rej_h.json()["hypothesis"]["status"] == "REJECTED"
    assert rej_h.json()["hypothesis"]["rejectionReason"] == "Contradicted by independent hardware log"

    ret_h = compat_client.post(
        f"/api/v1/cases/{cid}/hypotheses/{hid}/review",
        json={"action": "RETAIN", "comment": "Retained after secondary review", "reviewer": "Inspector-A"},
    )
    assert ret_h.status_code == 200 and ret_h.json()["hypothesis"]["status"] == "RETAINED"

    # 6. Challenge mandatory rejection reason + REQUIRES_VERIFICATION round-trip
    assert compat_client.post(f"/api/v1/cases/{cid}/challenges/{chid}/review", json={"status": "REJECTED", "reason": ""}).status_code == 422
    ver_ch = compat_client.post(
        f"/api/v1/cases/{cid}/challenges/{chid}/review",
        json={"status": "REQUIRES_VERIFICATION", "comment": "Need physical device log check", "reviewer": "Inspector-A"},
    )
    assert ver_ch.status_code == 200 and ver_ch.json()["challenge"]["status"] == "REQUIRES_VERIFICATION"
    reloaded_ch = compat_client.get(f"/api/v1/cases/{cid}/challenges").json()["challenges"]
    assert next(x for x in reloaded_ch if x["challengeId"] == chid)["status"] == "REQUIRES_VERIFICATION"

    # 8. Contradiction mandatory dismiss reason + UNDER_REVIEW persistence across recompute
    assert compat_client.post(f"/api/v1/cases/{cid}/contradictions/{ctrid}/review", json={"status": "DISMISSED", "reason": ""}).status_code == 422
    ur_ctr = compat_client.post(
        f"/api/v1/cases/{cid}/contradictions/{ctrid}/review",
        json={"status": "UNDER_REVIEW", "comment": "Investigating clock offset", "reviewer": "Inspector-A"},
    )
    assert ur_ctr.status_code == 200 and ur_ctr.json()["contradiction"]["status"] == "UNDER_REVIEW"

    # Re-run contradiction detection and ensure UNDER_REVIEW is preserved cleanly
    from app.database import SessionLocal

    db = SessionLocal()
    try:
        detect_case_contradictions(db, cid)
        db.commit()
    finally:
        db.close()
    after_ctr = compat_client.get(f"/api/v1/cases/{cid}/contradictions").json()["contradictions"]
    assert next(x for x in after_ctr if x["contradictionId"] == ctrid)["status"] == "UNDER_REVIEW"

    # 15. getReviewsAndAudit
    aud = compat_client.get(f"/api/v1/cases/{cid}/audit")
    assert aud.status_code == 200
    aud_data = aud.json()
    assert len(aud_data["reviews"]) >= 5
    assert len(aud_data["auditLogs"]) >= 5
    assert all(r["epistemicClass"] == "INVESTIGATOR_APPROVED" for r in aud_data["reviews"])


def test_entity_rejected_distinct_consistency_in_v1_compat(compat_client: TestClient):
    """Ensure entities marked UNVERIFIED_LINK never simultaneously report identityVerified=True."""
    cid = _seed_conflict_case(compat_client)
    from app.database import SessionLocal
    from app.models import Entity, EntityResolutionProposal

    db = SessionLocal()
    try:
        ents = db.query(Entity).filter(Entity.case_id == cid).all()
        assert len(ents) >= 2
        e0, e1 = ents[0], ents[1]
        # Force multi-source on e0 so len(srcs) >= 2 triggers the old inconsistency path
        e0_srcs = list({*__import__("json").loads(e0.source_evidence_ids_json or "[]"), "EVD-SYNTH-A", "EVD-SYNTH-B"})
        e0.source_evidence_ids_json = __import__("json").dumps(e0_srcs)
        db.add(
            EntityResolutionProposal(
                proposal_id="RES-TEST-REJ-001",
                case_id=cid,
                entity_a_id=e0.entity_id,
                entity_b_id=e1.entity_id,
                entity_a_label=e0.display_label,
                entity_b_label=e1.display_label,
                entity_type=e0.entity_type,
                similarity_score=0.72,
                reason="Test distinct rejection",
                status="rejected_distinct",
            )
        )
        db.commit()
        target_id = e0.entity_id
    finally:
        db.close()

    ov = compat_client.get(f"/api/v1/cases/{cid}/overview")
    assert ov.status_code == 200
    ent_row = next(e for e in ov.json()["entities"] if e["entityId"] == target_id)
    assert ent_row["verificationStatus"] == "UNVERIFIED_LINK"
    assert ent_row["identityVerified"] is False
    for ent in ov.json()["entities"]:
        if ent["verificationStatus"] != "VERIFIED":
            assert ent["identityVerified"] is False


def _resolve_laptop2_adapter_path() -> Path | None:
    env_override = os.environ.get("CASEWEAVE_LAPTOP2_ADAPTER_PATH", "").strip()
    v2_root = Path(__file__).resolve().parents[2]
    candidates = ([Path(env_override).expanduser()] if env_override else []) + [
        v2_root / "contracts" / "v1" / "adapter_interface.js",
        v2_root.parent / "CASEWEAVE_LAPTOP2_INTEGRATION_PACKAGE" / "mock_services" / "adapter_interface.js",
        Path.home() / "Desktop" / "CASEWEAVE_LAPTOP2_INTEGRATION_PACKAGE" / "mock_services" / "adapter_interface.js",
    ]
    for cand in candidates:
        try:
            if cand.exists() and cand.is_file():
                return cand
        except OSError:
            continue
    return None


def test_unmodified_laptop2_http_adapter_against_live_fastapi():
    """Verify Laptop 2's unmodified HttpCaseWeaveAdapter executes all 15 methods cleanly against Python FastAPI."""
    laptop2_adapter = _resolve_laptop2_adapter_path()
    node_bin = resolve_tool_binary("node")
    node_exe = Path(node_bin) if node_bin else None
    if laptop2_adapter is None or node_exe is None or not node_exe.exists():
        pytest.skip("Laptop 2 adapter or local node binary unavailable")

    ensure_directories()
    init_db()
    with TestClient(app) as tc:
        cid = _seed_conflict_case(tc)

    # Bind an ephemeral localhost port running the live ASGI app cleanly for this test only
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]

    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        deadline = time.time() + 10.0
        while time.time() < deadline and not server.started:
            time.sleep(0.05)
        assert server.started, "Ephemeral FastAPI server failed to start"

        js_script = f"""
import assert from 'node:assert/strict';
import {{ HttpCaseWeaveAdapter }} from {laptop2_adapter.as_uri()!r};

const adapter = new HttpCaseWeaveAdapter('http://127.0.0.1:{port}');
const cid = {cid!r};

const ov = await adapter.getCaseOverview(cid);
assert.equal(ov.case.caseId, cid);
const ev = await adapter.getEvidenceList(cid);
assert.ok(ev.length >= 5);
const arena = await adapter.getHypothesisArena(cid);
assert.ok(arena.hypotheses.length >= 2);
const hypId = arena.hypotheses[0].hypothesisId;
const hRev = await adapter.reviewHypothesis(cid, hypId, {{ action: 'RETAIN', comment: 'HttpAdapter OK', reviewer: 'L2-Test' }});
assert.equal(hRev.hypothesis.status, 'RETAINED');
const da = await adapter.getDevilsAdvocate(cid);
assert.ok(da.challenges.length >= 2);
const chId = da.challenges[0].challengeId;
const chRev = await adapter.reviewChallenge(cid, chId, {{ status: 'ACCEPTED', comment: 'Ack', reviewer: 'L2-Test' }});
assert.equal(chRev.challenge.status, 'ACCEPTED');
const ctr = await adapter.getContradictions(cid, {{ includeFormattingOnly: false }});
assert.ok(ctr.contradictions.length >= 1);
const ctrId = ctr.contradictions[0].contradictionId;
const ctrRev = await adapter.reviewContradiction(cid, ctrId, {{ status: 'UNDER_REVIEW', comment: 'Checking', reviewer: 'L2-Test' }});
assert.equal(ctrRev.contradiction.status, 'UNDER_REVIEW');
const sh = await adapter.getEvidenceShadow(cid);
assert.ok(sh.prioritizedGaps.length >= 1);
const scens = await adapter.getSimulationScenarios(cid);
assert.ok(scens.length >= 3);
const sim = await adapter.runCrashTestSimulation(cid, {{ simulationType: 'SOURCE_REMOVAL', config: {{ removedEvidenceIds: [ev[0].evidenceId] }} }});
assert.equal(sim.epistemicClass, 'SIMULATED_OUTCOME');
const sims = await adapter.getSimulations(cid);
assert.ok(sims.length >= 1);
const robJson = await adapter.getRobustnessReport(cid);
assert.equal(robJson.hasUniversalTruthScore, false);
const robMd = await adapter.getRobustnessReportMarkdown(cid);
assert.ok(robMd.includes('Robustness Report'));
const aud = await adapter.getReviewsAndAudit(cid);
assert.ok(aud.reviews.length >= 3 && aud.auditLogs.length >= 3);
console.log('ALL_15_HTTP_ADAPTER_METHODS_PASSED');
"""
        proc = subprocess.run(
            [str(node_exe), "--input-type=module", "-e", js_script],
            capture_output=True,
            text=True,
            timeout=25,
            check=False,
        )
        assert proc.returncode == 0, f"Node parity failed: stdout={proc.stdout} stderr={proc.stderr}"
        assert "ALL_15_HTTP_ADAPTER_METHODS_PASSED" in proc.stdout
    finally:
        server.should_exit = True
        thread.join(timeout=5)
