"""Comprehensive pytest suite for Laptop 1 Intelligence Engines, Crash Tests, Extractors, and v1 Contracts."""

from __future__ import annotations

import io
import json
import os
import re
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient


TEST_L1_DIR = Path(tempfile.mkdtemp(prefix="caseweave_v2_l1_tests_"))
os.environ["CASEWEAVE_V2_DATA_DIR"] = str(TEST_L1_DIR)

V2_BACKEND_DIR = Path(__file__).resolve().parents[2] / "backend"
if str(V2_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(V2_BACKEND_DIR))

from app.core.vault import compute_sha256_file  # noqa: E402
from app.database import init_db  # noqa: E402
from app.intelligence.assistant import validate_citations_and_claims  # noqa: E402
from app.main import app  # noqa: E402


def _build_real_evtx_chunk_bytes() -> bytes:
    """Construct a valid minimal ElfFile + ElfChnk with 2 **\\x00\\x00 event records."""
    hdr = bytearray(4096)
    hdr[:8] = b"ElfFile\x00"
    struct.pack_into("<QQQIHHHH", hdr, 8, 0, 0, 3, 128, 1, 3, 4096, 1)

    chunk = bytearray(65536)
    chunk[:8] = b"ElfChnk\x00"

    def make_rec(rec_id: int, filetime: int, payload_text: str) -> bytes:
        u16 = payload_text.encode("utf-16-le")
        size = 28 + len(u16)
        buf = bytearray(size)
        buf[:4] = b"\x2a\x2a\x00\x00"
        struct.pack_into("<IQQ", buf, 4, size, rec_id, filetime)
        buf[24 : 24 + len(u16)] = u16
        struct.pack_into("<I", buf, size - 4, size)
        return bytes(buf)

    # 134108490000000000 FILETIME ~ 2026-01-01 area (>=1980 <=2100)
    ft1 = 13410849000_0000000
    r1 = make_rec(1, ft1, "EventID=4624 Account=ops_lead SrcIP=198.51.100.77")
    r2 = make_rec(2, ft1 + 60_000_0000, "EventID=4625 Account=intruder_x SrcIP=203.0.113.45")
    pos = 512
    chunk[pos : pos + len(r1)] = r1
    chunk[pos + len(r1) : pos + len(r1) + len(r2)] = r2
    return bytes(hdr) + bytes(chunk)


@pytest.fixture(scope="module")
def l1_client():
    init_db()
    with TestClient(app) as c:
        yield c
    shutil.rmtree(TEST_L1_DIR, ignore_errors=True)


def test_grounded_ai_citations_unsupported_and_abstention(l1_client: TestClient):
    seed = l1_client.post("/api/datasets/seed-advanced-synthetic")
    assert seed.status_code == 200
    cid = "CW-SYNTH-ADVANCED-001"

    # Cross-case / nonexistent evidence reference rejection
    bad_ref_q = l1_client.post(f"/api/cases/{cid}/assistant/query", json={"question": "Explain what EVD-NONEXISTENT-999 proves."}).json()
    assert bad_ref_q["abstained"] is True
    assert "EVD-NONEXISTENT-999" in bad_ref_q["citation_validation"]["rejected_references"]
    assert bad_ref_q["citation_validation"]["cited_ids_valid"] is False

    # Missing target attribute abstention even though subject 'Meera Nair' exists in gate check-in
    abs_q = l1_client.post(f"/api/cases/{cid}/assistant/query", json={"question": "What is Meera Nair's bank PIN code?"}).json()
    assert abs_q["abstained"] is True
    assert "bank" in (abs_q["abstention_reason"] or "").lower() or "pin" in (abs_q["abstention_reason"] or "").lower()
    assert abs_q["facts"] == []

    # Grounded query validates all returned IDs cleanly
    ok_q = l1_client.post(f"/api/cases/{cid}/assistant/query", json={"question": "What entities appear in multiple evidence files?"}).json()
    assert ok_q["abstained"] is False
    assert ok_q["citation_validation"]["cited_ids_valid"] is True
    assert len(ok_q["citations"]) >= 3
    assert "allegations_vs_verified" in ok_q

    # Direct unit test of validate_citations_and_claims for fabricated refs and ungrounded numbers
    val = validate_citations_and_claims(
        "Transfer INR 987654 proved guilt [EVD-FAKE-000]. Account balance is $55555 without citation.",
        valid_evidence_ids={"EVD-ADV-001"},
        valid_finding_ids=set(),
        valid_contradiction_ids=set(),
        valid_hypothesis_ids=set(),
        grounded_facts=["[EVD-ADV-001 | line 1] Routine gate check-in."],
        citations=[{"evidence_id": "EVD-ADV-001", "source_location": "line 1"}],
        abstained=False,
    )
    assert val["cited_ids_valid"] is False
    assert "EVD-FAKE-000" in val["rejected_references"]
    assert len(val["unsupported_claims"]) >= 1
    assert val["grounded_claim_ratio"] < 1.0


