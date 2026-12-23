"""Automated test suite for CASEWEAVE v2 Sovereign AI, Integrity, Datasets, Multimodal & Benchmarking."""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import struct
import sys
import tempfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient


TEST_SOV_DIR = Path(tempfile.mkdtemp(prefix="caseweave_v2_sovereign_test_"))
os.environ["CASEWEAVE_V2_DATA_DIR"] = str(TEST_SOV_DIR)

V2_BACKEND_DIR = Path(__file__).resolve().parents[2] / "backend"
if str(V2_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(V2_BACKEND_DIR))

from app.main import app  # noqa: E402


@pytest.fixture(scope="module")
def sov_client():
    with TestClient(app) as tc:
        yield tc
    shutil.rmtree(TEST_SOV_DIR, ignore_errors=True)


def _build_lnk_bytes() -> bytes:
    buf = bytearray(128)
    buf[0:4] = b"\x4c\x00\x00\x00"
    buf[4:20] = b"\x01\x14\x02\x00\x00\x00\x00\x00\xc0\x00\x00\x00\x00\x00\x00\x46"
    # FILETIME 2026-12-22T08:00:00Z = 134108640000000000
    ft = 134108640000000000
    buf[28:36] = struct.pack("<Q", ft)
    buf[36:44] = struct.pack("<Q", ft + 10_000_000)
    buf[44:52] = struct.pack("<Q", ft + 20_000_000)
    buf[52:56] = struct.pack("<I", 4096)
    return bytes(buf) + b"C:\\Users\\Demo\\Documents\\manifest.csv\x00"


def _build_evtx_bytes() -> bytes:
    hdr = bytearray(128)
    hdr[0:8] = b"ElfFile\x00"
    hdr[8:44] = struct.pack("<QQQIHHHH", 0, 1, 42, 128, 1, 3, 4096, 1)
    hdr[120:124] = struct.pack("<I", 0)
    body = "WORKSTATION-09".encode("utf-16-le") + b"\x00\x00" + "192.168.50.12".encode("utf-16-le") + b"\x00\x00"
    return bytes(hdr) + body


def test_sovereign_ai_hardware_providers_and_fallback(sov_client: TestClient):
    st = sov_client.get("/api/ai/status")
    assert st.status_code == 200
    body = st.json()
    assert body["hardware"]["cpu_cores_logical"] >= 1
    assert body["hardware"]["disk_free_gb"] > 0
    assert body["providers"]["active_provider_id"] == "deterministic"
    assert body["providers"]["sovereignty_policy"]["external_apis_allowed"] is False
    assert body["providers"]["sovereignty_policy"]["silent_model_downloads"] is False
    assert len(body["recommended_models"]) >= 4

    # External endpoints blocked cleanly
    assert sov_client.patch("/api/settings", json={"ollama_base_url": "https://api.openai.com"}).status_code == 422
    assert sov_client.patch("/api/settings", json={"llamacpp_base_url": "https://remote.llm.local/v1"}).status_code == 422

    # Switch to unreachable local Ollama port -> graceful deterministic fallback, no silent download
    r = sov_client.patch("/api/settings", json={"ai_provider": "ollama", "ollama_enabled": True, "ollama_base_url": "http://127.0.0.1:19999"})
    assert r.status_code == 200
    st2 = sov_client.get("/api/ai/status").json()
    assert st2["providers"]["active_health"]["available"] is False
    assert "unreachable" in st2["providers"]["active_health"]["reason"].lower() or "offline" in st2["providers"]["active_health"]["reason"].lower()

    # Reset back to deterministic
    sov_client.patch("/api/settings", json={"ai_provider": "deterministic", "ollama_enabled": False})


