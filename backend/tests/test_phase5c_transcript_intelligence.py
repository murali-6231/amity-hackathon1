"""Hermetic Phase 5C tests: transcript entity extraction, vehicle plates,
grounded transcript contradiction engine, case isolation, and CW-SYNTH-ADVANCED-001 25/25 regression.
"""

from __future__ import annotations

import json
import sys
import uuid
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

STAGING_BACKEND = Path(__file__).resolve().parents[1]
if str(STAGING_BACKEND) not in sys.path:
    sys.path.insert(0, str(STAGING_BACKEND))

from app.api import routes as routes_mod  # noqa: E402
from app.core import vault as vault_mod  # noqa: E402
from app.database import Base, get_db  # noqa: E402
from app.intelligence import report_generator as rg_mod  # noqa: E402
from app.intelligence.contradiction_engine import detect_case_contradictions  # noqa: E402
from app.intelligence.entity_extractor import (  # noqa: E402
    extract_entities_from_text,
    extract_transcript_entities,
)
from app.intelligence.graph_engine import export_cytoscape_graph, rebuild_case_graph  # noqa: E402
from app.main import create_app  # noqa: E402
from app.models import (  # noqa: E402
    Case,
    Entity,
    EvidenceFile,
    InvestigationEvent,
)


def _setup_iso_db(tmp_path: Path):
    data_dir = tmp_path / "data"
    vault_dir = data_dir / "storage" / "vault"
    working_dir = data_dir / "storage" / "working"
    reports_dir = data_dir / "storage" / "reports"
    for d in (vault_dir, working_dir, reports_dir):
        d.mkdir(parents=True, exist_ok=True)
    engine = create_engine(f"sqlite:///{data_dir / 'iso_5c.db'}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    def _override_get_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    orig = (routes_mod.SessionLocal, routes_mod.REPORTS_DIR, rg_mod.REPORTS_DIR, vault_mod.VAULT_DIR, vault_mod.WORKING_DIR)
    routes_mod.SessionLocal = TestingSession
    routes_mod.REPORTS_DIR = reports_dir
    rg_mod.REPORTS_DIR = reports_dir
    vault_mod.VAULT_DIR = vault_dir
    vault_mod.WORKING_DIR = working_dir
    app = create_app()
    app.dependency_overrides[get_db] = _override_get_db
    return TestClient(app), TestingSession, engine, orig


def _restore_iso(orig):
    routes_mod.SessionLocal, routes_mod.REPORTS_DIR, rg_mod.REPORTS_DIR, vault_mod.VAULT_DIR, vault_mod.WORKING_DIR = orig


def _people(ents) -> set[str]:
    return {e.display_label for e in ents if e.entity_type == "person"}


def _plates(ents) -> set[str]:
    return {e.normalized_value for e in ents if e.entity_type == "vehicle_reg"}


def test_phase5c_transcript_person_extraction_all_required_cases():
    # 1. Subject-initial + object
    e1 = extract_transcript_entities("Vikram Nair met Kabir Sharma.", source_location="Audio Transcript 0.0s-3.0s")
    assert _people(e1) == {"Vikram Nair", "Kabir Sharma"}
    assert all(e.metadata.get("origin") == "machine_transcript" for e in e1)
    assert all(e.metadata.get("source_location") == "Audio Transcript 0.0s-3.0s" for e in e1)

    # 2. Passive sentence
    e2 = extract_transcript_entities("The recording was spoken by Vikram Nair.")
    assert "Vikram Nair" in _people(e2)

    # 3. Multiple people coordinated
    e3 = extract_transcript_entities("Vikram Nair and Kabir Sharma arrived together.")
    assert _people(e3) == {"Vikram Nair", "Kabir Sharma"}

    # 4. Title prefix
    e4 = extract_transcript_entities("Inspector Vikram Nair contacted the driver.")
    assert "Vikram Nair" in _people(e4)
    assert "Inspector Vikram" not in _people(e4)

    # 5-7. Negative controls: ordinary capitalized phrases MUST NOT become people
    assert _people(extract_transcript_entities("Dispatch Alert arrived late.")) == set()
    assert _people(extract_transcript_entities("Mumbai Port Gate 2 was closed.")) == set()
    assert _people(extract_transcript_entities("Morning Report arrived late.")) == set()

    # Structured extractor behavior remains unchanged (no false change for non-transcript files)
    struct_only = extract_entities_from_text("Vikram Nair met Kabir Sharma.")
    assert "Kabir Sharma" in _people(struct_only)
    assert "Vikram Nair" not in _people(struct_only)


def test_phase5c_vehicle_registration_validation_and_no_truncation():
    # 8. MH-01-XY-7788: must NOT emit truncated MH-01-XY-
    e8 = extract_entities_from_text("Vehicle MH-01-XY-7788 arrived at nine fifteen.")
    raw_plates = {e.value for e in e8 if e.entity_type == "vehicle_reg"}
    assert _plates(e8) == {"MH01XY7788"}
    assert not any(p.endswith("-") for p in raw_plates)

    # 9. Other valid formats
    e9 = extract_entities_from_text("Plate: DL-09-C-4321 and Reg: ABC-1234 and KA 05 AB 1234")
    assert {"DL09C4321", "ABC1234", "KA05AB1234"}.issubset(_plates(e9))

    # 10. Invalid / incomplete registration strings rejected
    for bad in [
        "Vehicle MH-01-XY- arrived",
        "Vehicle MH-01- departed",
        "Vehicle arrived late",
        "Plate number unknown",
        "Reg: 1234567",
        "Vehicle status pending",
    ]:
        eb = extract_entities_from_text(bad)
        assert _plates(eb) == set(), f"Unexpected plate from {bad!r}: {_plates(eb)}"


def _add_ev(db, case_id: str, eid: str, fname: str, fmt: str, meta: dict) -> EvidenceFile:
    ef = EvidenceFile(
        evidence_id=eid,
        case_id=case_id,
        original_filename=fname,
        original_relative_path=fname,
        safe_filename=fname,
        stored_vault_path=f"fake/{fname}",
        working_copy_path=f"fake/{fname}",
        sha256_hash=uuid.uuid4().hex + uuid.uuid4().hex,
        file_size=1234,
        declared_extension=fmt,
        detected_mime="audio/wav" if fmt == "wav" else "text/plain",
        detected_format=fmt,
        magic_signature="TEST",
        metadata_json=json.dumps(meta),
        status="Successfully analysed",
    )
    db.add(ef)
    return ef


def _add_ent(db, case_id: str, etype: str, label: str, norm: str, eids: list[str]) -> Entity:
    ent = Entity(
        entity_id=f"ENT-{uuid.uuid4().hex[:8].upper()}",
        case_id=case_id,
        entity_type=etype,
        value=label,
        normalized_value=norm,
        display_label=label,
        source_evidence_ids_json=json.dumps(eids),
    )
    db.add(ent)
    return ent


def _add_event(
    db,
    case_id: str,
    ev_id: str,
    src_eid: str,
    ev_type: str,
    desc: str,
    ent_ids: list[str],
    *,
    src_loc: str,
    ts_orig: str | None = None,
    ts_norm: str | None = None,
    location: str | None = None,
    missing_ts: bool = False,
):
    db.add(
        InvestigationEvent(
            event_id=ev_id,
            case_id=case_id,
            source_evidence_id=src_eid,
            timestamp_original=ts_orig,
            timestamp_normalized=ts_norm,
            timezone_info="UTC" if ts_norm else "UNKNOWN",
            timestamp_precision="second" if ts_norm else "unknown",
            event_type=ev_type,
            description=desc,
            entities_json=json.dumps(ent_ids),
            location=location,
            source_location=src_loc,
            confidence=None if "transcript" in ev_type else 0.9,
            extraction_method="faster_whisper_local" if "transcript" in ev_type else "csv_parser",
            is_missing_timestamp=missing_ts,
            sort_key=ts_norm or "9999-99-99T99:99:99",
        )
    )


def test_phase5c_transcript_contradictions_all_required_scenarios(tmp_path: Path):
    client, Session, engine, orig = _setup_iso_db(tmp_path)
    try:
        db = Session()
        # Case A: conflicting location with timestamp -> Requires verification, unresolved
        db.add(Case(case_id="C-CONFLICT", title="Conflict Case"))
        _add_ev(db, "C-CONFLICT", "EVD-GPS-1", "gps.csv", "csv", {})
        _add_ev(db, "C-CONFLICT", "EVD-AUD-1", "note.wav", "wav", {"transcript_language": "en", "transcript_language_probability": 0.99})
        p_vik = _add_ent(db, "C-CONFLICT", "person", "Vikram Nair", "vikram nair", ["EVD-GPS-1", "EVD-AUD-1"])
        _add_event(db, "C-CONFLICT", "E1", "EVD-GPS-1", "gps_fix", "Vikram Nair logged at Mumbai Port", [p_vik.entity_id], src_loc="row 2", ts_orig="2026-12-22T09:15:00+00:00", ts_norm="2026-12-22T09:15:00+00:00", location="Mumbai Port")
        _add_event(db, "C-CONFLICT", "E2", "EVD-AUD-1", "audio_transcript_segment", "Spoken [1.0s -> 4.2s]: Vikram Nair was not at Mumbai Port.", [p_vik.entity_id], src_loc="Audio Transcript 1.0s-4.2s", ts_orig="2026-12-22T09:20:00+00:00", ts_norm="2026-12-22T09:20:00+00:00")
        db.commit()
        cs = detect_case_contradictions(db, "C-CONFLICT")
        tx_cs = [c for c in cs if c.contradiction_type == "transcript_statement_conflict"]
        assert len(tx_cs) == 1
        assert tx_cs[0].severity == "Requires verification"
        assert tx_cs[0].resolution_status == "unresolved"
        assert "Unverified machine transcript" in tx_cs[0].side_a_summary
        assert "EVD-AUD-1" in tx_cs[0].side_a_references_json and "EVD-GPS-1" in tx_cs[0].side_b_references_json
        assert "Recording timestamp unavailable" not in tx_cs[0].description

        # Case B: consistent positive-positive locations -> 0 contradictions
        db.add(Case(case_id="C-CONSIST", title="Consistent Case"))
        _add_ev(db, "C-CONSIST", "EVD-GPS-2", "gps.csv", "csv", {})
        _add_ev(db, "C-CONSIST", "EVD-AUD-2", "note.wav", "wav", {"transcript_language": "en", "transcript_language_probability": 0.99})
        p_b = _add_ent(db, "C-CONSIST", "person", "Vikram Nair", "vikram nair", ["EVD-GPS-2", "EVD-AUD-2"])
        _add_event(db, "C-CONSIST", "EB1", "EVD-GPS-2", "gps_fix", "Vikram Nair at Mumbai Port", [p_b.entity_id], src_loc="row 2", ts_orig="2026-12-22T09:15:00+00:00", ts_norm="2026-12-22T09:15:00+00:00", location="Mumbai Port")
        _add_event(db, "C-CONSIST", "EB2", "EVD-AUD-2", "audio_transcript_segment", "Spoken [0.0s -> 3.0s]: Vikram Nair arrived at Mumbai Port.", [p_b.entity_id], src_loc="Audio Transcript 0.0s-3.0s", ts_orig="2026-12-22T09:20:00+00:00", ts_norm="2026-12-22T09:20:00+00:00")
        db.commit()
        assert len([c for c in detect_case_contradictions(db, "C-CONSIST") if c.contradiction_type == "transcript_statement_conflict"]) == 0

        # Case C: missing recording timestamp -> exact disclaimer required
        db.add(Case(case_id="C-NOTS", title="No Timestamp Case"))
        _add_ev(db, "C-NOTS", "EVD-GPS-3", "gps.csv", "csv", {})
        _add_ev(db, "C-NOTS", "EVD-VID-3", "cam.mp4", "mp4", {"transcript_language": "en", "transcript_language_probability": 0.95})
        p_c = _add_ent(db, "C-NOTS", "person", "Vikram Nair", "vikram nair", ["EVD-GPS-3", "EVD-VID-3"])
        _add_event(db, "C-NOTS", "EC1", "EVD-GPS-3", "gps_fix", "Vikram Nair at Mumbai Port", [p_c.entity_id], src_loc="row 2", ts_orig="2026-12-22T09:15:00+00:00", ts_norm="2026-12-22T09:15:00+00:00", location="Mumbai Port")
        _add_event(db, "C-NOTS", "EC2", "EVD-VID-3", "video_audio_transcript_segment", "Spoken [2.0s -> 5.0s]: Vikram Nair was not at Mumbai Port.", [p_c.entity_id], src_loc="Video Audio 2.0s-5.0s", missing_ts=True)
        db.commit()
        cs_c = [c for c in detect_case_contradictions(db, "C-NOTS") if c.contradiction_type == "transcript_statement_conflict"]
        assert len(cs_c) == 1
        assert "Recording timestamp unavailable – temporal relationship requires investigator verification." in cs_c[0].description

        # Case D: different entities with similar names -> 0 transcript contradictions
        db.add(Case(case_id="C-SIMNAME", title="Similar Name Case"))
        _add_ev(db, "C-SIMNAME", "EVD-GPS-4", "gps.csv", "csv", {})
        _add_ev(db, "C-SIMNAME", "EVD-AUD-4", "note.wav", "wav", {"transcript_language": "en", "transcript_language_probability": 0.99})
        p_d1 = _add_ent(db, "C-SIMNAME", "person", "Vikram Nair", "vikram nair", ["EVD-GPS-4"])
        p_d2 = _add_ent(db, "C-SIMNAME", "person", "Vikram Nayar", "vikram nayar", ["EVD-AUD-4"])
        _add_event(db, "C-SIMNAME", "ED1", "EVD-GPS-4", "gps_fix", "Vikram Nair at Mumbai Port", [p_d1.entity_id], src_loc="row 2", ts_orig="2026-12-22T09:15:00+00:00", ts_norm="2026-12-22T09:15:00+00:00", location="Mumbai Port")
        _add_event(db, "C-SIMNAME", "ED2", "EVD-AUD-4", "audio_transcript_segment", "Spoken [0.0s -> 3.0s]: Vikram Nayar was not at Mumbai Port.", [p_d2.entity_id], src_loc="Audio Transcript 0.0s-3.0s", ts_orig="2026-12-22T09:16:00+00:00", ts_norm="2026-12-22T09:16:00+00:00")
        db.commit()
        assert len([c for c in detect_case_contradictions(db, "C-SIMNAME") if c.contradiction_type == "transcript_statement_conflict"]) == 0

        # Case E: cross-case isolation (entity/GPS in C-X1, transcript in C-X2)
        db.add(Case(case_id="C-X1", title="Cross 1"))
        db.add(Case(case_id="C-X2", title="Cross 2"))
        _add_ev(db, "C-X1", "EVD-X1", "gps.csv", "csv", {})
        _add_ev(db, "C-X2", "EVD-X2", "note.wav", "wav", {"transcript_language": "en", "transcript_language_probability": 0.99})
        p_x1 = _add_ent(db, "C-X1", "person", "Vikram Nair", "vikram nair", ["EVD-X1"])
        p_x2 = _add_ent(db, "C-X2", "person", "Vikram Nair", "vikram nair", ["EVD-X2"])
        _add_event(db, "C-X1", "EX1", "EVD-X1", "gps_fix", "Vikram Nair at Mumbai Port", [p_x1.entity_id], src_loc="row 2", ts_orig="2026-12-22T09:15:00+00:00", ts_norm="2026-12-22T09:15:00+00:00", location="Mumbai Port")
        _add_event(db, "C-X2", "EX2", "EVD-X2", "audio_transcript_segment", "Spoken [0.0s -> 3.0s]: Vikram Nair was not at Mumbai Port.", [p_x2.entity_id], src_loc="Audio Transcript 0.0s-3.0s", ts_orig="2026-12-22T09:16:00+00:00", ts_norm="2026-12-22T09:16:00+00:00")
        db.commit()
        assert len(detect_case_contradictions(db, "C-X1")) == 0
        assert len(detect_case_contradictions(db, "C-X2")) == 0

        # Case F: low-confidence speech / low avg_logprob / non-English (Hindi) skipped
        db.add(Case(case_id="C-LOWC", title="Low Confidence Case"))
        _add_ev(db, "C-LOWC", "EVD-GPS-5", "gps.csv", "csv", {})
        _add_ev(db, "C-LOWC", "EVD-AUD-LOW1", "low_lang.wav", "wav", {"transcript_language": "en", "transcript_language_probability": 0.42})
        _add_ev(db, "C-LOWC", "EVD-AUD-LOW2", "low_lp.wav", "wav", {"transcript_language": "en", "transcript_language_probability": 0.99, "transcript_segments_detail": [{"start_seconds": 1.0, "end_seconds": 3.0, "avg_logprob": -1.4, "no_speech_prob": 0.1}]})
        _add_ev(db, "C-LOWC", "EVD-AUD-HI", "hindi.wav", "wav", {"transcript_language": "hi", "transcript_language_probability": 0.99})
        p_f = _add_ent(db, "C-LOWC", "person", "Vikram Nair", "vikram nair", ["EVD-GPS-5", "EVD-AUD-LOW1", "EVD-AUD-LOW2", "EVD-AUD-HI"])
        _add_event(db, "C-LOWC", "EF1", "EVD-GPS-5", "gps_fix", "Vikram Nair at Mumbai Port", [p_f.entity_id], src_loc="row 2", ts_orig="2026-12-22T09:15:00+00:00", ts_norm="2026-12-22T09:15:00+00:00", location="Mumbai Port")
        _add_event(db, "C-LOWC", "EF2", "EVD-AUD-LOW1", "audio_transcript_segment", "Spoken [0.0s -> 3.0s]: Vikram Nair was not at Mumbai Port.", [p_f.entity_id], src_loc="Audio Transcript 0.0s-3.0s", ts_orig="2026-12-22T09:16:00+00:00", ts_norm="2026-12-22T09:16:00+00:00")
        _add_event(db, "C-LOWC", "EF3", "EVD-AUD-LOW2", "audio_transcript_segment", "Spoken [1.0s -> 3.0s]: Vikram Nair was not at Mumbai Port.", [p_f.entity_id], src_loc="Audio Transcript 1.0s-3.0s", ts_orig="2026-12-22T09:16:00+00:00", ts_norm="2026-12-22T09:16:00+00:00")
        _add_event(db, "C-LOWC", "EF4", "EVD-AUD-HI", "audio_transcript_segment", "Spoken [0.0s -> 3.0s]: Vikram Nair was not at Mumbai Port.", [p_f.entity_id], src_loc="Audio Transcript 0.0s-3.0s", ts_orig="2026-12-22T09:16:00+00:00", ts_norm="2026-12-22T09:16:00+00:00")
        db.commit()
        assert len([c for c in detect_case_contradictions(db, "C-LOWC") if c.contradiction_type == "transcript_statement_conflict"]) == 0

        # Case G: silence / no-speech, missing location, and negation without entity anchor -> 0
        db.add(Case(case_id="C-NEG", title="Negative Anchors Case"))
        _add_ev(db, "C-NEG", "EVD-GPS-6", "gps.csv", "csv", {})
        _add_ev(db, "C-NEG", "EVD-AUD-SIL", "silence.wav", "wav", {"transcription_status": "no_speech_detected"})
        _add_ev(db, "C-NEG", "EVD-AUD-NOENT", "noent.wav", "wav", {"transcript_language": "en", "transcript_language_probability": 0.99})
        p_g = _add_ent(db, "C-NEG", "person", "Vikram Nair", "vikram nair", ["EVD-GPS-6"])
        _add_event(db, "C-NEG", "EG1", "EVD-GPS-6", "gps_fix", "Vikram Nair logged", [p_g.entity_id], src_loc="row 2", ts_orig="2026-12-22T09:15:00+00:00", ts_norm="2026-12-22T09:15:00+00:00", location=None)
        _add_event(db, "C-NEG", "EG2", "EVD-AUD-NOENT", "audio_transcript_segment", "Spoken [0.0s -> 3.0s]: Nobody was not at Mumbai Port.", [], src_loc="Audio Transcript 0.0s-3.0s", missing_ts=True)
        db.commit()
        assert len([c for c in detect_case_contradictions(db, "C-NEG") if c.contradiction_type == "transcript_statement_conflict"]) == 0

        # Verify graph + timeline APIs work cleanly on C-CONFLICT
        rebuild_case_graph(db, "C-CONFLICT")
        db.commit()
        g = export_cytoscape_graph(db, "C-CONFLICT", include_cooccurrence=False)
        assert len(g["nodes"]) >= 1
        db.close()

        tl_resp = client.get("/api/cases/C-CONFLICT/timeline")
        assert tl_resp.status_code == 200
        assert any(e["event_type"] == "audio_transcript_segment" and e["confidence"] is None for e in tl_resp.json()["events"])
    finally:
        engine.dispose()
        _restore_iso(orig)


def test_phase5c_expanded_person_extraction_and_false_positive_guards():
    # Sentence-initial person names across requested action verbs
    for verb in [
        "met", "called", "contacted", "visited", "drove", "arrived", "left", "departed",
        "delivered", "entered", "exited", "spoke", "said", "told", "reported", "texted",
        "emailed", "paid", "received", "picked", "dropped",
    ]:
        ents = extract_transcript_entities(f"Rohan Deshmukh {verb} near the office.")
        assert "Rohan Deshmukh" in _people(ents), f"Missed name before verb {verb!r}"
        assert all(e.metadata.get("origin") == "machine_transcript" for e in ents if e.entity_type == "person")
        assert all(e.metadata.get("requires_human_verification") is True for e in ents if e.entity_type == "person")

    # Optional adverb cue + 3-person coordinated list + passive + titles
    assert "Vikram Nair" in _people(extract_transcript_entities("Vikram Nair never visited Mumbai Port."))
    assert {"Vikram Nair", "Kabir Sharma"}.issubset(
        _people(extract_transcript_entities("Vikram Nair allegedly contacted Kabir Sharma."))
    )
    assert _people(extract_transcript_entities("Vikram Nair, Meera Nair, and Kabir Sharma arrived together.")) == {
        "Vikram Nair", "Meera Nair", "Kabir Sharma"
    }
    assert "Vikram Nair" in _people(extract_transcript_entities("The package was delivered by Vikram Nair."))
    assert "Meera Nair" in _people(extract_transcript_entities("Dr. Meera Nair called dispatch."))

    # Negative controls: ordinary capitalized pairs, discourse adverbs, titles with non-person words, standalone pair
    for neg in [
        "Black Sedan drove past the gate.",
        "Later Vikram arrived.",
        "Then Kabir called.",
        "However Meera said nothing.",
        "Final Notice arrived yesterday.",
        "Bank Transfer arrived late.",
        "Fire Alarm was closed.",
        "Inspector Dispatch Alert arrived.",
        "Vikram Nair.",
        "Mumbai Port.",
    ]:
        assert _people(extract_transcript_entities(neg)) == set(), f"False positive on {neg!r}: {_people(extract_transcript_entities(neg))}"


def test_phase5c_contradiction_provenance_unknown_lang_and_clock(tmp_path: Path):
    from app.intelligence.contradiction_engine import serialize_contradiction

    client, Session, engine, orig = _setup_iso_db(tmp_path)
    try:
        db = Session()
        # Unknown language & blocked transcription_status & invalid lang_prob -> 0
        db.add(Case(case_id="C-GUARD", title="Language/Status Guard"))
        _add_ev(db, "C-GUARD", "EVD-GPS-G", "gps.csv", "csv", {})
        _add_ev(db, "C-GUARD", "EVD-AUD-NOLANG", "nolang.wav", "wav", {})
        _add_ev(db, "C-GUARD", "EVD-AUD-NE", "nepali.wav", "wav", {"transcript_language": "ne", "transcript_language_probability": 0.99})
        _add_ev(db, "C-GUARD", "EVD-AUD-FAIL", "failed.wav", "wav", {"transcript_language": "en", "transcript_language_probability": 0.99, "transcription_status": "transcription_failed"})
        _add_ev(db, "C-GUARD", "EVD-AUD-BADP", "badp.wav", "wav", {"transcript_language": "en", "transcript_language_probability": "bad"})
        p_g = _add_ent(db, "C-GUARD", "person", "Vikram Nair", "vikram nair", ["EVD-GPS-G", "EVD-AUD-NOLANG", "EVD-AUD-NE", "EVD-AUD-FAIL", "EVD-AUD-BADP"])
        _add_event(db, "C-GUARD", "GG1", "EVD-GPS-G", "gps_fix", "Vikram Nair at Mumbai Port", [p_g.entity_id], src_loc="row 2", ts_orig="2026-12-22T09:15:00+00:00", ts_norm="2026-12-22T09:15:00+00:00", location="Mumbai Port")
        for idx, eid in enumerate(["EVD-AUD-NOLANG", "EVD-AUD-NE", "EVD-AUD-FAIL", "EVD-AUD-BADP"], start=1):
            _add_event(db, "C-GUARD", f"GA{idx}", eid, "audio_transcript_segment", "Spoken [0.0s -> 3.0s]: Vikram Nair was not at Mumbai Port.", [p_g.entity_id], src_loc="Audio Transcript 0.0s-3.0s", ts_orig="2026-12-22T09:16:00+00:00", ts_norm="2026-12-22T09:16:00+00:00")
        db.commit()
        assert [c for c in detect_case_contradictions(db, "C-GUARD") if c.contradiction_type == "transcript_statement_conflict"] == []

        # Uncertain clock (UNKNOWN tz) + verified provenance fields on serialize_contradiction
        db.add(Case(case_id="C-UNK-TZ", title="Unknown Clock Case"))
        _add_ev(db, "C-UNK-TZ", "EVD-GPS-U", "gps.csv", "csv", {})
        _add_ev(db, "C-UNK-TZ", "EVD-AUD-U", "note.wav", "wav", {"transcript_language": "en", "transcript_language_probability": 0.99, "transcription_status": "completed"})
        p_u = _add_ent(db, "C-UNK-TZ", "person", "Vikram Nair", "vikram nair", ["EVD-GPS-U", "EVD-AUD-U"])
        _add_event(db, "C-UNK-TZ", "GU1", "EVD-GPS-U", "gps_fix", "Vikram Nair at Mumbai Port", [p_u.entity_id], src_loc="row 2", ts_orig="2026-12-22T09:15:00+00:00", ts_norm="2026-12-22T09:15:00+00:00", location="Mumbai Port")
        ev_tx = InvestigationEvent(
            event_id="GU2",
            case_id="C-UNK-TZ",
            source_evidence_id="EVD-AUD-U",
            timestamp_original="2026-12-22 14:45:00",
            timestamp_normalized="2026-12-22T14:45:00",
            timezone_info="UNKNOWN",
            timestamp_precision="second",
            event_type="audio_transcript_segment",
            description="Spoken [1.5s -> 4.5s]: Vikram Nair was not at Mumbai Port.",
            entities_json=json.dumps([p_u.entity_id]),
            source_location="Audio Transcript 1.5s-4.5s",
            confidence=None,
            extraction_method="faster_whisper_local",
            is_missing_timestamp=False,
            sort_key="2026-12-22T14:45:00",
        )
        db.add(ev_tx)
        db.commit()
        cs = [c for c in detect_case_contradictions(db, "C-UNK-TZ") if c.contradiction_type == "transcript_statement_conflict"]
        assert len(cs) == 1
        ser = serialize_contradiction(cs[0])
        assert ser["source_type"] == "machine_transcript"
        assert ser["requires_human_verification"] is True
        assert ser["severity"] == "Requires verification"
        assert "Clock/timezone reference is uncertain" in ser["description"]
        ref_a = ser["side_a_references"][0]
        assert ref_a["source_type"] == "machine_transcript"
        assert ref_a["requires_human_verification"] is True
        assert ref_a["segment_start_seconds"] == 1.5
        assert ref_a["segment_end_seconds"] == 4.5
        db.close()
    finally:
        engine.dispose()
        _restore_iso(orig)


def _build_minimal_valid_mp4_bytes(duration_sec: int = 5, width: int = 320, height: int = 240) -> bytes:
    import struct

    def box(btype: bytes, payload: bytes) -> bytes:
        return struct.pack(">I4s", 8 + len(payload), btype) + payload

    ftyp = box(b"ftyp", b"isom" + struct.pack(">I", 512) + b"isomiso2mp41")
    # mvhd v0: ver/flags(4), ctime(4), mtime(4), timescale(4), duration(4), rest(80)
    mvhd_body = struct.pack(">IIIII", 0, 3800000000, 3800000000, 1000, duration_sec * 1000) + b"\x00" * 80
    # tkhd v0: ver/flags(4), ctime(4), mtime(4), track_id(4), res(4), dur(4), res(8), layer/alt/vol/res(8), matrix(36), width(4), height(4)
    tkhd_body = struct.pack(">IIIIII", 0, 0, 0, 1, 0, duration_sec * 1000) + b"\x00" * 52 + struct.pack(">II", width << 16, height << 16)
    moov = box(b"moov", box(b"mvhd", mvhd_body) + box(b"trak", box(b"tkhd", tkhd_body)))
    return ftyp + moov


def test_phase5c_video_error_visibility_corrupted_and_timeout_no_deadlock(tmp_path: Path, monkeypatch):
    import subprocess
    import time
    from app.config import RuntimeSettings
    from app.core.file_identifier import identify_file
    from app.extractors import generic as generic_mod
    from app.extractors import video as video_mod
    from app.extractors.base import BaseExtractor
    from app.extractors.email_extractor import EmailExtractor

    settings = RuntimeSettings(extraction_timeout_seconds=15)

    # 1. Valid minimal MP4 when FFmpeg/FFprobe are absent -> explicit missing-tool statuses
    mp4_valid = tmp_path / "minimal.mp4"
    mp4_valid.write_bytes(_build_minimal_valid_mp4_bytes())
    monkeypatch.setattr(video_mod, "resolve_tool_binary", lambda _name: None)
    v_nomedia = video_mod.VideoExtractor().extract(mp4_valid, identify_file(mp4_valid, "minimal.mp4"), settings)
    assert v_nomedia.status == "Partially analysed"
    assert v_nomedia.metadata["frame_extraction_status"] == "ffmpeg_missing"
    assert v_nomedia.metadata["audio_extraction_status"] == "ffmpeg_missing"
    assert v_nomedia.metadata["transcription_status"] == "runtime_missing"

    # 2. Corrupted MP4 (truncated atom) -> Corrupted status with explicit error
    mp4_corrupt = tmp_path / "corrupt.mp4"
    mp4_corrupt.write_bytes(b"\x00\x00\x00\x18ftypisom\x00\x00\x02\x00isomiso2" + b"junk" * 10)
    v_bad = video_mod.VideoExtractor().extract(mp4_corrupt, identify_file(mp4_corrupt, "corrupt.mp4"), settings)
    assert v_bad.status == "Corrupted"
    assert v_bad.errors and "truncated" in v_bad.errors[0].lower()

    # 2b. Corrupted MP4 (valid ftyp + mdat but missing moov atom) -> Corrupted status mentioning moov
    mp4_nomoov = tmp_path / "nomoov.mp4"
    mp4_nomoov.write_bytes(
        b"\x00\x00\x00\x18ftypisom\x00\x00\x02\x00isomiso2"
        + b"\x00\x00\x00\x10mdat" + b"\x00" * 8
    )
    v_nomoov = video_mod.VideoExtractor().extract(mp4_nomoov, identify_file(mp4_nomoov, "nomoov.mp4"), settings)
    assert v_nomoov.status == "Corrupted"
    assert v_nomoov.errors and "moov" in v_nomoov.errors[0].lower()

    # 3. Mocked FFmpeg/FFprobe failure visibility (verifies error paths only, NOT live FFmpeg!)
    monkeypatch.setattr(video_mod, "resolve_tool_binary", lambda name: f"mock-{name}" if name in {"ffmpeg", "ffprobe"} else None)
    monkeypatch.setattr(video_mod, "is_ocr_available", lambda: (False, None))

    def _mock_probe_and_fail_frames(cmd, **_kw):
        if cmd[0] == "mock-ffprobe":
            out = json.dumps({
                "format": {"duration": "4.0", "tags": {"creation_time": "2026-12-22T09:00:00Z"}},
                "streams": [
                    {"codec_type": "video", "codec_name": "unsupported_x", "width": 320, "height": 240, "r_frame_rate": "25/1"},
                    {"codec_type": "audio", "codec_name": "aac", "sample_rate": "16000", "channels": 1},
                ],
            })
            return subprocess.CompletedProcess(cmd, 0, stdout=out, stderr="")
        raise RuntimeError("Simulated frame decoder crash")

    monkeypatch.setattr(video_mod.subprocess, "run", _mock_probe_and_fail_frames)
    monkeypatch.setattr(video_mod, "convert_to_16k_mono_wav", lambda *_a, **_kw: (False, "FFmpeg audio error: unsupported codec"))
    v_fail = video_mod.VideoExtractor().extract(mp4_valid, identify_file(mp4_valid, "minimal.mp4"), settings)
    assert v_fail.status == "Processing failed"
    assert v_fail.metadata["frame_extraction_status"] == "failed"
    assert v_fail.metadata["audio_extraction_status"] == "audio_extraction_failed"
    assert len(v_fail.metadata["frame_extraction_errors"]) == 4
    assert any("Simulated frame decoder crash" in e for e in v_fail.errors)
    assert any("unsupported codec" in e for e in v_fail.errors)

    # 3b. Partial frame failure + no audio track -> Partially analysed with errors visible
    frame_calls = {"n": 0}

    def _mock_probe_no_audio_partial_frames(cmd, **_kw):
        if cmd[0] == "mock-ffprobe":
            out = json.dumps({
                "format": {"duration": "4.0"},
                "streams": [{"codec_type": "video", "codec_name": "h264", "width": 320, "height": 240, "r_frame_rate": "25/1"}],
            })
            return subprocess.CompletedProcess(cmd, 0, stdout=out, stderr="")
        frame_calls["n"] += 1
        if frame_calls["n"] % 2 == 0:
            return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="decode error on frame")
        Path(cmd[-1]).write_bytes(b"\x89PNG\r\n\x1a\n" + b"0" * 64)
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    monkeypatch.setattr(video_mod.subprocess, "run", _mock_probe_no_audio_partial_frames)
    v_part = video_mod.VideoExtractor().extract(mp4_valid, identify_file(mp4_valid, "minimal.mp4"), settings)
    assert v_part.status == "Partially analysed"
    assert v_part.metadata["frame_extraction_status"] == "partial"
    assert v_part.metadata["sampled_frames_count"] == 2
    assert len(v_part.metadata["frame_extraction_errors"]) == 2
    assert v_part.metadata["audio_extraction_status"] == "no_audio_track"
    assert v_part.metadata["transcription_status"] == "no_audio_track"
    assert any("decode error on frame" in e for e in v_part.errors)

    # 3c. Unsupported binary file -> Unsupported format
    unk_bin = tmp_path / "opaque.xyz"
    unk_bin.write_bytes(b"\x01\x02\x03\x00\x99\xfe\xfd\x88" * 16)
    res_unk = generic_mod.run_modular_extraction(unk_bin, "opaque.xyz", settings)
    assert res_unk.status == "Unsupported format"

    # 4. Timeout path in run_modular_extraction returns immediately at 5s clamp (no shutdown deadlock)
    class _SlowExtractor(BaseExtractor):
        name = "SlowMockExtractor"
        supported_formats = {"mp4"}

        def extract(self, _p, ident, _s):
            time.sleep(8.0)
            raise AssertionError("Should have timed out before returning")

    monkeypatch.setattr(generic_mod, "EXTRACTOR_CHAIN", [_SlowExtractor()])
    t0 = time.perf_counter()
    res_to = generic_mod.run_modular_extraction(mp4_valid, "minimal.mp4", RuntimeSettings(extraction_timeout_seconds=1))
    elapsed = time.perf_counter() - t0
    assert res_to.status == "Processing failed"
    assert "timed out" in res_to.errors[0].lower()
    # Must NOT block waiting the full 8s worker sleep!
    assert elapsed < 6.5

    # 5. Missing extract-msg dependency reports explicit error instead of crashing import
    from app.core.file_identifier import FileIdentificationResult
    msg_res = EmailExtractor().extract(
        tmp_path / "dummy.msg",
        FileIdentificationResult(declared_extension="msg", detected_format="msg", detected_mime="application/vnd.ms-outlook", magic_signature="OLE2"),
        settings,
    )
    assert msg_res.status == "Processing failed"
    assert "extract-msg" in msg_res.errors[0]