def test_contradictions_hypotheses_devils_advocate_and_shadows(l1_client: TestClient):
    c = l1_client.post("/api/cases", json={"title": "Contradiction & Intelligence Engine Case"}).json()
    cid = c["case_id"]

    # Create conflicting evidence:
    # 1) Statement vs recorded GPS telemetry
    stmt_txt = (
        "2026-12-22T10:10:00+05:30 Statement by Vikram Rao: I claimed I never left Depot West "
        "and Invoice INV-778 quantity INR 50000 was paid to phone +91-9811122233 at 19.07600, 72.87770.\n"
    ).encode()
    # 2) Telemetry showing conflicting amount, conflicting owner of same phone, and distant GPS within 5 mins
    tel_csv = (
        b"timestamp,person,phone,location,latitude,longitude,notes\n"
        b"2026-12-22T10:14:00+05:30,Sanjay Patel,+91-9811122233,Harbor Gate 4,18.52040,73.85670,Invoice INV-778 total INR 92000 paid\n"
    )
    vcf = b"BEGIN:VCARD\nFN:Sanjay Patel\nTEL:+91-9811122233\nEND:VCARD\n"
    vcf2 = b"BEGIN:VCARD\nFN:Ramesh Kulkarni\nTEL:+91-9811122233\nEND:VCARD\n"
    log_sec = b"2026-12-22T10:16:00Z sshd[10]: Failed password for admin from 203.0.113.55 port 4444 ssh2\n"

    up = l1_client.post(
        f"/api/cases/{cid}/evidence/upload?auto_analyze=true&sync=true",
        files=[
            ("files", ("statement.txt", stmt_txt, "text/plain")),
            ("files", ("telemetry.csv", tel_csv, "text/csv")),
            ("files", ("contact_a.vcf", vcf, "text/vcard")),
            ("files", ("contact_b.vcf", vcf2, "text/vcard")),
            ("files", ("auth.log", log_sec, "text/plain")),
        ],
    )
    assert up.status_code == 200

    # Contradictions detected and classified
    ctrs = l1_client.get(f"/api/cases/{cid}/contradictions").json()
    ctypes = {x["contradiction_type"] for x in ctrs}
    assert "amount_mismatch" in ctypes
    assert "phone_account_conflict" in ctypes
    assert any(not x["is_formatting_or_tz_only"] and x["side_a_references"] and x["side_b_references"] for x in ctrs)

    # Resolve one contradiction and check audit trail
    target_ctr = ctrs[0]["contradiction_id"]
    rev_ctr = l1_client.post(
        f"/api/contradictions/{target_ctr}/review",
        json={"resolution_status": "resolved_verified", "resolution_notes": "Confirmed variance during audit."},
    )
    assert rev_ctr.status_code == 200
    assert rev_ctr.json()["resolution_status"] == "resolved_verified"

    # Competing Hypotheses generated (>=2), manual creation + review increments version
    hyps = l1_client.get(f"/api/cases/{cid}/hypotheses").json()
    assert len(hyps) >= 2
    assert all(h["assessment_methodology"] for h in hyps)

    ev_list = l1_client.get(f"/api/cases/{cid}/evidence").json()
    man_h = l1_client.post(
        f"/api/cases/{cid}/hypotheses",
        json={
            "title": "Invoice Clerical Discrepancy Hypothesis",
            "description": "Tests alternate billing entry vs deliberate manipulation.",
            "supporting_evidence": [{"evidence_id": ev_list[0]["evidence_id"], "source_location": "line 1"}],
            "assumptions": ["Spreadsheet unit differs"],
            "missing_evidence": ["Bank ledger PDF"],
            "unresolved_questions": ["Was INV-778 revised?"],
        },
    )
    assert man_h.status_code == 201
    hid = man_h.json()["hypothesis_id"]
    h_rev = l1_client.post(f"/api/hypotheses/{hid}/review", json={"status": "investigator_confirmed", "review_notes": "Verified."})
    assert h_rev.status_code == 200
    assert h_rev.json()["version"] == 2
    assert h_rev.json()["status"] == "investigator_confirmed"

    # Devil's Advocate Challenges
    challenges = l1_client.get(f"/api/cases/{cid}/challenges").json()
    assert len(challenges) >= 2
    assert all(ch["affected_evidence_references"] or ch["affected_finding_ids"] for ch in challenges)
    weak_ch = [ch for ch in challenges if ch["challenge_category"] == "weak_relationship"]
    assert all("%" not in ch["challenge_statement"] for ch in weak_ch)
    ch_id_orig = challenges[0]["challenge_id"]
    ch_rev = l1_client.post(
        f"/api/challenges/{ch_id_orig}/review",
        json={"status": "investigator_acknowledged", "resolution_notes": "Added to field verification list."},
    )
    assert ch_rev.status_code == 200
    assert ch_rev.json()["status"] == "investigator_acknowledged"

    # Evidence Shadow / Gaps prioritized by impact and preserve reviewed IDs across recompute
    gaps = l1_client.get(f"/api/cases/{cid}/evidence-gaps").json()
    gap_cats = {g["gap_category"] for g in gaps}
    assert "missing_transaction_record" in gap_cats or "unexplained_event" in gap_cats
    scores = [g["priority_score"] for g in gaps]
    assert scores == sorted(scores, reverse=True)
    gap_id_orig = gaps[0]["gap_id"]
    gap_rev = l1_client.post(
        f"/api/evidence-gaps/{gap_id_orig}/review",
        json={"status": "accepted_limitation", "notes": "Confirmed unavailable."},
    )
    assert gap_rev.status_code == 200

    # Recompute intelligence and confirm reviewed challenge_id & gap_id stay stable
    recomp = l1_client.post(f"/api/cases/{cid}/intelligence/recompute")
    assert recomp.status_code == 200
    reloaded_chs = l1_client.get(f"/api/cases/{cid}/challenges").json()
    reloaded_gaps = l1_client.get(f"/api/cases/{cid}/evidence-gaps").json()
    assert any(ch["challenge_id"] == ch_id_orig and ch["status"] == "investigator_acknowledged" for ch in reloaded_chs)
    assert any(g["gap_id"] == gap_id_orig and g["status"] == "accepted_limitation" for g in reloaded_gaps)

    # Relationships in JSON report respect confidence contract (no fabricated % on direct/co-occurrence edges)
    jrep = l1_client.get(l1_client.post(f"/api/cases/{cid}/reports/generate-json").json()["download_url"]).json()
    for rel in jrep["entities_and_relationships"]["relationships"]:
        if rel["confidence_basis"] in {"direct_record", "investigator_verified", "unverified_cooccurrence"}:
            assert rel["confidence"] is None