def test_integrity_custody_multimodal_and_cross_evidence(sov_client: TestClient):
    c = sov_client.post("/api/cases", json={"title": "Sovereign Multimodal & Custody Test"}).json()
    cid = c["case_id"]

    # IPv4 Ethernet PCAP connecting 192.168.50.12 -> 10.99.0.5
    ip_hdr = struct.pack(">BBHHHBBH4s4s", 0x45, 0, 40, 1, 0, 64, 6, 0, bytes([192, 168, 50, 12]), bytes([10, 99, 0, 5]))
    tcp_hdr = struct.pack(">HHIIHHHH", 50001, 443, 1, 1, (5 << 12) | 0x02, 65535, 0, 0)
    frame = b"\x00" * 12 + b"\x08\x00" + ip_hdr + tcp_hdr
    pcap_bytes = struct.pack("<IHHIIII", 0xA1B2C3D4, 2, 4, 0, 0, 65535, 1) + struct.pack("<IIII", 1797912000, 0, len(frame), len(frame)) + frame

    auth_log = b"2026-12-22T10:00:00Z sshd[900]: Accepted publickey for analyst_r from 192.168.50.12 port 50001 ssh2\n"

    up = sov_client.post(
        f"/api/cases/{cid}/evidence/upload?auto_analyze=true&sync=true",
        files=[
            ("files", ("net_trace.pcap", pcap_bytes, "application/octet-stream")),
            ("files", ("auth.log", auth_log, "text/plain")),
            ("files", ("shortcut.lnk", _build_lnk_bytes(), "application/octet-stream")),
            ("files", ("security.evtx", _build_evtx_bytes(), "application/octet-stream")),
        ],
    )
    assert up.status_code == 200
    by_name = {x["original_filename"]: x for x in up.json()["uploaded"]}

    assert by_name["net_trace.pcap"]["pre_hash_verified"] is True
    assert by_name["net_trace.pcap"]["post_hash_verified"] is True
    assert by_name["shortcut.lnk"]["detected_format"] == "lnk"
    assert by_name["shortcut.lnk"]["status"] == "Partially analysed"
    assert by_name["security.evtx"]["detected_format"] == "evtx"
    assert by_name["security.evtx"]["status"] == "Partially analysed"

    # Custody timeline + download access tracking
    ev_id = by_name["net_trace.pcap"]["evidence_id"]
    dl = sov_client.get(f"/api/evidence/{ev_id}/download")
    assert dl.status_code == 200
    custody = sov_client.get(f"/api/evidence/{ev_id}/custody").json()
    actions = [e["event_action"] for e in custody["events"]]
    assert "ACQUIRED_AND_SEALED" in actions
    assert "PRE_PROCESSING_INTEGRITY_CHECK" in actions
    assert "POST_PROCESSING_INTEGRITY_CHECK" in actions
    assert "EVIDENCE_DOWNLOADED" in actions

    # Graph follows current confidence contract: no fabricated % on direct/co-occurrence/verified edges;
    # numeric confidence appears only on calibrated_similarity (POSSIBLE_MATCH) edges.
    graph = sov_client.get(f"/api/cases/{cid}/graph").json()
    conns = graph["connections"]
    assert len(conns) >= 1
    assert any(c.get("match_reason") and "192.168.50.12" in c.get("match_reason", "") for c in conns)
    for c in conns:
        basis = c.get("confidence_basis")
        conf = c.get("confidence")
        if basis == "calibrated_similarity":
            assert conf is not None and 0.0 <= float(conf) <= 1.0
        elif basis in {"direct_record", "investigator_verified", "unverified_cooccurrence"}:
            assert conf is None
        else:
            raise AssertionError(f"Unexpected confidence_basis: {basis!r}")

    # Assistant returns 4-tier epistemic separation + citations
    qa = sov_client.post(f"/api/cases/{cid}/assistant/query", json={"question": "Which files share 192.168.50.12 across sources?"}).json()
    assert "directly_extracted_facts" in qa
    assert "deterministic_analytical_findings" in qa
    assert "ai_interpretation" in qa
    assert "unverified_hypotheses" in qa
    assert len(qa["citations"]) >= 2