def test_phase5d_case_pipeline_statuses_jobs_audits_and_timeout_cleanup(tmp_path: Path, monkeypatch):
    import hashlib
    import threading
    import time
    from app.config import RuntimeSettings
    from app.extractors import generic as generic_mod
    from app.extractors.base import BaseExtractor, ExtractionResult
    from app.intelligence.case_pipeline import process_evidence_file
    from app.models import AuditLog, JobStatus

    client, Session, engine, orig = _setup_iso_db(tmp_path)
    try:
        db = Session()
        db.add(Case(case_id="C-PIPE", title="Pipeline Status Test"))

        def _mk_item(eid: str, fname: str, data: bytes):
            vp = tmp_path / f"vault_{fname}"
            wp_dir = tmp_path / f"work_{eid}"
            wp_dir.mkdir(parents=True, exist_ok=True)
            wp = wp_dir / fname
            vp.write_bytes(data)
            wp.write_bytes(data)
            sha = hashlib.sha256(data).hexdigest()
            ef = EvidenceFile(
                evidence_id=eid,
                case_id="C-PIPE",
                original_filename=fname,
                safe_filename=fname,
                stored_vault_path=str(vp),
                working_copy_path=str(wp),
                file_size=len(data),
                sha256_hash=sha,
                status="Identified",
            )
            jb = JobStatus(job_id=f"JOB-{eid}", case_id="C-PIPE", evidence_id=eid, job_type="evidence_analysis", status="queued")
            db.add_all([ef, jb])
            return ef, jb, vp, wp, sha

        ef_ok, jb_ok, vp_ok, _wp_ok, sha_ok = _mk_item("EVD-OK", "ok.txt", b"2026-12-22 10:00:00 Routine ok line\n")
        ef_part, jb_part, vp_part, _wp_part, sha_part = _mk_item("EVD-PART", "part.json", b"{invalid: [1, 2")
        ef_fail, jb_fail, vp_fail, wp_fail, sha_fail = _mk_item("EVD-FAIL", "slow.txt", b"timeout payload")
        db.commit()

        # 1. Successful extraction
        process_evidence_file(db, ef_ok, RuntimeSettings(extraction_timeout_seconds=15), actor="QA", job=jb_ok)
        assert ef_ok.status == "Successfully analysed"
        assert ef_ok.processing_stage == "Completed"
        assert jb_ok.status == "completed"
        assert hashlib.sha256(vp_ok.read_bytes()).hexdigest() == sha_ok
        ok_aud = db.query(AuditLog).filter(AuditLog.evidence_id == "EVD-OK", AuditLog.action == "EVIDENCE_ANALYSED").first()
        assert ok_aud is not None

        # 2. Partial extraction (malformed JSON)
        process_evidence_file(db, ef_part, RuntimeSettings(extraction_timeout_seconds=15), actor="QA", job=jb_part)
        assert ef_part.status == "Partially analysed"
        assert ef_part.processing_stage == "Completed"
        assert jb_part.status == "completed"
        assert hashlib.sha256(vp_part.read_bytes()).hexdigest() == sha_part
        part_aud = db.query(AuditLog).filter(AuditLog.evidence_id == "EVD-PART", AuditLog.action == "EVIDENCE_ANALYSED").first()
        assert part_aud is not None

        # 3. Failed extraction via timeout: verifies honest stage/job/audit, temp cleanup, and non-claimed worker stop
        done_ev = threading.Event()
        temp_artifact = wp_fail.parent / "orphaned_partial.tmp"

        class _SlowTempExtractor(BaseExtractor):
            name = "SlowTempMock"
            supported_formats = {"txt"}

            def extract(self, _p, ident, _s):
                temp_artifact.write_text("partial temp data", encoding="utf-8")
                time.sleep(6.5)
                done_ev.set()
                return ExtractionResult(file_identification=ident, status="Successfully analysed", extraction_method="slow")

        monkeypatch.setattr(generic_mod, "EXTRACTOR_CHAIN", [_SlowTempExtractor()])
        t0 = time.perf_counter()
        process_evidence_file(db, ef_fail, RuntimeSettings(extraction_timeout_seconds=1), actor="QA", job=jb_fail)
        elapsed = time.perf_counter() - t0
        assert elapsed < 6.2
        assert ef_fail.status == "Processing failed"
        assert ef_fail.processing_stage == "Failed safely"
        assert jb_fail.status == "failed"
        assert "Processing failed" in jb_fail.message
        meta_fail = json.loads(ef_fail.metadata_json or "{}")
        assert meta_fail["worker_termination_status"] == "not_terminated_in_process_thread"
        assert meta_fail["worker_may_still_be_running"] is True
        assert "orphaned_partial.tmp" in meta_fail["timeout_cleanup_removed"]
        assert not temp_artifact.exists()
        assert wp_fail.exists()  # Working copy itself never deleted
        assert hashlib.sha256(vp_fail.read_bytes()).hexdigest() == sha_fail  # Vault original untouched
        fail_aud = db.query(AuditLog).filter(AuditLog.evidence_id == "EVD-FAIL", AuditLog.action == "EVIDENCE_PROCESSING_FAILED").first()
        assert fail_aud is not None
        assert db.query(AuditLog).filter(AuditLog.evidence_id == "EVD-FAIL", AuditLog.action == "EVIDENCE_ANALYSED").first() is None
        done_ev.wait(timeout=4.0)
        db.close()
    finally:
        engine.dispose()
        _restore_iso(orig)