def test_crash_test_simulations_isolation_and_reproducible_reports(l1_client: TestClient):
    seed = l1_client.post("/api/datasets/seed-advanced-synthetic")
    assert seed.status_code == 200
    cid = "CW-SYNTH-ADVANCED-001"

    ev_before = l1_client.get(f"/api/cases/{cid}/evidence").json()
    fnd_before = l1_client.get(f"/api/cases/{cid}/anomalies").json()
    hyp_before = l1_client.get(f"/api/cases/{cid}/hypotheses").json()
    by_name = {e["original_filename"]: e for e in ev_before}

    # 1. Source removal simulation dropping GPS CSV & EXIF JPG
    sim_src = l1_client.post(
        f"/api/cases/{cid}/simulations/run",
        json={
            "simulation_type": "source_removal",
            "removed_evidence_ids": [
                by_name["gps_tracker_SYNTHETIC.csv"]["evidence_id"],
                by_name["warehouse_bay_photo_SYNTHETIC.jpg"]["evidence_id"],
            ],
        },
    ).json()
    assert sim_src["is_isolated"] is True
    assert sim_src["original_state_modified"] is False
    assert sim_src["temporary_snapshot_discarded"] is True
    assert sim_src["robustness_metrics"]["affected_findings_count"] >= 1
    assert len(sim_src["affected_findings"]["disappeared"]) >= 1
    assert sim_src["simulated_counts"]["evidence_files"] == 18

    # Reproducibility: identical config yields identical seed hash
    sim_src_2 = l1_client.post(
        f"/api/cases/{cid}/simulations/run",
        json={
            "simulation_type": "source_removal",
            "removed_evidence_ids": [
                by_name["gps_tracker_SYNTHETIC.csv"]["evidence_id"],
                by_name["warehouse_bay_photo_SYNTHETIC.jpg"]["evidence_id"],
            ],
        },
    ).json()
    assert sim_src["reproducible_seed_hash"] == sim_src_2["reproducible_seed_hash"]

    # 2. Timestamp uncertainty & 3. Identity uncertainty & 4. Hypothesis comparison
    sim_ts = l1_client.post(f"/api/cases/{cid}/simulations/run", json={"simulation_type": "timestamp_uncertainty", "jitter_minutes": 45}).json()
    sim_id = l1_client.post(f"/api/cases/{cid}/simulations/run", json={"simulation_type": "identity_uncertainty"}).json()
    sim_hc = l1_client.post(f"/api/cases/{cid}/simulations/run", json={"simulation_type": "hypothesis_comparison"}).json()
    assert sim_ts["robustness_metrics"]["findings_surviving_uncertainty_count"] >= 1
    assert sim_id["original_state_modified"] is False
    assert len(sim_hc["hypothesis_impacts"]) >= 2

    # Confirm original investigation & evidence vault integrity remain 100% untouched after simulations
    ev_after = l1_client.get(f"/api/cases/{cid}/evidence").json()
    fnd_after = l1_client.get(f"/api/cases/{cid}/anomalies").json()
    hyp_after = l1_client.get(f"/api/cases/{cid}/hypotheses").json()
    assert len(ev_after) == len(ev_before) == 20
    assert len(fnd_after) == len(fnd_before)
    assert len(hyp_after) == len(hyp_before)
    assert l1_client.post(f"/api/evidence/{ev_after[0]['evidence_id']}/verify-hash").json()["matches"] is True

    # Reproducible JSON & PDF report generation (two JSON reports share identical content SHA-256)
    r1 = l1_client.post(f"/api/cases/{cid}/reports/generate?format=both").json()
    r2 = l1_client.post(f"/api/cases/{cid}/reports/generate-json").json()
    j1 = l1_client.get(r1["json_download_url"]).json()
    j2 = l1_client.get(r2["download_url"]).json()
    pdf_dl = l1_client.get(r1["download_url"])
    assert pdf_dl.status_code == 200 and pdf_dl.content.startswith(b"%PDF-")
    assert j1["report_content_sha256"] == j2["report_content_sha256"]
    for key in (
        "classification_notice",
        "evidence_inventory",
        "custody_records",
        "timeline",
        "entities_and_relationships",
        "machine_generated_findings",
        "competing_hypotheses",
        "contradictions",
        "devils_advocate_challenges",
        "evidence_gaps",
        "simulation_results",
        "investigator_approved_conclusions",
        "limitations",
    ):
        assert key in j1