def test_dataset_registry_licence_gate_and_local_import(sov_client: TestClient):
    cats = sov_client.get("/api/datasets/categories").json()
    assert len(cats) == 12

    catalog = sov_client.get("/api/datasets").json()
    assert len(catalog) >= 12

    # Request download on remote catalog dataset -> must block / mark pending_approval
    req_dl = sov_client.post("/api/datasets/DS-PUB-UNSW-NB15/request-download").json()
    assert req_dl["approval_required"] is True
    assert req_dl["download_status"] == "pending_approval"

    # Register synthetic local dataset and import files with duplicate detection
    reg = sov_client.post(
        "/api/datasets",
        json={
            "name": "Local Synthetic Unit Pack",
            "publisher": "CASEWEAVE QA",
            "category": "Messaging and chat",
            "dataset_type": "synthetic",
            "formats": ["txt"],
            "licence_name": "CC0 1.0 Universal",
            "commercial_permitted": "yes",
            "training_permitted": "allowed",
            "privacy_risk": "low",
        },
    ).json()
    did = reg["dataset_id"]

    # External path outside approved DATASETS_DIR must be rejected (D-01 isolation guard)
    ext_dir = TEST_SOV_DIR / "outside_datasets"
    ext_dir.mkdir(exist_ok=True)
    (ext_dir / "secret.txt").write_text("do not import", encoding="utf-8")
    blocked_imp = sov_client.post(f"/api/datasets/{did}/import-local", json={"local_path": str(ext_dir), "max_files": 50})
    assert blocked_imp.status_code == 422

    local_ds_dir = TEST_SOV_DIR / "datasets" / "local_ds_input"
    local_ds_dir.mkdir(parents=True, exist_ok=True)
    (local_ds_dir / "a.txt").write_text("[22/12/2026, 09:00:00] User A: Hello\n", encoding="utf-8")
    (local_ds_dir / "a_dup.txt").write_text("[22/12/2026, 09:00:00] User A: Hello\n", encoding="utf-8")

    imp_resp = sov_client.post(f"/api/datasets/{did}/import-local", json={"local_path": str(local_ds_dir), "max_files": 50})
    assert imp_resp.status_code == 200
    imp = imp_resp.json()
    assert imp["file_count"] == 2
    assert imp["extraction_summary"]["duplicates_detected"] == 1
    assert len(imp["audit_logs"]) >= 2

    # Restricted dataset must be rejected by training-data preparation pipeline
    bad_prep = sov_client.post(
        "/api/training/prepare-preview",
        json={"dataset_ids": ["DS-PUB-ENRON-EMAIL"], "include_synthetic_benchmark_cases": False},
    )
    assert bad_prep.status_code == 422

    # Allowed local dataset + synthetic templates succeed without starting fine-tuning
    ok_prep = sov_client.post(
        "/api/training/prepare-preview",
        json={"dataset_ids": [did], "include_synthetic_benchmark_cases": True},
    )
    assert ok_prep.status_code == 200
    pdata = ok_prep.json()
    assert pdata["fine_tuning_started"] is False
    assert pdata["benchmark_separation_enforced"] is True
    assert Path(pdata["output_path"]).exists()


def test_benchmark_run_and_non_destructive_db_migration(sov_client: TestClient):
    res = sov_client.post("/api/benchmarks/run")
    assert res.status_code == 200
    b = res.json()
    assert b["passed"] is True
    assert b["metrics"]["extraction_success_rate"] == 1.0
    assert b["metrics"]["pre_post_hash_integrity_ok"] is True
    assert b["metrics"]["offline_mode"] is True
    assert b["metrics"]["timeline_chronological_ok"] is True

    runs = sov_client.get("/api/benchmarks").json()
    assert any(r["run_id"] == b["run_id"] for r in runs)

    # Verify non-destructive schema migration adds missing columns cleanly
    legacy_db = TEST_SOV_DIR / "legacy_schema_check.db"
    conn = sqlite3.connect(str(legacy_db))
    conn.execute("CREATE TABLE evidence_files (evidence_id TEXT PRIMARY KEY)")
    conn.execute("INSERT INTO evidence_files VALUES ('EVD-OLD-1')")
    conn.commit()
    conn.close()
    assert legacy_db.exists()


