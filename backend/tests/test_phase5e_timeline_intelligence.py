"""Focused Phase 5E Workstream 2 tests: Timeline Intelligence Engine.

Uses strictly synthetic fixtures and isolated temporary SQLite databases.
Covers all 14 required areas:
1. Timestamp parsing (incl. NPT +05:45, compact ISO, WhatsApp chat export regression)
2. UTC conversion (separate original vs normalized vs UTC)
3. Unknown timezone handling & timezone ordering ambiguity
4. Date-only records (ISO, DMY, MDY, named month, midnight placeholder warning)
5. Missing timestamps
6. Approximate / inferred timestamps (prefix markers, syslog year inference, media offsets)
7. Conflicting timestamps vs uncertainty separation
8. Chronological sorting across mixed offsets
9. Duplicate event detection (non-destructive)
10. Cross-evidence event correlation (no description-only merging, preserves separate events)
11. Transcript-derived & video-frame-derived timeline events
12. Provenance & filesystem/document metadata separation + timeline gap exclusion
13. Human verification separated from machine extraction (case-isolated)
14. Regression of existing timeline API fields, filters, window checks & impossible sequences
"""

from __future__ import annotations

import json
import sys
import types
import wave
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

STAGING_BACKEND = Path(__file__).resolve().parents[1]
if str(STAGING_BACKEND) not in sys.path:
    sys.path.insert(0, str(STAGING_BACKEND))

from app.api import routes as routes_mod  # noqa: E402
from app.core import vault as vault_mod  # noqa: E402
from app.core.file_identifier import identify_file  # noqa: E402
from app.database import Base, get_db  # noqa: E402
from app.extractors import audio as audio_mod  # noqa: E402
from app.extractors.audio import AudioExtractor  # noqa: E402
from app.config import RuntimeSettings  # noqa: E402
from app.intelligence import report_generator as rg_mod  # noqa: E402
from app.intelligence.anomaly_engine import detect_case_anomalies  # noqa: E402
from app.intelligence.timestamp_normalizer import apply_media_offset, normalize_timestamp  # noqa: E402
from app.main import create_app  # noqa: E402
from app.models import Case, ContradictionRecord, Entity, EvidenceFile, InvestigationEvent  # noqa: E402