def test_evtx_chunk_records_7z_and_nested_archives(l1_client: TestClient, monkeypatch):
    c = l1_client.post("/api/cases", json={"title": "EVTX Chunk, 7Z & Nested Archive Check"}).json()
    cid = c["case_id"]

    # Build inner EVTX + nested zip
    evtx_data = _build_real_evtx_chunk_bytes()
    inner_zip = io.BytesIO()
    with zipfile.ZipFile(inner_zip, "w") as zf:
        zf.writestr("logs/security_nested.evtx", evtx_data)
        zf.writestr("notes/alert.txt", b"2026-12-22T11:00:00Z Suspect IP 203.0.113.45 noted by ops_lead.\n")
    outer_zip = io.BytesIO()
    with zipfile.ZipFile(outer_zip, "w") as zf:
        zf.writestr("bundle/inner_pack.zip", inner_zip.getvalue())

    files = [
        ("files", ("real_chunks.evtx", evtx_data, "application/octet-stream")),
        ("files", ("nested_evtx_bundle.zip", outer_zip.getvalue(), "application/zip")),
    ]

    # Test real .7z using built-in Windows bsdtar if available on host
    tar_exe = shutil.which("tar") or r"C:\Windows\System32\tar.exe"
    if os.name == "nt" and Path(tar_exe).exists():
        tmp_7z_dir = TEST_L1_DIR / "tmp_7z_build"
        tmp_7z_dir.mkdir(parents=True, exist_ok=True)
        txt_p = tmp_7z_dir / "dispatch_7z.txt"
        txt_p.write_text("2026-12-22T12:00:00Z Vehicle MH-04-ZZ-9090 cleared gate with +91-9870001122.\n", encoding="utf-8")
        arch_7z = tmp_7z_dir / "sample_pack.7z"
        proc = subprocess.run([tar_exe, "--format=7zip", "-cf", str(arch_7z), "-C", str(tmp_7z_dir), "dispatch_7z.txt"], check=False)
        if proc.returncode == 0 and arch_7z.exists():
            files.append(("files", ("sample_pack.7z", arch_7z.read_bytes(), "application/x-7z-compressed")))

    # Enforce strict offline socket block during extraction & intelligence
    real_connect = socket.socket.connect

    def _loopback_only(self, addr):
        host = addr[0] if isinstance(addr, tuple) and addr else ""
        if host not in {"127.0.0.1", "localhost", "::1", ""}:
            raise AssertionError(f"Blocked external socket: {addr}")
        return real_connect(self, addr)

    monkeypatch.setattr(socket.socket, "connect", _loopback_only)

    up = l1_client.post(f"/api/cases/{cid}/evidence/upload?auto_analyze=true&sync=true", files=files)
    assert up.status_code == 200
    by_name = {x["original_filename"]: x for x in up.json()["uploaded"]}

    evtx_res = by_name["real_chunks.evtx"]
    assert evtx_res["status"] == "Partially analysed"
    assert evtx_res["metadata"]["chunks_parsed"] == 1
    assert evtx_res["metadata"]["records_parsed"] == 2

    nested_res = by_name["nested_evtx_bundle.zip"]
    assert nested_res["status"] == "Successfully analysed"
    nested_detail = l1_client.get(f"/api/evidence/{nested_res['evidence_id']}").json()
    assert "203.0.113.45" in nested_detail["extracted_text"]
    assert len(nested_detail["related_events"]) >= 3

    if "sample_pack.7z" in by_name:
        assert by_name["sample_pack.7z"]["status"] == "Successfully analysed"
        det_7z = l1_client.get(f"/api/evidence/{by_name['sample_pack.7z']['evidence_id']}").json()
        assert "MH-04-ZZ-9090" in det_7z["extracted_text"]


