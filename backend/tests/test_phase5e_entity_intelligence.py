"""Focused Phase 5E Workstream 1 tests: Entity Intelligence Engine.

Covers all 7 entity categories, false-positive prevention, normalization consistency,
possessive & transcript person names, provenance/epistemic classification, no fabricated
confidence %, unverified cross-evidence correlation (call record + chat + transcript),
and non-conflation guards (similar names, shared phones, similar locations, organizations).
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
from app.intelligence.case_pipeline import correlate_case  # noqa: E402
from app.intelligence.entity_extractor import (  # noqa: E402
    classify_entity_epistemic_state,
    extract_entities_from_text,
    extract_transcript_entities,
    normalize_phone,
    propose_entity_resolutions,
)
from app.main import create_app  # noqa: E402
from app.models import Case, Entity, EvidenceFile, InvestigationEvent  # noqa: E402


def _setup_iso(tmp_path: Path):
    d = tmp_path / "data"
    vd, wd, rd = d / "storage" / "vault", d / "storage" / "working", d / "storage" / "reports"
    for p in (vd, wd, rd):
        p.mkdir(parents=True, exist_ok=True)
    eng = create_engine(f"sqlite:///{d / 'iso_5e.db'}", connect_args={"check_same_thread": False})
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


def test_phase5e_all_7_entity_categories_and_false_positive_guards():
    sample = (
        "At Mumbai Port Gate 2, Vikram Nair's phone +977-9841234567 and +91-9820111222 "
        "emailed ops@apexfreight.example about Apex Freight Pvt Ltd at 42 MG Road, Pune. "
        "Vehicle MH-01-XY-7788 synced IMEI 358441098765432 from IP 203.0.113.77 (version 2.4.1.0). "
        "Serial number pending; Badge cleared; User account ready; Vehicle MH-01-XY- left."
    )
    ents = extract_entities_from_text(sample, structured_hints={"org": "SynthFreight Ops"})
    by_type: dict[str, set[str]] = {}
    for e in ents:
        by_type.setdefault(e.entity_type, set()).add(e.normalized_value)
        assert e.metadata.get("extraction_method")
        assert e.metadata.get("origin") == "direct_source"
        assert e.metadata.get("excerpt")

    # 1. People (possessive form extracted; ordinary words rejected)
    assert "vikram nair" in by_type.get("person", set())
    assert "report" not in by_type.get("person", set())
    # 2. Phone numbers (Nepal +977 preserved! IMEI 358441098765432 NOT falsely extracted as phone!)
    assert "+9779841234567" in by_type.get("phone", set())
    assert "+919820111222" in by_type.get("phone", set())
    assert "358441098765432" not in by_type.get("phone", set())
    assert normalize_phone("+977-9841234567") == "+9779841234567"
    assert normalize_phone("09820333444") == "09820333444"  # Trunk prefix kept distinct until human review
    # 3. Email
    assert "ops@apexfreight.example" in by_type.get("email", set())
    # 4. Vehicle registration (truncated MH-01-XY- rejected)
    assert by_type.get("vehicle_reg", set()) == {"MH01XY7788"}
    # 5. Locations & addresses
    locs = by_type.get("location", set())
    assert any("mumbai port gate 2" in l for l in locs)
    assert any("42 mg road" in l for l in locs)
    # 6. Organizations (both suffix regex and structured ORG hint)
    orgs = by_type.get("organization", set())
    assert "synthfreight ops" in orgs
    assert any("apex freight pvt ltd" in o for o in orgs)
    # 7. IP & digital identifiers (version string & word-only tags rejected!)
    assert "203.0.113.77" in by_type.get("ip", set())
    assert "2.4.1.0" not in by_type.get("ip", set())
    assert "358441098765432" in by_type.get("device_id", set())
    assert "NUMBER" not in by_type.get("device_id", set())
    assert by_type.get("account_id", set()) == set()

    # Negative possessive & transcript controls
    neg_poss = extract_transcript_entities("Company's policy and Report's summary were shared.")
    assert {e.entity_type for e in neg_poss if e.entity_type == "person"} == set()
    # Non-transcript sentence-initial rule remains preserved
    assert "vikram nair" not in {e.normalized_value for e in extract_entities_from_text("Vikram Nair met Kabir Sharma.") if e.entity_type == "person"}


def test_phase5e_epistemic_classification_no_fabricated_confidence():
    s_direct = classify_entity_epistemic_state("ip", "203.0.113.77", "203.0.113.77", {"origin": "direct_source"})
    assert s_direct["epistemic_class"] == "directly_extracted"
    assert s_direct["confidence"] is None

    s_norm = classify_entity_epistemic_state("vehicle_reg", "MH-01-XY-7788", "MH01XY7788", {"origin": "direct_source"})
    assert s_norm["epistemic_class"] == "deterministically_normalized"
    assert s_norm["confidence"] is None

    s_ai = classify_entity_epistemic_state("person", "Vikram Nair", "vikram nair", {"origin": "ai_inferred"})
    assert s_ai["epistemic_class"] == "ai_inferred"
    assert s_ai["verification_status"] == "requires_verification"
    assert s_ai["confidence"] is None

    s_tx = classify_entity_epistemic_state("person", "Vikram Nair", "vikram nair", {"origin": "machine_transcript"})
    assert s_tx["epistemic_class"] == "unverified_match"
    assert s_tx["verification_status"] == "requires_verification"
    assert s_tx["confidence"] is None

    s_ok = classify_entity_epistemic_state("person", "V. Deshmukh", "v. deshmukh", {"origin": "direct_source"}, has_confirmed_match=True)
    assert s_ok["epistemic_class"] == "investigator_verified"
    assert s_ok["verification_status"] == "investigator_verified"
    assert s_ok["confidence"] is None


def test_phase5e_non_conflation_proposals_and_cross_evidence_api(tmp_path: Path):
    # Proposal non-conflation checks
    props = propose_entity_resolutions([
        {"entity_id": "ENT-PH1", "entity_type": "phone", "value": "+91-9820333444", "normalized_value": "+919820333444", "display_label": "+91-9820333444"},
        {"entity_id": "ENT-PH2", "entity_type": "phone", "value": "09820333444", "normalized_value": "09820333444", "display_label": "09820333444"},
        {"entity_id": "ENT-P1", "entity_type": "person", "value": "Vikram Nair", "normalized_value": "vikram nair", "display_label": "Vikram Nair"},
        {"entity_id": "ENT-P2", "entity_type": "person", "value": "Vikram Nayar", "normalized_value": "vikram nayar", "display_label": "Vikram Nayar"},
        {"entity_id": "ENT-L1", "entity_type": "location", "value": "Mumbai Port Gate 2", "normalized_value": "mumbai port gate 2", "display_label": "Mumbai Port Gate 2"},
        {"entity_id": "ENT-L2", "entity_type": "location", "value": "Mumbai Port", "normalized_value": "mumbai port", "display_label": "Mumbai Port"},
        {"entity_id": "ENT-O1", "entity_type": "organization", "value": "SynthFreight Ops", "normalized_value": "synthfreight ops", "display_label": "SynthFreight Ops"},
        {"entity_id": "ENT-O2", "entity_type": "organization", "value": "SynthFreight Operation", "normalized_value": "synthfreight operation", "display_label": "SynthFreight Operation"},
    ])
    p_types = {p["entity_type"] for p in props}
    assert {"phone", "person", "location", "organization"} == p_types
    phone_p = next(p for p in props if p["entity_type"] == "phone")
    assert "do not prove common ownership" in phone_p["reason"].lower()
    person_p = next(p for p in props if p["entity_type"] == "person")
    assert "do not prove same person" in person_p["reason"].lower()
    loc_p = next(p for p in props if p["entity_type"] == "location")
    assert "do not assume same physical site" in loc_p["reason"].lower()

    # Cross-evidence correlation API across call record + chat + transcript
    client, Sess, eng, orig = _setup_iso(tmp_path)
    try:
        db = Sess()
        cid = "C-XEV-5E"
        db.add(Case(case_id=cid, title="Cross Evidence Entity Test"))
        db.add(EvidenceFile(evidence_id="EVD-CDR", case_id=cid, original_filename="calls.csv", safe_filename="calls.csv", stored_vault_path="x", working_copy_path="y", sha256_hash="1" * 64, detected_format="csv", status="Successfully analysed"))
        db.add(EvidenceFile(evidence_id="EVD-CHAT", case_id=cid, original_filename="chat.txt", safe_filename="chat.txt", stored_vault_path="x", working_copy_path="y", sha256_hash="2" * 64, detected_format="txt", status="Successfully analysed"))
        db.add(EvidenceFile(evidence_id="EVD-TX", case_id=cid, original_filename="memo.wav", safe_filename="memo.wav", stored_vault_path="x", working_copy_path="y", sha256_hash="3" * 64, detected_format="wav", status="Successfully analysed"))
        ph = Entity(
            entity_id="ENT-PH-X",
            case_id=cid,
            entity_type="phone",
            value="+91-9820111222",
            normalized_value="+919820111222",
            display_label="+91-9820111222",
            mention_count=3,
            source_evidence_ids_json=json.dumps(["EVD-CDR", "EVD-CHAT", "EVD-TX"]),
            metadata_json=json.dumps({
                "origin": "direct_source",
                "extraction_method": "regex_phone",
                "excerpt": "Call +91-9820111222",
                "provenance_records": [
                    {"evidence_id": "EVD-CDR", "source_file": "calls.csv", "source_location": "row 2", "extraction_method": "csv_parser", "origin": "direct_source", "original_value": "+91-9820111222", "excerpt": "caller=+91-9820111222"},
                    {"evidence_id": "EVD-CHAT", "source_file": "chat.txt", "source_location": "line 1", "extraction_method": "whatsapp_parser", "origin": "direct_source", "original_value": "91 9820111222", "excerpt": "reach 91 9820111222"},
                    {"evidence_id": "EVD-TX", "source_file": "memo.wav", "source_location": "Audio Transcript 0.0s-3.0s", "extraction_method": "faster_whisper_local", "origin": "machine_transcript", "original_value": "+91-9820111222", "excerpt": "Spoken: call +91-9820111222", "requires_human_verification": True},
                ],
            }),
        )
        db.add(ph)
        db.commit()

        resp = client.get(f"/api/cases/{cid}/entities")
        assert resp.status_code == 200
        body = resp.json()
        assert len(body["entities"]) == 1
        ent = body["entities"][0]
        assert ent["entity_id"] == "ENT-PH-X"
        assert ent["original_value"] == "+91-9820111222"
        assert ent["normalized_value"] == "+919820111222"
        assert ent["epistemic_class"] == "deterministically_normalized"
        assert ent["confidence"] is None
        assert len(ent["source_files"]) == 3
        assert len(ent["provenance_records"]) == 3

        assert len(body["cross_evidence_correlations"]) == 1
        cc = body["cross_evidence_correlations"][0]
        assert set(cc["source_evidence_ids"]) == {"EVD-CDR", "EVD-CHAT", "EVD-TX"}
        assert "does not prove common ownership" in cc["relationship_note"].lower()
        db.close()
    finally:
        eng.dispose()
        _restore(orig)