def test_phase5d_unsupported_codec_mp4_vs_corrupted(tmp_path: Path):
    import struct
    from app.config import RuntimeSettings, resolve_tool_binary
    from app.core.file_identifier import identify_file
    from app.extractors.video import VideoExtractor

    if not resolve_tool_binary("ffprobe"):
        import pytest
        pytest.skip("ffprobe unavailable in staging")

    def _box(t: bytes, p: bytes) -> bytes:
        return struct.pack(">I4s", 8 + len(p), t) + p

    mvhd = _box(b"mvhd", struct.pack(">IIIII", 0, 3800000000, 3800000000, 1000, 2000) + b"\x00" * 80)
    tkhd = _box(b"tkhd", struct.pack(">IIIIII", 0, 0, 0, 1, 0, 2000) + b"\x00" * 52 + struct.pack(">II", 320 << 16, 240 << 16))
    sample_entry = struct.pack(">I4s6sH", 86, b"zzzz", b"\x00" * 6, 1) + b"\x00" * 70
    stbl = _box(
        b"stbl",
        _box(b"stsd", struct.pack(">II", 0, 1) + sample_entry)
        + _box(b"stts", struct.pack(">III", 0, 1, 1) + struct.pack(">I", 2000))
        + _box(b"stsc", struct.pack(">IIIII", 0, 1, 1, 1, 1))
        + _box(b"stsz", struct.pack(">IIII", 0, 0, 1, 16))
        + _box(b"stco", struct.pack(">III", 0, 1, 0)),
    )
    minf = _box(b"minf", _box(b"vmhd", struct.pack(">IHHHH", 1, 0, 0, 0, 0)) + _box(b"dinf", _box(b"dref", struct.pack(">II", 0, 1) + _box(b"url ", struct.pack(">I", 1)))) + stbl)
    mdia = _box(b"mdia", _box(b"mdhd", struct.pack(">IIIII", 0, 0, 0, 1000, 2000) + b"\x00" * 4) + _box(b"hdlr", struct.pack(">I4s4sIII", 0, b"\x00\x00\x00\x00", b"vide", 0, 0, 0) + b"Video\x00") + minf)
    mp4_unsup = tmp_path / "unsup_codec.mp4"
    mp4_unsup.write_bytes(_box(b"ftyp", b"isom" + struct.pack(">I", 512) + b"isomiso2mp41") + _box(b"moov", mvhd + _box(b"trak", tkhd + mdia)) + _box(b"mdat", b"\xaa" * 16))

    settings = RuntimeSettings(extraction_timeout_seconds=15)
    r_unsup = VideoExtractor().extract(mp4_unsup, identify_file(mp4_unsup, "unsup_codec.mp4"), settings)
    assert r_unsup.status == "Unsupported format"
    assert r_unsup.metadata["frame_extraction_status"] == "unsupported_codec"
    assert r_unsup.metadata["codec_tag_string"] == "zzzz"
    assert "zzzz" in r_unsup.errors[0]

    mp4_corrupt = tmp_path / "bad_missing_moov.mp4"
    mp4_corrupt.write_bytes(b"\x00\x00\x00\x18ftypisom\x00\x00\x02\x00isomiso2\x00\x00\x00\x10mdat" + b"\x00" * 8)
    r_bad = VideoExtractor().extract(mp4_corrupt, identify_file(mp4_corrupt, "bad_missing_moov.mp4"), settings)
    assert r_bad.status == "Corrupted"