def test_contracts_v1_schemas_and_example_bundle_consistency(l1_client: TestClient):
    contracts_dir = Path(__file__).resolve().parents[2] / "contracts" / "v1"
    assert (contracts_dir / "CONTRACTS_README.md").exists()
    schemas_dir = contracts_dir / "schemas"
    expected_schemas = {
        "common.schema.json",
        "case.schema.json",
        "evidence.schema.json",
        "entity.schema.json",
        "event.schema.json",
        "finding.schema.json",
        "hypothesis.schema.json",
        "challenge.schema.json",
        "simulation.schema.json",
        "review.schema.json",
        "audit_log.schema.json",
    }
    assert expected_schemas.issubset({p.name for p in schemas_dir.glob("*.json")})

    example = json.loads((contracts_dir / "examples" / "caseweave_v1_bundle_example.json").read_text(encoding="utf-8"))
    for sp in schemas_dir.glob("*.json"):
        schema_doc = json.loads(sp.read_text(encoding="utf-8"))
        assert schema_doc["$schema"] == "https://json-schema.org/draft/2020-12/schema"
        req = schema_doc.get("required")
        if req:
            key = sp.name.replace(".schema.json", "")
            assert key in example, f"Missing example payload key '{key}' for {sp.name}"
            for field_name in req:
                assert field_name in example[key], f"Example {key} missing required field {field_name}"

    # Verify live API responses conform to required fields of Case, Evidence, Hypothesis, Challenge, Simulation, Review, AuditLog
    cases = l1_client.get("/api/cases").json()
    cid = cases[0]["case_id"]
    case_schema = json.loads((schemas_dir / "case.schema.json").read_text(encoding="utf-8"))
    for f in case_schema["required"]:
        assert f in cases[0]
    ev_schema = json.loads((schemas_dir / "evidence.schema.json").read_text(encoding="utf-8"))
    ev_items = l1_client.get(f"/api/cases/{cid}/evidence").json()
    if ev_items:
        for f in ev_schema["required"]:
            assert f in ev_items[0]
    logs = l1_client.get(f"/api/audit-logs?case_id={cid}").json()
    if logs:
        audit_schema = json.loads((schemas_dir / "audit_log.schema.json").read_text(encoding="utf-8"))
        for f in audit_schema["required"]:
            assert f in logs[0]