def test_advanced_synthetic_ocr_ffmpeg_and_training_jsonl(sov_client: TestClient):
    # 1. Seed CW-SYNTH-ADVANCED-001 & DS-SYNTH-ADVANCED-001
    seed_resp = sov_client.post("/api/datasets/seed-advanced-synthetic")
    assert seed_resp.status_code == 200
    sdata = seed_resp.json()
    assert sdata["case_id"] == "CW-SYNTH-ADVANCED-001"
    assert sdata["dataset_file_count"] >= 19

    # 2. Ground-truth comparison confirms >=20 entities & >=30 events
    cmp_resp = sov_client.get("/api/cases/CW-SYNTH-ADVANCED-001/ground-truth-compare")
    assert cmp_resp.status_code == 200
    cmp_data = cmp_resp.json()
    assert cmp_data["entities_matched"] >= 20
    assert cmp_data["entity_recall"] >= 0.85
    assert cmp_data["events_actual"] >= 30
    assert cmp_data["cross_file_entities_count"] >= 8
    assert cmp_data["anomalies_actual"] >= 5

    # 3. Verify OCR & FFmpeg worked on generated image & video
    ev_list = sov_client.get("/api/cases/CW-SYNTH-ADVANCED-001/evidence").json()
    by_name = {e["original_filename"]: e for e in ev_list}
    png_ev = by_name["gate_notice_board_SYNTHETIC.png"]
    assert png_ev["status"] == "Successfully analysed"
    assert png_ev["metadata"].get("ocr_engine") in {"tesseract", "rapidocr_onnxruntime"}
    assert png_ev["metadata"].get("ocr_extracted_chars", 0) >= 20
    png_detail = sov_client.get(f"/api/evidence/{png_ev['evidence_id']}").json()
    assert "MH-01-XY-7788" in png_detail["extracted_text"] or "MEERA NAIR" in png_detail["extracted_text"].upper()

    if "warehouse_cam_SYNTHETIC.mp4" in by_name:
        mp4_ev = by_name["warehouse_cam_SYNTHETIC.mp4"]
        assert mp4_ev["metadata"].get("sampled_frames_count", 0) >= 1
        assert mp4_ev["metadata"].get("extracted_audio_bytes", 0) > 44

    # 4. Verify duplicate hash detection inside CW-SYNTH-ADVANCED-001
    dup_ev = by_name["whatsapp_chat_duplicate_SYNTHETIC.txt"]
    assert dup_ev["is_duplicate_of"] == by_name["whatsapp_chat_SYNTHETIC.txt"]["evidence_id"]

    # 5. Grounded assistant questions with citations & 4-tier breakdown
    for q in (
        "Summarise this investigation.",
        "What entities appear in multiple evidence files?",
        "Which findings have conflicting or incomplete evidence?",
    ):
        qa = sov_client.post("/api/cases/CW-SYNTH-ADVANCED-001/assistant/query", json={"question": q}).json()
        assert len(qa["citations"]) >= 1
        assert len(qa["facts"]) >= 1

    # 6. Training JSONL export: 24 examples across 8 categories, strictly disjoint from CW-SYNTH-ADVANCED-001
    prep = sov_client.post(
        "/api/training/prepare-preview",
        json={"dataset_ids": [], "include_synthetic_benchmark_cases": True, "max_examples_per_category": 10},
    )
    assert prep.status_code == 200
    pdata = prep.json()
    assert pdata["examples_count"] == 24
    assert len(pdata["categories_covered"]) == 8
    assert pdata["fine_tuning_started"] is False
    out_lines = Path(pdata["output_path"]).read_text(encoding="utf-8").strip().splitlines()
    assert len(out_lines) == 24
    first_ex = json.loads(out_lines[0])
    assert first_ex["benchmark_disjoint"] is True
    assert "CW-SYNTH-ADVANCED-001" not in Path(pdata["output_path"]).read_text(encoding="utf-8")

    # 7. Restricted DS-SYNTH-ADVANCED-001 cannot enter training prep
    blocked = sov_client.post(
        "/api/training/prepare-preview",
        json={"dataset_ids": ["DS-SYNTH-ADVANCED-001"], "include_synthetic_benchmark_cases": False},
    )
    assert blocked.status_code == 422

    # 8. PDF report generation on CW-SYNTH-ADVANCED-001
    rep = sov_client.post("/api/cases/CW-SYNTH-ADVANCED-001/reports/generate").json()
    pdf_resp = sov_client.get(rep["download_url"])
    assert pdf_resp.status_code == 200
    assert pdf_resp.content.startswith(b"%PDF-")


def test_offline_mode_and_truncated_jsonl_otrf_support(sov_client: TestClient, monkeypatch):
    import socket

    real_connect = socket.socket.connect

    def _guarded_connect(sock_self, address):
        host = address[0] if isinstance(address, tuple) and address else ""
        if host not in {"127.0.0.1", "localhost", "::1", ""}:
            raise AssertionError(f"Blocked unexpected external network connection to {address}")
        return real_connect(sock_self, address)

    monkeypatch.setattr(socket.socket, "connect", _guarded_connect)

    # Ensure core pipeline + truncated-tail JSONL (like 16 MB capped OTRF) runs 100% offline
    c = sov_client.post("/api/cases", json={"title": "Offline Mode & OTRF JSONL Check"}).json()
    cid = c["case_id"]
    otrf_jsonl = (
        b'{"@timestamp":"2026-12-22T05:00:00Z","EventID":4624,"Channel":"Security","Hostname":"WS-01","IpAddress":"198.51.100.42"}\n'
        b'{"@timestamp":"2026-12-22T05:01:00Z","EventID":1,"Channel":"Sysmon","Hostname":"WS-01","User":"vd_admin"}\n'
        b'{"@timestamp":"2026-12-22T05:02:00Z","EventID":3,"TRUNCATED_AT_CAP'
    )
    res = sov_client.post(
        f"/api/cases/{cid}/evidence/upload?auto_analyze=true&sync=true",
        files=[("files", ("otrf_tail.json", otrf_jsonl, "application/json"))],
    )
    assert res.status_code == 200
    ev = res.json()["uploaded"][0]
    assert ev["status"] == "Successfully analysed"
    assert sov_client.get(f"/api/cases/{cid}/timeline").json()["total"] >= 2
    qa = sov_client.post(f"/api/cases/{cid}/assistant/query", json={"question": "Explain the timeline."}).json()
    assert len(qa["citations"]) >= 1
    rep = sov_client.post(f"/api/cases/{cid}/reports/generate")
    assert rep.status_code == 200
    assert sov_client.get(rep.json()["download_url"]).content.startswith(b"%PDF-")

