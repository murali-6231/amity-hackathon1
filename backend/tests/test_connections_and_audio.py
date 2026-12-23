"""Hermetic automated tests for CASEWEAVE v2 Connections Clarity & Audio Forensics Repair.

Runs strictly against isolated temporary SQLite/vault/working/reports directories and never
modifies the live main database, original evidence vault, V1, or Laptop 2.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import types
import wave
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

V2_BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(V2_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(V2_BACKEND_DIR))

from app.api import routes as routes_mod  # noqa: E402
from app.config import RuntimeSettings, resolve_tool_binary  # noqa: E402
from app.core import vault as vault_mod  # noqa: E402
from app.core.file_identifier import identify_file  # noqa: E402
from app.database import Base, get_db  # noqa: E402
from app.extractors import audio as audio_mod  # noqa: E402
from app.extractors.audio import AudioExtractor, find_valid_whisper_model_dir  # noqa: E402
from app.extractors.video import VideoExtractor  # noqa: E402
from app.intelligence import report_generator as rg_mod  # noqa: E402
from app.intelligence.graph_engine import export_cytoscape_graph, rebuild_case_graph  # noqa: E402
from app.main import create_app  # noqa: E402
from app.models import Case, Entity, EntityResolutionProposal, EvidenceFile, InvestigationEvent  # noqa: E402


def _make_isolated_client(tmp_path: Path):
    data_dir = tmp_path / "data"
    vault_dir = data_dir / "storage" / "vault"
    working_dir = data_dir / "storage" / "working"
    reports_dir = data_dir / "storage" / "reports"
    for d in (vault_dir, working_dir, reports_dir):
        d.mkdir(parents=True, exist_ok=True)
    engine = create_engine(f"sqlite:///{data_dir / 'test_conn_audio.db'}", connect_args={"check_same_thread": False})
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
    client = TestClient(app)

    def _cleanup():
        (routes_mod.SessionLocal, routes_mod.REPORTS_DIR, rg_mod.REPORTS_DIR, vault_mod.VAULT_DIR, vault_mod.WORKING_DIR) = orig
        engine.dispose()

    return client, TestingSession, _cleanup


def test_connections_clarity_noise_suppression_filters_and_isolation(tmp_path: Path) -> None:
    client, SessionCls, cleanup = _make_isolated_client(tmp_path)
    try:
        with SessionCls() as db:
            db.add(Case(case_id="C-CONN-A", title="Connections Test A"))
            db.add(Case(case_id="C-CONN-B", title="Connections Test B"))
            db.add(EvidenceFile(evidence_id="EVD-A1", case_id="C-CONN-A", original_filename="calls.csv", safe_filename="calls.csv", stored_vault_path="x", working_copy_path="y", sha256_hash="a" * 64, status="Successfully analysed"))
            db.add(EvidenceFile(evidence_id="EVD-A2", case_id="C-CONN-A", original_filename="auth.log", safe_filename="auth.log", stored_vault_path="x", working_copy_path="y", sha256_hash="b" * 64, status="Successfully analysed"))
            db.add(EvidenceFile(evidence_id="EVD-B1", case_id="C-CONN-B", original_filename="other.csv", safe_filename="other.csv", stored_vault_path="x", working_copy_path="y", sha256_hash="c" * 64, status="Successfully analysed"))

            ents = [
                Entity(entity_id="ENT-P1", case_id="C-CONN-A", entity_type="person", value="Alice", normalized_value="alice", display_label="Alice", source_evidence_ids_json='["EVD-A1"]'),
                Entity(entity_id="ENT-P2", case_id="C-CONN-A", entity_type="person", value="A. Smith", normalized_value="a. smith", display_label="A. Smith", source_evidence_ids_json='["EVD-A2"]'),
                Entity(entity_id="ENT-PH1", case_id="C-CONN-A", entity_type="phone", value="+919820001111", normalized_value="+919820001111", display_label="+91-9820001111", source_evidence_ids_json='["EVD-A1"]'),
                Entity(entity_id="ENT-DEV1", case_id="C-CONN-A", entity_type="device_id", value="D001", normalized_value="D001", display_label="D001", source_evidence_ids_json='["EVD-A1"]'),
                Entity(entity_id="ENT-NOISE-P", case_id="C-CONN-A", entity_type="person", value="D001", normalized_value="d001", display_label="D001", source_evidence_ids_json='["EVD-A1"]'),
                Entity(entity_id="ENT-UNK", case_id="C-CONN-A", entity_type="person", value="UNKNOWN", normalized_value="unknown", display_label="UNKNOWN", source_evidence_ids_json='["EVD-A1"]'),
                Entity(entity_id="ENT-B1", case_id="C-CONN-B", entity_type="person", value="SecretBob", normalized_value="secretbob", display_label="SecretBob", source_evidence_ids_json='["EVD-B1"]'),
            ]
            db.add_all(ents)
            db.add(InvestigationEvent(event_id="EVT-1", case_id="C-CONN-A", source_evidence_id="EVD-A1", timestamp_original="2026-12-22 10:00:00", timestamp_normalized="2026-12-22T10:00:00", event_type="call_record", description="Alice called +91-9820001111 from Pier 4", entities_json='["ENT-P1","ENT-PH1","ENT-DEV1"]', source_location="row 2"))
            db.add(EntityResolutionProposal(proposal_id="RES-1", case_id="C-CONN-A", entity_a_id="ENT-P1", entity_b_id="ENT-P2", entity_a_label="Alice", entity_b_label="A. Smith", entity_type="person", similarity_score=0.82, reason="Similar name prefix", status="pending"))
            db.flush()

            rebuild_case_graph(
                db,
                "C-CONN-A",
                direct_links_by_event=[
                    {"source_type": "person", "source_norm": "alice", "target_type": "phone", "target_norm": "+919820001111", "relationship_type": "COMMUNICATED_WITH", "evidence_id": "EVD-A1", "event_id": "EVT-1", "timestamp": "2026-12-22T10:00:00", "description": "Row 2"},
                    {"source_type": "person", "source_norm": "d001", "target_type": "device_id", "target_norm": "D001", "relationship_type": "USED_DEVICE", "evidence_id": "EVD-A1", "event_id": "EVT-1", "description": "Self mirror noise"},
                    {"source_type": "person", "source_norm": "unknown", "target_type": "device_id", "target_norm": "D001", "relationship_type": "USED_DEVICE", "evidence_id": "EVD-A1", "event_id": "EVT-1", "description": "Unknown noise"},
                    {"source_type": "person", "source_norm": "alice", "target_type": "person", "target_norm": "a. smith", "relationship_type": "LINKED_TO", "evidence_id": "EVD-A2", "description": "Mirror A->B"},
                    {"source_type": "person", "source_norm": "a. smith", "target_type": "person", "target_norm": "alice", "relationship_type": "LINKED_TO", "evidence_id": "EVD-A2", "description": "Mirror B->A"},
                ],
            )
            db.commit()

        # Verify default API response hides noise, deduplicates mirror LINKED_TO, omits fake % on direct links, exposes supporting events & case isolation
        res = client.get("/api/cases/C-CONN-A/graph?include_evidence=false&include_cooccurrence=false").json()
        labels = [n["data"]["label"] for n in res["nodes"]]
        assert "UNKNOWN" not in labels
        assert "SecretBob" not in labels
        assert not any(c["source_label"] == "D001" and c["target_label"] == "D001" for c in res["connections"])
        linked_edges = [c for c in res["connections"] if c["relationship_type"] == "LINKED_TO"]
        assert len(linked_edges) == 1

        comm = next(c for c in res["connections"] if c["relationship_type"] == "COMMUNICATED_WITH")
        assert comm["relationship"] == "Called / Messaged"
        assert comm["confidence"] is None  # No fake percentage!
        assert comm["confidence_basis"] == "direct_record"
        assert comm["supporting_evidence_ids"] == ["EVD-A1"]
        assert len(comm["supporting_events"]) == 1
        assert "Alice called" in comm["supporting_events"][0]["description"]

        pm = next(c for c in res["connections"] if c["relationship_type"] == "POSSIBLE_MATCH")
        assert pm["confidence"] == 0.82
        assert pm["confidence_basis"] == "calibrated_similarity"

        # Filter by relationship_type and evidence_id
        only_ev2 = client.get("/api/cases/C-CONN-A/graph?include_evidence=false&evidence_id=EVD-A2").json()
        assert all("EVD-A2" in c["supporting_evidence_ids"] for c in only_ev2["connections"])
        only_comm = client.get("/api/cases/C-CONN-A/graph?include_evidence=false&relationship_type=COMMUNICATED_WITH").json()
        assert len(only_comm["connections"]) == 1

        # Co-occurrence hidden count reported properly
        assert res["stats"]["hidden_cooccurrence_count"] > 0
        with_cooc = client.get("/api/cases/C-CONN-A/graph?include_evidence=false&include_cooccurrence=true").json()
        cooc_edges = [c for c in with_cooc["connections"] if c["relationship_type"] == "MENTIONED_TOGETHER"]
        assert cooc_edges and cooc_edges[0]["confidence"] is None
        assert cooc_edges[0]["confidence_basis"] == "unverified_cooccurrence"
    finally:
        cleanup()


def _write_deterministic_synthetic_wav(out_wav: Path, duration_s: float = 2.0, sample_rate: int = 16000) -> bool:
    """Write a deterministic 16 kHz mono 16-bit PCM multi-tone WAV fixture (no OS SAPI dependency).

    Used strictly for format identification, FFmpeg transcoding, error-path, and mocked-Whisper
    pipeline tests; does NOT represent spoken speech or validate real Whisper accuracy.
    """
    import math
    import struct

    num_samples = int(duration_s * sample_rate)
    frames = bytearray()
    for i in range(num_samples):
        t = i / float(sample_rate)
        # Modulated dual-tone envelope to produce realistic non-silent PCM samples deterministically
        env = 0.5 + 0.5 * math.sin(2.0 * math.pi * 2.0 * t)
        val = env * (0.6 * math.sin(2.0 * math.pi * 320.0 * t) + 0.4 * math.sin(2.0 * math.pi * 640.0 * t))
        sample = max(-32767, min(32767, int(val * 12000.0)))
        frames.extend(struct.pack("<h", sample))
    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(bytes(frames))
    return out_wav.exists() and out_wav.stat().st_size > 1000


def test_audio_formats_ffmpeg_extraction_failure_modes_and_transcript_pipeline(tmp_path: Path, monkeypatch) -> None:
    ffmpeg = resolve_tool_binary("ffmpeg")
    assert ffmpeg, "Local FFmpeg required for audio/video extraction verification."

    wav_src = tmp_path / "speech_test.wav"
    assert _write_deterministic_synthetic_wav(wav_src)
    orig_wav_sha = hashlib.sha256(wav_src.read_bytes()).hexdigest()

    mp3_src = tmp_path / "speech_test.mp3"
    m4a_src = tmp_path / "speech_test.m4a"
    mp4_src = tmp_path / "speech_clip.mp4"
    subprocess.run([ffmpeg, "-y", "-i", str(wav_src), "-codec:a", "libmp3lame", "-qscale:a", "4", str(mp3_src)], capture_output=True, check=True)
    subprocess.run([ffmpeg, "-y", "-i", str(wav_src), "-codec:a", "aac", str(m4a_src)], capture_output=True, check=True)
    subprocess.run(
        [ffmpeg, "-y", "-f", "lavfi", "-i", "color=c=navy:s=320x240:d=3", "-i", str(wav_src), "-shortest", "-c:v", "mpeg4", "-c:a", "aac", str(mp4_src)],
        capture_output=True,
        check=True,
    )

    # 1. File identification checks (no false extension mismatch on m4a!)
    assert identify_file(wav_src, "speech_test.wav").detected_format == "wav"
    assert identify_file(mp3_src, "speech_test.mp3").detected_format == "mp3"
    m4a_ident = identify_file(m4a_src, "speech_test.m4a")
    assert m4a_ident.detected_format in {"m4a", "mp4"}
    assert m4a_ident.extension_mismatch is False
    assert identify_file(mp4_src, "speech_clip.mp4").detected_format == "mp4"

    # 2. Missing Whisper weights reported explicitly (never silent empty "Successfully analysed"!)
    settings = RuntimeSettings(extraction_timeout_seconds=45)
    assert find_valid_whisper_model_dir(tmp_path / "empty_whisper") is None
    monkeypatch.setattr(audio_mod, "MODELS_DIR", tmp_path / "no_models")

    a_res = AudioExtractor().extract(wav_src, identify_file(wav_src, "speech_test.wav"), settings)
    assert a_res.status == "Partially analysed"
    assert a_res.metadata["transcription_status"] == "missing_model_weights"
    assert "model.bin" in str(a_res.metadata["transcription_error"])
    assert hashlib.sha256(wav_src.read_bytes()).hexdigest() == orig_wav_sha

    v_work = tmp_path / "vid_work" / "speech_clip.mp4"
    v_work.parent.mkdir()
    v_work.write_bytes(mp4_src.read_bytes())
    v_res = VideoExtractor().extract(v_work, identify_file(v_work, "speech_clip.mp4"), settings)
    assert v_res.metadata["audio_extraction_status"] == "extracted"
    assert (v_work.parent / "extracted_audio.wav").exists()
    assert v_res.metadata["transcription_status"] == "missing_model_weights"

    # 3. Corrupted WAV fails explicitly
    bad_wav = tmp_path / "bad.wav"
    bad_wav.write_bytes(b"RIFF\x10\x00\x00\x00WAVEcorrupted_bytes")
    bad_res = AudioExtractor().extract(bad_wav, identify_file(bad_wav, "bad.wav"), settings)
    assert bad_res.status == "Corrupted"
    assert bad_res.metadata["transcription_status"] == "audio_extraction_failed"

    # 4. Simulated corrupt Whisper model weights -> transcription_failed surfaced honestly (NOT swallowed)
    fake_model_dir = tmp_path / "models_bad" / "whisper" / "tiny-broken"
    fake_model_dir.mkdir(parents=True)
    (fake_model_dir / "model.bin").write_bytes(b"not-a-valid-model")
    (fake_model_dir / "config.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(audio_mod, "MODELS_DIR", tmp_path / "models_bad")
    f_res = AudioExtractor().extract(wav_src, identify_file(wav_src, "speech_test.wav"), settings)
    assert f_res.metadata["transcription_status"] == "transcription_failed"
    assert len(f_res.errors) >= 1

    # 5. End-to-end transcript-to-entity/timeline/connection wiring test using mocked WhisperModel stub
    # (Verifies downstream integration code ONLY — does NOT claim real Whisper inference ran!)
    class _FakeSeg:
        def __init__(self, start, end, text):
            self.start, self.end, self.text = start, end, text

    class _FakeInfo:
        language = "en"

    captured_transcribe_kwargs: list[dict[str, object]] = []

    class _FakeWhisperModel:
        def __init__(self, *_a, **_kw):
            pass

        def transcribe(self, *_a, **kwargs):
            captured_transcribe_kwargs.append(dict(kwargs))
            return (
                [_FakeSeg(0.0, 3.8, "Contact Vikram Nair at +91-9820111222 near Gate 4 Warehouse.")],
                _FakeInfo(),
            )

    fake_mod = types.ModuleType("faster_whisper")
    fake_mod.WhisperModel = _FakeWhisperModel  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "faster_whisper", fake_mod)

    m_res = AudioExtractor().extract(wav_src, identify_file(wav_src, "speech_test.wav"), settings)
    assert m_res.status == "Successfully analysed"
    assert captured_transcribe_kwargs and captured_transcribe_kwargs[0].get("beam_size") == 5
    assert captured_transcribe_kwargs[0].get("vad_filter") is True
    assert m_res.metadata["transcription_status"] == "completed"
    assert m_res.metadata["transcript_language"] == "en"
    assert m_res.metadata["transcript_segments"] == 1
    assert "transcript_segments_detail" not in m_res.extracted_text  # Clean text, no raw Python repr!
    assert any(e.event_type == "audio_transcript_segment" for e in m_res.events)
    assert any(ent.entity_type == "phone" and "9820111222" in ent.normalized_value for ent in m_res.entities)
    assert hashlib.sha256(wav_src.read_bytes()).hexdigest() == orig_wav_sha