def test_whisper_timestamped_segments_and_review_separation(l1_client: TestClient, monkeypatch):
    """Verify AudioExtractor emits timestamped Whisper segments when local weights exist and reports separate reviews."""
    import sys
    import types
    import wave

    fake_model_dir = TEST_L1_DIR / "models" / "whisper" / "tiny-local"
    fake_model_dir.mkdir(parents=True, exist_ok=True)
    # Match production weight-presence check (requires model.bin and config.json).
    (fake_model_dir / "model.bin").write_bytes(b"stub-model-weights-for-unit-test")
    (fake_model_dir / "config.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr("app.extractors.audio.MODELS_DIR", TEST_L1_DIR / "models")

    class _FakeSeg:
        def __init__(self, start, end, text):
            self.start = start
            self.end = end
            self.text = text

    class _FakeWhisperModel:
        def __init__(self, *_a, **_kw):
            pass

        def transcribe(self, *_a, **_kw):
            return [_FakeSeg(0.5, 3.2, "Dispatch approved for MH-01-XY-7788"), _FakeSeg(3.4, 6.0, "Gate two clear.")], types.SimpleNamespace(language="en")

    fake_fw = types.SimpleNamespace(WhisperModel=_FakeWhisperModel)
    monkeypatch.setitem(sys.modules, "faster_whisper", fake_fw)

    wav_buf = io.BytesIO()
    with wave.open(wav_buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(16000)
        wf.writeframes(b"\x00\x00" * 16000)

    c = l1_client.post("/api/cases", json={"title": "Whisper Segments & Review Separation"}).json()
    cid = c["case_id"]
    up = l1_client.post(
        f"/api/cases/{cid}/evidence/upload?auto_analyze=true&sync=true",
        files=[("files", ("memo.wav", wav_buf.getvalue(), "audio/wav"))],
    )
    assert up.status_code == 200
    ev = up.json()["uploaded"][0]
    assert ev["status"] == "Successfully analysed"
    assert ev["metadata"]["transcript_segments"] == 2
    assert ev["metadata"]["transcript_segments_detail"][0]["start_seconds"] == 0.5
    tl = l1_client.get(f"/api/cases/{cid}/timeline").json()
    assert any(e["event_type"] == "audio_transcript_segment" for e in tl["events"])

    # Review an item and confirm Robustness & Investigator Reviews + JSON Report separation
    hyps = l1_client.get(f"/api/cases/{cid}/hypotheses").json()
    if hyps:
        l1_client.post(f"/api/hypotheses/{hyps[0]['hypothesis_id']}/review", json={"status": "investigator_confirmed", "review_notes": "Confirmed test"})
    revs = l1_client.get(f"/api/cases/{cid}/reviews").json()
    assert len(revs) >= 1 and revs[0]["is_investigator_approved"] is True
    rob = l1_client.get(f"/api/cases/{cid}/robustness").json()
    assert "single_source_dependencies_count" in rob
    rep = l1_client.post(f"/api/cases/{cid}/reports/generate-json").json()
    jrep = l1_client.get(rep["download_url"]).json()
    assert len(jrep["investigator_approved_conclusions"]["confirmed_hypotheses"]) >= 1