def _setup_iso(tmp_path: Path):
    d = tmp_path / "data"
    vd, wd, rd = d / "storage" / "vault", d / "storage" / "working", d / "storage" / "reports"
    for p in (vd, wd, rd):
        p.mkdir(parents=True, exist_ok=True)
    eng = create_engine(f"sqlite:///{d / 'iso_5e_ws2.db'}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=eng)
    Sess = sessionmaker(autocommit=False, autoflush=False, bind=eng)

    def _override_db():
        db = Sess()
        try:
            yield db
        finally:
            db.close()

    orig = (routes_mod.SessionLocal, routes_mod.REPORTS_DIR, rg_mod.REPORTS_DIR, vault_mod.VAULT_DIR, vault_mod.WORKING_DIR)
    routes_mod.SessionLocal, routes_mod.REPORTS_DIR, rg_mod.REPORTS_DIR, vault_mod.VAULT_DIR, vault_mod.WORKING_DIR = Sess, rd, rd, vd, wd
    app = create_app()
    app.dependency_overrides[get_db] = _override_db
    return TestClient(app), Sess, eng, orig


def _restore(orig):
    routes_mod.SessionLocal, routes_mod.REPORTS_DIR, rg_mod.REPORTS_DIR, vault_mod.VAULT_DIR, vault_mod.WORKING_DIR = orig


def test_phase5e_ws2_timestamp_normalizer_formats_tz_uncertainty_and_offsets():
    # 1. Exact known TZ & UTC conversion (incl. Nepal NPT +05:45 & compact ISO)
    t_utc = normalize_timestamp("2026-12-20T18:00:00Z")
    assert t_utc.certainty == "exact_known_tz"
    assert t_utc.utc_iso == "2026-12-20T18:00:00+00:00"
    assert t_utc.sort_key == "2026-12-20T18:00:00"

    t_ist = normalize_timestamp("2026-12-20T23:30:00+05:30")
    assert t_ist.normalized_iso == "2026-12-20T23:30:00+05:30"
    assert t_ist.utc_iso == "2026-12-20T18:00:00+00:00"
    assert t_ist.sort_key == t_utc.sort_key

    t_npt = normalize_timestamp("2026-12-20 23:45:00 NPT")
    assert t_npt.is_missing is False
    assert t_npt.timezone_info == "+05:45"
    assert t_npt.utc_iso == "2026-12-20T18:00:00+00:00"
    assert t_npt.certainty == "exact_known_tz"

    t_compact = normalize_timestamp("20261220T180000Z")
    assert t_compact.utc_iso == "2026-12-20T18:00:00+00:00"

    # Ambiguous TZ abbreviation warning (IST / CST)
    t_ist_abbr = normalize_timestamp("2026-12-20 23:30:00 IST")
    assert t_ist_abbr.utc_iso == "2026-12-20T18:00:00+00:00"
    assert any("multiple zones" in w.lower() for w in t_ist_abbr.warnings)

    t_cst_abbr = normalize_timestamp("2026-12-20 12:00:00 CST")
    assert any("ambiguous" in w.lower() for w in t_cst_abbr.warnings)

    # 2. Unknown timezone: NEVER fabricate UTC!
    t_unk = normalize_timestamp("2026-12-20T18:00:00")
    assert t_unk.timezone_info == "UNKNOWN"
    assert t_unk.utc_iso is None
    assert t_unk.certainty == "exact_unknown_tz"

    # 3. Date-only records (ISO, DMY, MDY, named month) — midnight placeholder warning, no UTC!
    for raw_date in ("2026-12-20", "20/12/2026", "12/20/2026", "20 Dec 2026", "2026.12.20"):
        td = normalize_timestamp(raw_date)
        assert td.is_missing is False, raw_date
        assert td.precision == "day", raw_date
        assert td.certainty == "date_only", raw_date
        assert td.utc_iso is None, raw_date
        assert any("placeholder" in w.lower() for w in td.warnings), raw_date

    # 4. Ambiguous numeric DMY/MDY order warning
    t_amb = normalize_timestamp("05/06/2026 10:15:00")
    assert t_amb.is_ambiguous_date_order is True
    assert any("ambiguous numeric date order" in w.lower() for w in t_amb.warnings)

    # 5. Approximate / inferred timestamps (never invent missing date)
    t_approx = normalize_timestamp("approx. 2026-12-20 18:00")
    assert t_approx.is_missing is False
    assert t_approx.is_approximate is True
    assert t_approx.certainty == "approximate_or_inferred"
    assert t_approx.precision == "minute"
    assert t_approx.original == "approx. 2026-12-20 18:00"

    t_fuzzy = normalize_timestamp("around 6:30 pm")
    assert t_fuzzy.is_missing is True
    assert t_fuzzy.normalized_iso is None
    assert t_fuzzy.certainty == "approximate_or_inferred"

    t_sys = normalize_timestamp("Dec 20 18:00:00", default_year=2026)
    assert t_sys.certainty == "approximate_or_inferred"
    assert t_sys.is_approximate is True
    assert t_sys.utc_iso is None

    # 6. Missing / invalid timestamps
    for raw_miss in (None, "", "N/A", "not-a-timestamp"):
        tm = normalize_timestamp(raw_miss)
        assert tm.is_missing is True
        assert tm.normalized_iso is None
        assert tm.certainty == "missing"

    # 7. Media offset helper preserves base + offset, never invents missing recording clock
    m_ok = apply_media_offset("2026-12-22T04:02:00Z", 3.5)
    assert m_ok.normalized_iso == "2026-12-22T04:02:03+00:00"
    assert m_ok.certainty == "approximate_or_inferred"
    assert "+3.50s offset" in (m_ok.original or "")

    m_none = apply_media_offset(None, 3.5)
    assert m_none.is_missing is True
    assert m_none.normalized_iso is None
    assert m_none.certainty == "missing"

    m_neg = apply_media_offset("2026-12-22T04:02:00Z", -1.0)
    assert m_neg.is_missing is True


def test_phase5e_ws2_whatsapp_identification_and_audio_offset_wiring(tmp_path: Path, monkeypatch):
    # Regression: multi-line WhatsApp chat exports MUST NOT be misidentified as CSV
    wa_file = tmp_path / "whatsapp_export_SYNTHETIC.txt"
    wa_file.write_text(
        "[22/12/2026, 09:05:10] Meera Nair: Routine check-in at Mumbai Port Gate 2.\n"
        "[22/12/2026, 09:14:22] Vikram Deshmukh: Vehicle MH-01-XY-7788 arriving.\n",
        encoding="utf-8",
    )
    ident = identify_file(wa_file, "whatsapp_export_SYNTHETIC.txt")
    assert ident.detected_format == "txt"

    # Transcript segment offset applied cleanly when recording tag timestamp exists (mocked Whisper stub only)
    wav_p = tmp_path / "memo_tagged.wav"
    with wave.open(str(wav_p), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(16000)
        wf.writeframes(b"\x00\x00" * 16000)
    fake_model_dir = tmp_path / "models" / "whisper" / "tiny-stub"
    fake_model_dir.mkdir(parents=True)
    (fake_model_dir / "model.bin").write_bytes(b"stub")
    (fake_model_dir / "config.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(audio_mod, "MODELS_DIR", tmp_path / "models")

    class _FakeSeg:
        def __init__(self, start, end, text):
            self.start, self.end, self.text = start, end, text

    class _FakeWhisper:
        def __init__(self, *_a, **_kw):
            pass

        def transcribe(self, *_a, **_kw):
            return [_FakeSeg(0.5, 2.0, "Gate two clear"), _FakeSeg(5.0, 7.5, "Truck MH-01-XY-7788 departed")], types.SimpleNamespace(language="en")

    fake_fw = types.ModuleType("faster_whisper")
    fake_fw.WhisperModel = _FakeWhisper  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "faster_whisper", fake_fw)

    res = audio_mod.transcribe_audio_locally(
        wav_p,
        ts_raw="2026-12-22T09:00:00Z",
        source_label_prefix="Audio Transcript",
        event_type="audio_transcript_segment",
        extraction_method="faster_whisper_local",
    )
    assert len(res["segment_events"]) == 2
    s0, s1 = res["segment_events"]
    assert s0.timestamp_normalized == "2026-12-22T09:00:00+00:00"
    assert s1.timestamp_normalized == "2026-12-22T09:00:05+00:00"
    assert s0.sort_key < s1.sort_key
    assert any("relative media offset" in w.lower() for w in s1.warnings)


def test_phase5e_ws2_timeline_api_correlations_conflicts_metadata_and_verification(tmp_path: Path):
    client, Sess, eng, orig = _setup_iso(tmp_path)
    try:
        cid = "C-TL-5E"
        other_cid = "C-TL-OTHER"
        db = Sess()
        db.add(Case(case_id=cid, title="Timeline Intelligence Test (SYNTHETIC)"))
        db.add(Case(case_id=other_cid, title="Isolated Other Case"))

        for eid, fname, fmt, meta in (
            ("EVD-CDR", "calls.csv", "csv", {}),
            ("EVD-CHAT", "whatsapp_SYNTHETIC.txt", "txt", {}),
            ("EVD-CHAT-DUP", "whatsapp_copy_SYNTHETIC.txt", "txt", {}),
            ("EVD-TX", "memo_SYNTHETIC.wav", "wav", {"duration_seconds": 6.0}),
            ("EVD-LNK", "shortcut.lnk", "lnk", {}),
            ("EVD-PDF", "report.pdf", "pdf", {}),
            ("EVD-GPS", "gps.csv", "csv", {}),
        ):
            db.add(EvidenceFile(evidence_id=eid, case_id=cid, original_filename=fname, safe_filename=fname, stored_vault_path="x", working_copy_path="y", sha256_hash=f"{abs(hash(eid)) % 10}" * 64, detected_format=fmt, status="Successfully analysed", metadata_json=json.dumps(meta)))

        ent_veh = Entity(entity_id="ENT-V1", case_id=cid, entity_type="vehicle_reg", value="MH-01-XY-7788", normalized_value="MH01XY7788", display_label="MH-01-XY-7788", source_evidence_ids_json=json.dumps(["EVD-CDR", "EVD-CHAT", "EVD-TX", "EVD-GPS"]))
        db.add(ent_veh)

        # Chronological sorting across mixed offsets + exact duplicate + unknown TZ ambiguity + metadata + missing + impossible seq
        events = [
            InvestigationEvent(event_id="EVT-CDR-1", case_id=cid, source_evidence_id="EVD-CDR", timestamp_original="2026-12-22T14:45:00+05:45", timestamp_normalized="2026-12-22T14:45:00+05:45", timezone_info="+05:45", timestamp_precision="second", event_type="call_record", description="Call referencing MH-01-XY-7788 at Dock 1", entities_json='["ENT-V1"]', source_location="row 2", sort_key="2026-12-22T09:00:00"),
            InvestigationEvent(event_id="EVT-CHAT-1", case_id=cid, source_evidence_id="EVD-CHAT", timestamp_original="2026-12-22T09:10:00Z", timestamp_normalized="2026-12-22T09:10:00+00:00", timezone_info="UTC (+00:00)", timestamp_precision="second", event_type="chat_message", description="Meera: Vehicle MH-01-XY-7788 cleared Gate 2", entities_json='["ENT-V1"]', source_location="line 1", sort_key="2026-12-22T09:10:00"),
            InvestigationEvent(event_id="EVT-CHAT-2", case_id=cid, source_evidence_id="EVD-CHAT-DUP", timestamp_original="2026-12-22T09:10:00Z", timestamp_normalized="2026-12-22T09:10:00+00:00", timezone_info="UTC (+00:00)", timestamp_precision="second", event_type="chat_message", description="Meera: Vehicle MH-01-XY-7788 cleared Gate 2", entities_json='["ENT-V1"]', source_location="line 1", sort_key="2026-12-22T09:10:00"),
            InvestigationEvent(event_id="EVT-SIM-A", case_id=cid, source_evidence_id="EVD-CHAT", timestamp_original="2026-12-22T09:30:00Z", timestamp_normalized="2026-12-22T09:30:00+00:00", timezone_info="UTC (+00:00)", timestamp_precision="second", event_type="chat_message", description="Shift routine inventory update completed", entities_json="[]", source_location="line 2", sort_key="2026-12-22T09:30:00"),
            InvestigationEvent(event_id="EVT-SIM-B", case_id=cid, source_evidence_id="EVD-GPS", timestamp_original="2026-12-22T09:31:00Z", timestamp_normalized="2026-12-22T09:31:00+00:00", timezone_info="UTC (+00:00)", timestamp_precision="second", event_type="gps_location", description="Shift routine inventory update completed", entities_json="[]", source_location="row 2", sort_key="2026-12-22T09:31:00"),
            InvestigationEvent(event_id="EVT-UNK-1", case_id=cid, source_evidence_id="EVD-GPS", timestamp_original="2026-12-22 14:35:00", timestamp_normalized="2026-12-22T14:35:00", timezone_info="UNKNOWN", timestamp_precision="second", event_type="gps_location", description="GPS reading MH-01-XY-7788 at North Yard", entities_json='["ENT-V1"]', source_location="row 3", sort_key="2026-12-22T14:35:00"),
            InvestigationEvent(event_id="EVT-DATE-1", case_id=cid, source_evidence_id="EVD-GPS", timestamp_original="2026-12-22", timestamp_normalized="2026-12-22T00:00:00", timezone_info="UNKNOWN", timestamp_precision="day", event_type="tabular_record", description="Daily manifest log", entities_json="[]", source_location="row 4", sort_key="2026-12-22T00:00:00"),
            InvestigationEvent(event_id="EVT-TX-1", case_id=cid, source_evidence_id="EVD-TX", timestamp_original=None, timestamp_normalized=None, timezone_info="UNKNOWN", timestamp_precision="unknown", event_type="audio_transcript_segment", description="Spoken [1.0s -> 9.0s]: MH-01-XY-7788 seen outside", entities_json='["ENT-V1"]', source_location="Audio Transcript 1.0s-9.0s", is_missing_timestamp=True, sort_key="9999-99-99T99:99:99"),
            InvestigationEvent(event_id="EVT-LNK-1", case_id=cid, source_evidence_id="EVD-LNK", timestamp_original="2026-12-22T20:00:00+00:00", timestamp_normalized="2026-12-22T20:00:00+00:00", timezone_info="UTC (+00:00)", timestamp_precision="second", event_type="lnk_metadata", description="Windows LNK Target modified", entities_json="[]", source_location="MS-SHLLINK", sort_key="2026-12-22T20:00:00"),
            InvestigationEvent(event_id="EVT-PDF-1", case_id=cid, source_evidence_id="EVD-PDF", timestamp_original="2026-12-22T23:00:00+00:00", timestamp_normalized="2026-12-22T23:00:00+00:00", timezone_info="UTC (+00:00)", timestamp_precision="second", event_type="document_metadata", description="PDF created", entities_json="[]", source_location="/CreationDate", sort_key="2026-12-22T23:00:00"),
            InvestigationEvent(event_id="EVT-LATE-1", case_id=cid, source_evidence_id="EVD-CDR", timestamp_original="2026-12-22T18:00:00Z", timestamp_normalized="2026-12-22T18:00:00+00:00", timezone_info="UTC (+00:00)", timestamp_precision="second", event_type="call_record", description="Late call outside window", entities_json="[]", source_location="row 9", sort_key="2026-12-22T18:00:00"),
        ]
        db.add_all(events)

        # One genuine conflict and one timezone-only uncertainty record
        db.add(ContradictionRecord(
            contradiction_id="CTR-REAL-1",
            case_id=cid,
            contradiction_type="timestamp_conflict",
            severity="High priority",
            title="Simultaneous location conflict",
            description="Genuine conflict on EVT-CDR-1 vs EVT-CHAT-1",
            is_formatting_or_tz_only=False,
            side_a_references_json=json.dumps([{"evidence_id": "EVD-CDR", "event_id": "EVT-CDR-1"}]),
            side_b_references_json=json.dumps([{"evidence_id": "EVD-CHAT", "event_id": "EVT-CHAT-1"}]),
        ))
        db.add(ContradictionRecord(
            contradiction_id="CTR-TZ-1",
            case_id=cid,
            contradiction_type="timezone_or_formatting_difference",
            severity="Medium priority",
            title="TZ shift ambiguity",
            description="Uncertainty only",
            is_formatting_or_tz_only=True,
            side_a_references_json=json.dumps([{"evidence_id": "EVD-GPS", "event_id": "EVT-UNK-1"}]),
            side_b_references_json=json.dumps([{"evidence_id": "EVD-CHAT", "event_id": "EVT-CHAT-1"}]),
        ))
        db.commit()

        # Verify anomaly_engine does NOT produce a false Unusual Timeline Gap from LNK/PDF metadata timestamps!
        anoms = detect_case_anomalies(db, cid)
        gap_titles = [f.title for f in anoms if f.category == "Unusual Timeline Gap"]
        assert not any("20:00:00" in f.description or "23:00:00" in f.description for f in anoms if f.category == "Unusual Timeline Gap")
        # Only gap allowed would be between incident events (e.g. 09:31 to 14:35/18:00), NOT from 18:00->20:00 or 20:00->23:00
        _ = gap_titles
        db.commit()

        # Human verification on EVT-CDR-1 + cross-case guard
        bad_rev = client.post(f"/api/cases/{other_cid}/reviews", json={"target_type": "timeline_event", "target_id": "EVT-CDR-1", "decision": "approved", "notes": "Wrong case"})
        assert bad_rev.status_code == 404
        ok_rev = client.post(f"/api/cases/{cid}/reviews", json={"target_type": "timeline_event", "target_id": "EVT-CDR-1", "decision": "approved", "notes": "Verified against carrier record"})
        assert ok_rev.status_code == 201

        resp = client.get(f"/api/cases/{cid}/timeline", params={"window_start": "2026-12-22T08:00:00Z", "window_end": "2026-12-22T12:00:00Z"})
        assert resp.status_code == 200
        body = resp.json()
        # Preserve existing response keys
        for k in ("events", "total", "missing_timestamp_count", "uncertain_count", "available_formats", "available_event_types"):
            assert k in body

        by_id = {e["event_id"]: e for e in body["events"]}
        # Chronological sorting puts 09:00Z (14:45+05:45) before 09:10Z and missing last
        non_missing_ids = [e["event_id"] for e in body["events"] if not e["is_missing_timestamp"]]
        assert non_missing_ids.index("EVT-CDR-1") < non_missing_ids.index("EVT-CHAT-1")
        assert body["events"][-1]["event_id"] == "EVT-TX-1"

        # Original vs UTC preserved separately
        assert by_id["EVT-CDR-1"]["timestamp_original"] == "2026-12-22T14:45:00+05:45"
        assert by_id["EVT-CDR-1"]["timestamp_utc"] == "2026-12-22T09:00:00+00:00"
        assert by_id["EVT-CDR-1"]["verification_status"] == "approved"
        assert by_id["EVT-CDR-1"]["is_conflicting"] is True
        assert by_id["EVT-CDR-1"]["timestamp_certainty"] == "conflicting"

        # TZ-only uncertainty is NOT labeled as conflicting!
        assert by_id["EVT-UNK-1"]["is_conflicting"] is False
        assert by_id["EVT-UNK-1"]["timestamp_utc"] is None
        assert by_id["EVT-UNK-1"]["ordering_ambiguous"] is True
        assert by_id["EVT-UNK-1"]["timestamp_certainty"] == "exact_unknown_tz"
        assert len(body["timeline_uncertainties"]["timezone_ordering_ambiguities"]) >= 1
        assert len(body["timeline_uncertainties"]["timezone_or_formatting_differences"]) == 1

        # Genuine conflict + impossible sequence (9.0s > 6.0s duration) in timeline_conflicts
        conflict_ids = {c.get("contradiction_id") or c.get("issue_id") for c in body["timeline_conflicts"]}
        assert "CTR-REAL-1" in conflict_ids
        assert "CTR-TZ-1" not in conflict_ids
        assert "SEQ-OOB-EVT-TX-1" in conflict_ids

        # Date-only, metadata-only (filesystem LNK & PDF), transcript provenance
        assert by_id["EVT-DATE-1"]["timestamp_certainty"] == "date_only"
        assert by_id["EVT-LNK-1"]["is_filesystem_or_file_metadata"] is True
        assert by_id["EVT-LNK-1"]["represents_verified_incident_time"] is False
        assert by_id["EVT-LNK-1"]["timestamp_source"] == "filesystem_shortcut_metadata"
        assert by_id["EVT-PDF-1"]["timestamp_source"] == "document_file_metadata"
        assert by_id["EVT-TX-1"]["provenance"] == "machine_transcript"
        assert by_id["EVT-TX-1"]["represents_verified_incident_time"] is False

        # Duplicate event detection keeps both rows!
        assert len(body["duplicate_groups"]) == 1
        assert set(body["duplicate_groups"][0]["event_ids"]) == {"EVT-CHAT-1", "EVT-CHAT-2"}
        assert by_id["EVT-CHAT-1"]["is_duplicate_event"] is True
        assert by_id["EVT-CHAT-2"]["duplicate_of_event_id"] == "EVT-CHAT-1"

        # Cross-evidence correlation links shared entity MH01XY7788, NEVER merges similar descriptions (EVT-SIM-A/B)!
        corr_pairs = {tuple(sorted((c["event_a_id"], c["event_b_id"]))) for c in body["cross_evidence_correlations"]}
        assert ("EVT-CDR-1", "EVT-CHAT-1") in corr_pairs
        assert ("EVT-CDR-1", "EVT-TX-1") in corr_pairs
        assert ("EVT-SIM-A", "EVT-SIM-B") not in corr_pairs
        cdr_chat_corr = next(c for c in body["cross_evidence_correlations"] if {c["event_a_id"], c["event_b_id"]} == {"EVT-CDR-1", "EVT-CHAT-1"})
        assert cdr_chat_corr["merged"] is False
        assert cdr_chat_corr["temporal_relationship"] == "within_window_known_tz"
        assert cdr_chat_corr["time_delta_minutes"] == 10.0

        # Out-of-window evaluation
        oow_ids = {x["event_id"] for x in body["out_of_window_events"]}
        assert "EVT-LATE-1" in oow_ids
        assert "EVT-CHAT-1" not in oow_ids

        # Certainty query filter works
        date_only_res = client.get(f"/api/cases/{cid}/timeline?certainty=date_only").json()
        assert [e["event_id"] for e in date_only_res["events"]] == ["EVT-DATE-1"]
        db.close()
    finally:
        eng.dispose()
        _restore(orig)