def test_phase5d_status_lifecycle_rollback_and_correlate_isolation(tmp_path: Path, monkeypatch):
    import hashlib
    from datetime import datetime, timedelta, timezone
    from sqlalchemy import text
    from app.api import routes as routes_mod
    from app.config import RuntimeSettings
    from app.extractors import generic as generic_mod
    from app.extractors.base import BaseExtractor, ExtractionResult
    from app.intelligence import case_pipeline as cp_mod
    from app.intelligence.case_pipeline import process_evidence_file
    from app.models import AuditLog, Case, EvidenceFile, JobStatus

    client, Session, engine, orig = _setup_iso_db(tmp_path)
    try:
        db = Session()
        db.add(Case(case_id="C-LIFE", title="Lifecycle Rollback & Isolation"))

        def _seed_file(eid: str, fname: str, payload: bytes):
            vp = tmp_path / f"vault_{eid}_{fname}"
            wp_dir = tmp_path / f"work_{eid}"
            wp_dir.mkdir(parents=True, exist_ok=True)
            wp = wp_dir / fname
            vp.write_bytes(payload)
            wp.write_bytes(payload)
            ef = EvidenceFile(
                evidence_id=eid,
                case_id="C-LIFE",
                original_filename=fname,
                safe_filename=fname,
                stored_vault_path=str(vp),
                working_copy_path=str(wp),
                file_size=len(payload),
                sha256_hash=hashlib.sha256(payload).hexdigest(),
                status="Identified",
            )
            jb = JobStatus(job_id=f"JOB-{eid}", case_id="C-LIFE", evidence_id=eid, job_type="evidence_analysis", status="queued")
            db.add_all([ef, jb])
            return ef, jb

        ef_rb, jb_rb = _seed_file("EVD-RB1", "rb.txt", b"2026-12-22 10:00:00 Test rollback event\n")
        ef_nonterm, jb_nonterm = _seed_file("EVD-NT1", "nt.txt", b"2026-12-22 10:05:00 Test nonterminal\n")
        ef_ok, jb_ok = _seed_file("EVD-OK1", "ok.txt", b"2026-12-22 10:10:00 Test ok event\n")
        db.commit()

        # 1. Flush failure inside final persistence must rollback cleanly and never raise PendingRollbackError
        orig_flush = db.flush
        calls = {"n": 0}

        def _one_shot_flush_fail(*args, **kwargs):
            calls["n"] += 1
            if calls["n"] == 3:
                db.execute(text("INSERT INTO job_statuses (job_id, case_id, job_type) VALUES ('JOB-EVD-RB1', 'C-LIFE', 'bad')"))
            return orig_flush(*args, **kwargs)

        db.flush = _one_shot_flush_fail  # type: ignore[method-assign]
        process_evidence_file(db, ef_rb, RuntimeSettings(extraction_timeout_seconds=15), actor="QA", job=jb_rb)
        db.flush = orig_flush  # type: ignore[method-assign]
        with Session() as verify_db:
            ev_saved = verify_db.query(EvidenceFile).filter(EvidenceFile.evidence_id == "EVD-RB1").first()
            jb_saved = verify_db.query(JobStatus).filter(JobStatus.job_id == "JOB-EVD-RB1").first()
            assert ev_saved is not None and ev_saved.status == "Processing failed"
            assert ev_saved.processing_stage == "Failed safely"
            assert jb_saved is not None and jb_saved.status == "failed" and jb_saved.finished_at is not None

        # 2. Extractor returning a non-terminal status ('Processing') must be converted to 'Processing failed'
        class _BadStatusExtractor(BaseExtractor):
            name = "BadStatusMock"
            supported_formats = {"txt", "log"}

            def extract(self, _p, ident, _s):
                return ExtractionResult(file_identification=ident, status="Processing", extraction_method="bad_mock")

        monkeypatch.setattr(generic_mod, "EXTRACTOR_CHAIN", [_BadStatusExtractor()])
        process_evidence_file(db, ef_nonterm, RuntimeSettings(extraction_timeout_seconds=15), actor="QA", job=jb_nonterm)
        assert ef_nonterm.status == "Processing failed"
        assert jb_nonterm.status == "failed"
        monkeypatch.undo()

        # 3. Stale superseded job must NOT overwrite newer completed evidence status
        process_evidence_file(db, ef_ok, RuntimeSettings(extraction_timeout_seconds=15), actor="QA", job=jb_ok)
        assert ef_ok.status == "Successfully analysed"
        stale_jb = JobStatus(
            job_id="JOB-EVD-OK1-STALE",
            case_id="C-LIFE",
            evidence_id="EVD-OK1",
            job_type="evidence_analysis",
            status="queued",
            started_at=jb_ok.started_at - timedelta(seconds=5),
        )
        db.add(stale_jb)
        db.commit()
        process_evidence_file(db, ef_ok, RuntimeSettings(extraction_timeout_seconds=15), actor="QA", job=stale_jb)
        db.refresh(ef_ok)
        db.refresh(stale_jb)
        assert ef_ok.status == "Successfully analysed"
        assert stale_jb.status == "failed"
        assert "Superseded" in stale_jb.message

        # 4. _run_background_batch preserves completed evidence even if correlate_case fails
        ef_corr, jb_corr = _seed_file("EVD-CORR", "corr.txt", b"2026-12-22 10:20:00 Correlate failure check\n")
        db.commit()
        db.close()

        monkeypatch.setattr(routes_mod, "correlate_case", lambda *_a, **_kw: (_ for _ in ()).throw(RuntimeError("Simulated correlation failure")))
        routes_mod._run_background_batch("C-LIFE", [("EVD-CORR", "JOB-EVD-CORR")], "QA")
        with Session() as verify_db:
            ev_c = verify_db.query(EvidenceFile).filter(EvidenceFile.evidence_id == "EVD-CORR").first()
            jb_c = verify_db.query(JobStatus).filter(JobStatus.job_id == "JOB-EVD-CORR").first()
            aud_c = verify_db.query(AuditLog).filter(AuditLog.case_id == "C-LIFE", AuditLog.action == "CASE_CORRELATION_FAILED").first()
            assert ev_c is not None and ev_c.status == "Successfully analysed"
            assert jb_c is not None and jb_c.status == "completed"
            assert aud_c is not None
    finally:
        engine.dispose()
        _restore_iso(orig)
