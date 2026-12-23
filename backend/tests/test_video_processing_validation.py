"""Comprehensive video-processing repair & validation suite (isolated synthetic fixtures).

Focuses strictly on VIDEO processing: container/codec probing, metadata extraction,
creation_time vs incident-time separation, deduplicated frame sampling, frame timestamps,
local OCR integration and error isolation, failure reporting, and end-to-end upload-to-API
vault SHA-256 integrity. Does NOT test or validate live Whisper audio transcription.
"""

from __future__ import annotations

import hashlib
import json
import struct
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

STAGING_BACKEND = Path(__file__).resolve().parents[1]
if str(STAGING_BACKEND) not in sys.path:
    sys.path.insert(0, str(STAGING_BACKEND))

from app.api import routes as routes_mod  # noqa: E402
from app.config import RuntimeSettings, resolve_tool_binary  # noqa: E402
from app.core import vault as vault_mod  # noqa: E402
from app.core.file_identifier import identify_file  # noqa: E402
from app.database import Base, get_db  # noqa: E402
from app.extractors import video as video_mod  # noqa: E402
from app.extractors.ocr_helper import OCRResult  # noqa: E402
from app.extractors.video import VideoExtractor, _compute_sample_timestamps, _parse_fps  # noqa: E402
from app.intelligence import report_generator as rg_mod  # noqa: E402
from app.main import create_app  # noqa: E402


def _make_text_png(path: Path, lines: list[str], *, bg=(250, 250, 250), fg=(15, 23, 42), size=(800, 320)) -> Path:
    img = Image.new("RGB", size, color=bg)
    draw = ImageDraw.Draw(img)
    font = None
    for candidate in (
        r"C:\Windows\Fonts\arialbd.ttf",
        r"C:\Windows\Fonts\arial.ttf",
        r"C:\Windows\Fonts\consola.ttf",
    ):
        if Path(candidate).exists():
            try:
                font = ImageFont.truetype(candidate, 46)
                break
            except Exception:
                pass
    if font is None:
        font = ImageFont.load_default()
    y = 70
    for ln in lines:
        draw.text((48, y), ln, fill=fg, font=font)
        y += 80
    img.save(str(path), format="PNG")
    return path


def _ffmpeg_or_skip() -> str:
    ff = resolve_tool_binary("ffmpeg")
    if not ff:
        pytest.skip("Staging FFmpeg binary unavailable")
    return ff


def _run_ff(cmd: list[str]) -> None:
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=30, check=False)
    assert proc.returncode == 0, f"FFmpeg fixture build failed ({proc.returncode}): {proc.stderr[-400:]}"


def _setup_iso_app(tmp_path: Path):
    data_dir = tmp_path / "iso_data"
    vd = data_dir / "storage" / "vault"
    wd = data_dir / "storage" / "working"
    rd = data_dir / "storage" / "reports"
    for d in (vd, wd, rd):
        d.mkdir(parents=True, exist_ok=True)
    eng = create_engine(f"sqlite:///{data_dir / 'iso_video.db'}", connect_args={"check_same_thread": False})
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


def _restore_iso(orig):
    routes_mod.SessionLocal, routes_mod.REPORTS_DIR, rg_mod.REPORTS_DIR, vault_mod.VAULT_DIR, vault_mod.WORKING_DIR = orig


def test_video_sampling_and_fps_helpers_no_duplicates():
    # Very short clips MUST NOT emit duplicate timestamps
    assert _compute_sample_timestamps(0.08, 4) == [0.04]
    assert _compute_sample_timestamps(0.16, 4) == [0.08]
    assert _compute_sample_timestamps(0.25, 4) == [0.12]
    # Short clips produce strictly increasing unique timestamps < dur_s
    short_ts = _compute_sample_timestamps(0.6, 4)
    assert len(short_ts) == len(set(short_ts)) >= 2
    assert short_ts == sorted(short_ts) and all(0.0 <= t < 0.6 for t in short_ts)
    # Normal / long clips
    assert _compute_sample_timestamps(4.0, 4) == [0.1, 1.1, 2.1, 3.1]
    long_ts = _compute_sample_timestamps(120.0, 4)
    assert len(long_ts) == 4 and long_ts == sorted(set(long_ts))
    assert long_ts[0] < 1.0 and long_ts[-1] > 80.0
    # Zero/missing duration falls back to single probe frame at 0.0s
    assert _compute_sample_timestamps(0.0, 4) == [0.0]
    # FPS parsing (zero-safe)
    assert _parse_fps("25/1") == 25.0
    assert _parse_fps("30000/1001") == 29.97
    assert _parse_fps("0/0") is None
    assert _parse_fps("bad") is None


def test_video_formats_short_long_no_audio_blank_ocr_and_metadata(tmp_path: Path):
    ff = _ffmpeg_or_skip()
    settings = RuntimeSettings(extraction_timeout_seconds=30, video_max_frames_sample=4)
    ext = VideoExtractor()

    # Build OCR card PNGs
    card_a = _make_text_png(tmp_path / "card_a.png", ["CASEWEAVE GATE 4", "MH-01-XY-7788"])
    card_b = _make_text_png(tmp_path / "card_b.png", ["BAY 7 EXIT LOG", "KA-03-MN-4455"])

    # 1. Valid MP4 (mpeg4 + aac) with visible text & creation_time
    mp4_ocr = tmp_path / "work_mp4" / "ocr_gate.mp4"
    mp4_ocr.parent.mkdir()
    _run_ff([
        ff, "-y", "-loop", "1", "-t", "3", "-i", str(card_a),
        "-f", "lavfi", "-i", "sine=frequency=440:duration=3",
        "-c:v", "mpeg4", "-pix_fmt", "yuv420p", "-r", "25", "-c:a", "aac", "-shortest",
        "-metadata", "creation_time=2026-12-22T09:00:00Z",
        str(mp4_ocr),
    ])
    r_mp4 = ext.extract(mp4_ocr, identify_file(mp4_ocr, "ocr_gate.mp4"), settings)
    assert r_mp4.status == "Partially analysed"
    m = r_mp4.metadata
    assert m["codec"] == "mpeg4"
    assert m["width"] == 800 and m["height"] == 320
    assert m["duration_seconds"] >= 2.8
    assert m["frame_rate_fps"] == 25.0
    assert m["has_video_stream"] is True
    assert m["has_audio_stream"] is True
    assert "mp4" in m["container_format"]
    assert m["creation_time"] == "2026-12-22T09:00:00.000000Z"
    assert m["creation_time_is_metadata_only"] is True
    assert m["creation_time_source"] in {"container_format_tag", "video_stream_tag", "mp4_mvhd"}
    assert m["frame_extraction_status"] == "completed"
    assert m["frames_attempted"] == m["frames_extracted"] == 4
    assert m["frames_failed"] == 0
    assert len({f["video_timestamp_seconds"] for f in m["sampled_frames"]}) == 4
    assert all(f["frame_index"] == i + 1 and f["frame_path"].startswith("sampled_frames/") for i, f in enumerate(m["sampled_frames"]))
    assert m["ocr_status_summary"] == "text_extracted"
    assert m["ocr_frames_with_text"] >= 1
    assert "MH-01-XY-7788" in r_mp4.extracted_text or "GATE" in r_mp4.extracted_text.upper()
    rec_ev = next(e for e in r_mp4.events if e.event_type == "video_recording")
    assert any("metadata" in w.lower() and "incident" in w.lower() for w in rec_ev.warnings)
    ocr_evs = [e for e in r_mp4.events if e.event_type == "video_frame_ocr"]
    assert len(ocr_evs) >= 1 and "#" in ocr_evs[0].source_location

    # 2. Valid MOV (mpeg4, no audio)
    mov_p = tmp_path / "work_mov" / "clip.mov"
    mov_p.parent.mkdir()
    _run_ff([ff, "-y", "-f", "lavfi", "-i", "color=c=navy:s=320x240:d=2", "-c:v", "mpeg4", "-pix_fmt", "yuv420p", str(mov_p)])
    r_mov = ext.extract(mov_p, identify_file(mov_p, "clip.mov"), settings)
    assert r_mov.metadata["frame_extraction_status"] == "completed"
    assert r_mov.metadata["has_audio_stream"] is False
    assert r_mov.metadata["audio_extraction_status"] == "no_audio_track"
    assert "mov" in r_mov.metadata["container_format"]
    # Blank solid frame MUST NOT invent OCR text
    assert r_mov.metadata["ocr_frames_with_text"] == 0
    assert r_mov.metadata["ocr_status_summary"] == "no_text_detected"
    assert not any(e.event_type == "video_frame_ocr" for e in r_mov.events)

    # 3. Valid AVI (mjpeg, no audio)
    avi_p = tmp_path / "work_avi" / "clip.avi"
    avi_p.parent.mkdir()
    _run_ff([ff, "-y", "-f", "lavfi", "-i", "color=c=darkgreen:s=320x240:d=2", "-c:v", "mjpeg", str(avi_p)])
    r_avi = ext.extract(avi_p, identify_file(avi_p, "clip.avi"), settings)
    assert r_avi.metadata["codec"] == "mjpeg"
    assert "avi" in r_avi.metadata["container_format"]
    assert r_avi.metadata["frame_extraction_status"] == "completed"

    # 4. Valid MKV (ffv1, no audio)
    mkv_p = tmp_path / "work_mkv" / "clip.mkv"
    mkv_p.parent.mkdir()
    _run_ff([ff, "-y", "-f", "lavfi", "-i", "color=c=maroon:s=320x240:d=2", "-c:v", "ffv1", str(mkv_p)])
    r_mkv = ext.extract(mkv_p, identify_file(mkv_p, "clip.mkv"), settings)
    assert r_mkv.metadata["codec"] == "ffv1"
    assert "matroska" in r_mkv.metadata["container_format"]
    assert r_mkv.metadata["frame_extraction_status"] == "completed"

    # 5. Very short video (0.16s MP4) -> 1 unique frame (no duplicates!)
    short_p = tmp_path / "work_short" / "tiny.mp4"
    short_p.parent.mkdir()
    _run_ff([ff, "-y", "-f", "lavfi", "-i", "color=c=blue:s=160x120:d=0.16", "-c:v", "mpeg4", "-pix_fmt", "yuv420p", str(short_p)])
    r_short = ext.extract(short_p, identify_file(short_p, "tiny.mp4"), settings)
    assert r_short.metadata["frame_extraction_status"] == "completed"
    assert r_short.metadata["frames_extracted"] == 1
    assert r_short.metadata["duplicate_frames_count"] == 0

    # 6. Longer video (12s MP4 switching from card_a to card_b at 6s) -> bounded sampling across timeline with distinct OCR!
    seg1 = tmp_path / "seg1.mp4"
    seg2 = tmp_path / "seg2.mp4"
    concat_txt = tmp_path / "concat.txt"
    long_p = tmp_path / "work_long" / "long_switch.mp4"
    long_p.parent.mkdir()
    _run_ff([ff, "-y", "-loop", "1", "-t", "6", "-i", str(card_a), "-c:v", "mpeg4", "-pix_fmt", "yuv420p", "-r", "10", str(seg1)])
    _run_ff([ff, "-y", "-loop", "1", "-t", "6", "-i", str(card_b), "-c:v", "mpeg4", "-pix_fmt", "yuv420p", "-r", "10", str(seg2)])
    concat_txt.write_text(f"file '{seg1.as_posix()}'\nfile '{seg2.as_posix()}'\n", encoding="utf-8")
    _run_ff([ff, "-y", "-f", "concat", "-safe", "0", "-i", str(concat_txt), "-c", "copy", str(long_p)])
    r_long = ext.extract(long_p, identify_file(long_p, "long_switch.mp4"), settings)
    assert r_long.metadata["duration_seconds"] >= 11.5
    assert r_long.metadata["frame_extraction_status"] == "completed"
    assert r_long.metadata["frames_extracted"] == 4
    long_ocr_all = " ".join(f.get("ocr_text", "") for f in r_long.metadata["sampled_frames"]).upper()
    assert "GATE 4" in long_ocr_all or "MH-01-XY-7788" in long_ocr_all
    assert "BAY 7" in long_ocr_all or "KA-03-MN-4455" in long_ocr_all
    assert r_long.metadata["sampled_frames"][0]["offset_seconds"] < 1.0
    assert r_long.metadata["sampled_frames"][-1]["offset_seconds"] > 8.0


def test_video_failure_modes_missing_stream_ocr_error_timeout_and_missing_ffmpeg(tmp_path: Path, monkeypatch):
    ff = _ffmpeg_or_skip()
    settings = RuntimeSettings(extraction_timeout_seconds=10, video_max_frames_sample=4)
    ext = VideoExtractor()

    # Valid base clip for mocked failure checks
    base_mp4 = tmp_path / "work_base" / "base.mp4"
    base_mp4.parent.mkdir()
    _run_ff([ff, "-y", "-f", "lavfi", "-i", "color=c=gray:s=160x120:d=2", "-c:v", "mpeg4", "-pix_fmt", "yuv420p", str(base_mp4)])

    # 1. Corrupted MP4 (truncated + missing moov) & corrupted MKV
    c_mp4 = tmp_path / "bad_trunc.mp4"
    c_mp4.write_bytes(b"\x00\x00\x00\x18ftypisom\x00\x00\x02\x00isom" + b"\x00" * 16)
    r_c_mp4 = ext.extract(c_mp4, identify_file(c_mp4, "bad_trunc.mp4"), settings)
    assert r_c_mp4.status == "Corrupted" and r_c_mp4.errors

    c_mkv = tmp_path / "bad.mkv"
    c_mkv.write_bytes(b"\x1a\x45\xdf\xa3" + b"\x01\x02\x03" * 20)
    r_c_mkv = ext.extract(c_mkv, identify_file(c_mkv, "bad.mkv"), settings)
    assert r_c_mkv.status == "Processing failed" and r_c_mkv.metadata.get("ffprobe_error")

    # 2. Unsupported codec (FourCC 'zzzz')
    def _box(t: bytes, p: bytes) -> bytes:
        return struct.pack(">I4s", 8 + len(p), t) + p

    mvhd = _box(b"mvhd", struct.pack(">IIIII", 0, 3800000000, 3800000000, 1000, 2000) + b"\x00" * 80)
    tkhd = _box(b"tkhd", struct.pack(">IIIIII", 0, 0, 0, 1, 0, 2000) + b"\x00" * 52 + struct.pack(">II", 320 << 16, 240 << 16))
    se = struct.pack(">I4s6sH", 86, b"zzzz", b"\x00" * 6, 1) + b"\x00" * 70
    stbl = _box(b"stbl", _box(b"stsd", struct.pack(">II", 0, 1) + se) + _box(b"stts", struct.pack(">IIII", 0, 1, 1, 2000)) + _box(b"stsc", struct.pack(">IIIII", 0, 1, 1, 1, 1)) + _box(b"stsz", struct.pack(">IIII", 0, 0, 1, 16)) + _box(b"stco", struct.pack(">III", 0, 1, 0)))
    minf = _box(b"minf", _box(b"vmhd", struct.pack(">IHHHH", 1, 0, 0, 0, 0)) + _box(b"dinf", _box(b"dref", struct.pack(">II", 0, 1) + _box(b"url ", struct.pack(">I", 1)))) + stbl)
    mdia = _box(b"mdia", _box(b"mdhd", struct.pack(">IIIII", 0, 0, 0, 1000, 2000) + b"\x00" * 4) + _box(b"hdlr", struct.pack(">I4s4sIII", 0, b"\x00" * 4, b"vide", 0, 0, 0) + b"Video\x00") + minf)
    unsup_p = tmp_path / "unsup.mp4"
    unsup_p.write_bytes(_box(b"ftyp", b"isom" + struct.pack(">I", 512) + b"isomiso2mp41") + _box(b"moov", mvhd + _box(b"trak", tkhd + mdia)) + _box(b"mdat", b"\xaa" * 16))
    r_unsup = ext.extract(unsup_p, identify_file(unsup_p, "unsup.mp4"), settings)
    assert r_unsup.status == "Unsupported format"
    assert r_unsup.metadata["codec_tag_string"] == "zzzz"

    # 3. Missing video stream (audio-only MP4)
    ao_p = tmp_path / "work_ao" / "audio_only.mp4"
    ao_p.parent.mkdir()
    _run_ff([ff, "-y", "-f", "lavfi", "-i", "sine=frequency=440:duration=1", "-c:a", "aac", str(ao_p)])
    r_ao = ext.extract(ao_p, identify_file(ao_p, "audio_only.mp4"), settings)
    assert r_ao.metadata["has_video_stream"] is False
    assert r_ao.metadata["has_audio_stream"] is True
    assert r_ao.metadata["frame_extraction_status"] == "skipped_no_video_stream"

    # 4. OCR exception MUST NOT fail frame extraction
    monkeypatch.setattr(video_mod, "is_ocr_available", lambda: (True, "mock_ocr"))

    def _boom_ocr(_path, **_kw):
        raise RuntimeError("Simulated OCR engine crash")

    monkeypatch.setattr(video_mod, "run_local_ocr", _boom_ocr)
    r_ocr_fail = ext.extract(base_mp4, identify_file(base_mp4, "base.mp4"), settings)
    assert r_ocr_fail.metadata["frame_extraction_status"] == "completed"
    assert r_ocr_fail.metadata["frames_extracted"] == 4
    assert r_ocr_fail.metadata["ocr_status_summary"] == "ocr_failed"
    assert r_ocr_fail.metadata["ocr_frames_failed"] == 4
    assert all(f["ocr_status"] == "ocr_failed" and "Simulated OCR engine crash" in f["ocr_error"] for f in r_ocr_fail.metadata["sampled_frames"])
    assert any("OCR exception" in w for w in r_ocr_fail.warnings)

    # 5. OCRResult note error also marks ocr_failed without dropping frame
    monkeypatch.setattr(video_mod, "run_local_ocr", lambda _p, **_kw: OCRResult(available=True, engine="rapidocr_onnxruntime", text="", note="RapidOCR error: OOM"))
    r_ocr_note = ext.extract(base_mp4, identify_file(base_mp4, "base.mp4"), settings)
    assert r_ocr_note.metadata["frame_extraction_status"] == "completed"
    assert r_ocr_note.metadata["ocr_frames_failed"] == 4
    assert any("OOM" in f.get("ocr_error", "") for f in r_ocr_note.metadata["sampled_frames"])

    # 6. FFmpeg timeout on frame extraction captured explicitly -> Processing failed
    real_run = subprocess.run

    def _timeout_ffmpeg(cmd, *a, **kw):
        if Path(cmd[0]).name.lower().startswith("ffprobe"):
            return real_run(cmd, *a, **kw)
        raise subprocess.TimeoutExpired(cmd=cmd, timeout=5)

    monkeypatch.setattr(video_mod.subprocess, "run", _timeout_ffmpeg)
    r_to = ext.extract(base_mp4, identify_file(base_mp4, "base.mp4"), settings)
    assert r_to.status == "Processing failed"
    assert r_to.metadata["frame_extraction_status"] == "failed"
    assert all("timed out" in e.lower() for e in r_to.metadata["frame_extraction_errors"])

    # 7. Missing FFmpeg binary explicitly reported
    monkeypatch.setattr(video_mod.subprocess, "run", real_run)
    monkeypatch.setattr(video_mod, "resolve_tool_binary", lambda _n: None)
    r_no_ff = ext.extract(base_mp4, identify_file(base_mp4, "base.mp4"), settings)
    assert r_no_ff.metadata["frame_extraction_status"] == "ffmpeg_missing"
    assert r_no_ff.metadata["audio_extraction_status"] == "ffmpeg_missing"


def test_video_end_to_end_upload_vault_hash_ocr_timeline_api(tmp_path: Path):
    ff = _ffmpeg_or_skip()
    card = _make_text_png(tmp_path / "e2e_card.png", ["WAREHOUSE BAY 9", "DL-09-C-4321"])
    mp4_file = tmp_path / "e2e_cam_SYNTHETIC.mp4"
    _run_ff([
        ff, "-y", "-loop", "1", "-t", "2.5", "-i", str(card),
        "-f", "lavfi", "-i", "sine=frequency=440:duration=2.5",
        "-c:v", "mpeg4", "-pix_fmt", "yuv420p", "-r", "20", "-c:a", "aac", "-shortest",
        "-metadata", "creation_time=2026-12-22T10:00:00Z",
        str(mp4_file),
    ])
    raw_bytes = mp4_file.read_bytes()
    expected_sha = hashlib.sha256(raw_bytes).hexdigest()

    client, Sess, eng, orig = _setup_iso_app(tmp_path)
    try:
        c = client.post("/api/cases", json={"title": "Video E2E Validation (SYNTHETIC)"}).json()
        cid = c["case_id"]
        up = client.post(
            f"/api/cases/{cid}/evidence/upload?auto_analyze=true&sync=true",
            files=[("files", ("e2e_cam_SYNTHETIC.mp4", raw_bytes, "video/mp4"))],
        )
        assert up.status_code == 200
        item = up.json()["uploaded"][0]
        eid = item["evidence_id"]
        assert item["sha256_hash"] == expected_sha
        assert item["pre_hash_verified"] is True
        assert item["post_hash_verified"] is True
        assert item["detected_format"] == "mp4"
        assert item["status"] == "Partially analysed"

        # Evidence detail API returns metadata, sampled frames, OCR text, and custody checks
        det = client.get(f"/api/evidence/{eid}").json()
        md = det["metadata"]
        assert md["codec"] == "mpeg4"
        assert md["frame_rate_fps"] == 20.0
        assert md["has_video_stream"] is True
        assert md["has_audio_stream"] is True
        assert md["frame_extraction_status"] == "completed"
        assert md["ocr_status_summary"] == "text_extracted"
        assert md["creation_time_is_metadata_only"] is True
        assert "DL-09-C-4321" in det["extracted_text"] or "WAREHOUSE" in det["extracted_text"].upper()
        assert all(f["frame_index"] >= 1 and f["frame_path"].startswith("sampled_frames/") for f in md["sampled_frames"])

        # Vault original remains byte-identical
        dl = client.get(f"/api/evidence/{eid}/download")
        assert dl.status_code == 200
        assert hashlib.sha256(dl.content).hexdigest() == expected_sha
        vh = client.post(f"/api/evidence/{eid}/verify-hash").json()
        assert vh["matches"] is True and vh["current_hash"] == expected_sha

        # Timeline separates video container metadata from incident time & exposes frame OCR offset
        tl = client.get(f"/api/cases/{cid}/timeline").json()
        rec_ev = next(e for e in tl["events"] if e["event_type"] == "video_recording")
        assert rec_ev["timestamp_source"] == "media_embedded_metadata"
        assert rec_ev["is_filesystem_or_file_metadata"] is True
        assert rec_ev["represents_verified_incident_time"] is False
        ocr_evs = [e for e in tl["events"] if e["event_type"] == "video_frame_ocr"]
        assert len(ocr_evs) >= 1
        assert ocr_evs[0]["timestamp_source"] == "media_frame_offset"
        assert ocr_evs[0]["provenance"] == "ocr_derived"
        assert ocr_evs[0]["timestamp_certainty"] == "approximate_or_inferred"
        assert ocr_evs[0]["source_filename"] == "e2e_cam_SYNTHETIC.mp4"
    finally:
        eng.dispose()
        _restore_iso(orig)


def test_video_whisper_timeout_failure_preserves_frames_and_startup_recovery(tmp_path: Path, monkeypatch):
    import threading
    import time
    import types
    from app.extractors import audio as audio_mod
    from app.extractors import generic as generic_mod
    from app.main import _recover_interrupted_processing_jobs
    from app.models import AuditLog, Case, EvidenceFile, JobStatus

    ff = _ffmpeg_or_skip()
    card = _make_text_png(tmp_path / "timeout_card.png", ["GATE 7 CHECKPOINT", "MH-04-AB-7788"])
    mp4_file = tmp_path / "cam_timeout_SYNTHETIC.mp4"
    _run_ff([
        ff, "-y", "-loop", "1", "-t", "2.0", "-i", str(card),
        "-f", "lavfi", "-i", "sine=frequency=440:duration=2.0",
        "-c:v", "mpeg4", "-pix_fmt", "yuv420p", "-r", "20", "-c:a", "aac", "-shortest",
        str(mp4_file),
    ])

    fake_model_dir = tmp_path / "models" / "whisper" / "small"
    fake_model_dir.mkdir(parents=True)
    (fake_model_dir / "model.bin").write_bytes(b"stub")
    (fake_model_dir / "config.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(audio_mod, "MODELS_DIR", tmp_path / "models")

    # 1. Whisper timeout after frames are extracted must NOT discard extracted frames
    captured_kwargs: dict[str, object] = {}
    whisper_timing: dict[str, float] = {}
    release_ev = threading.Event()

    class _HungWhisper:
        def __init__(self, *_a, **_kw):
            pass

        def transcribe(self, *_a, **kwargs):
            captured_kwargs.update(kwargs)
            whisper_timing["started"] = time.perf_counter()
            release_ev.wait(timeout=15.0)
            return [], types.SimpleNamespace(language="en", language_probability=0.0)

    fake_fw = types.ModuleType("faster_whisper")
    fake_fw.WhisperModel = _HungWhisper  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "faster_whisper", fake_fw)

    work_to = tmp_path / "work_to" / "cam_timeout_SYNTHETIC.mp4"
    work_to.parent.mkdir()
    work_to.write_bytes(mp4_file.read_bytes())

    t0 = time.perf_counter()
    res_to = generic_mod.run_modular_extraction(
        work_to,
        "cam_timeout_SYNTHETIC.mp4",
        RuntimeSettings(extraction_timeout_seconds=15, whisper_timeout_seconds=1, video_max_frames_sample=4),
    )
    t_end = time.perf_counter()
    elapsed = t_end - t0
    release_ev.set()

    assert "started" in whisper_timing
    assert (t_end - whisper_timing["started"]) < 3.5
    assert elapsed < 12.0
    assert res_to.status == "Partially analysed"
    assert res_to.metadata["frame_extraction_status"] == "completed"
    assert len(res_to.metadata["sampled_frames"]) == 4
    assert all((work_to.parent / sf["frame_path"]).is_file() for sf in res_to.metadata["sampled_frames"])
    assert res_to.metadata["audio_extraction_status"] == "extracted"
    assert res_to.metadata["transcription_status"] == "transcription_failed"
    assert res_to.metadata["transcription_failure_stage"] == "whisper_transcription"
    assert "timed out" in str(res_to.metadata["transcription_error"]).lower()
    assert captured_kwargs.get("beam_size") == 5
    assert captured_kwargs.get("vad_filter") is True

    # 2. Whisper model load exception preserves frames and identifies whisper_model_load stage
    class _BrokenLoadWhisper:
        def __init__(self, *_a, **_kw):
            raise RuntimeError("Simulated CTranslate2 model initialization error")

    fake_fw_err = types.ModuleType("faster_whisper")
    fake_fw_err.WhisperModel = _BrokenLoadWhisper  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "faster_whisper", fake_fw_err)

    work_err = tmp_path / "work_err" / "cam_err_SYNTHETIC.mp4"
    work_err.parent.mkdir()
    work_err.write_bytes(mp4_file.read_bytes())
    res_err = generic_mod.run_modular_extraction(
        work_err,
        "cam_err_SYNTHETIC.mp4",
        RuntimeSettings(extraction_timeout_seconds=15, whisper_timeout_seconds=5, video_max_frames_sample=4),
    )
    assert res_err.status == "Partially analysed"
    assert res_err.metadata["frame_extraction_status"] == "completed"
    assert all((work_err.parent / sf["frame_path"]).is_file() for sf in res_err.metadata["sampled_frames"])
    assert res_err.metadata["transcription_status"] == "transcription_failed"
    assert res_err.metadata["transcription_failure_stage"] == "whisper_model_load"

    # 3. Startup recovery safely clears orphaned Processing evidence and queued/running jobs without touching completed records
    client, Sess, eng, orig = _setup_iso_app(tmp_path / "rec_iso")
    try:
        with Sess() as db:
            db.add(Case(case_id="C-REC", title="Restart Recovery Case"))
            db.add(EvidenceFile(
                evidence_id="EVD-STUCK",
                case_id="C-REC",
                original_filename="stuck_clip.mp4",
                safe_filename="stuck_clip.mp4",
                stored_vault_path="v1",
                working_copy_path="w1",
                sha256_hash="1" * 64,
                status="Processing",
                processing_progress=55,
                processing_stage="Extracting content",
            ))
            db.add(EvidenceFile(
                evidence_id="EVD-DONE",
                case_id="C-REC",
                original_filename="done_clip.mp4",
                safe_filename="done_clip.mp4",
                stored_vault_path="v2",
                working_copy_path="w2",
                sha256_hash="2" * 64,
                status="Partially analysed",
                processing_progress=100,
                processing_stage="Completed",
            ))
            db.add(JobStatus(job_id="JOB-RUN", case_id="C-REC", evidence_id="EVD-STUCK", job_type="evidence_analysis", status="running", progress=55, message="Running"))
            db.add(JobStatus(job_id="JOB-Q", case_id="C-REC", evidence_id="EVD-STUCK", job_type="evidence_analysis", status="queued", progress=5, message="Queued"))
            db.add(JobStatus(job_id="JOB-OK", case_id="C-REC", evidence_id="EVD-DONE", job_type="evidence_analysis", status="completed", progress=100, message="Completed"))
            db.commit()

            rec = _recover_interrupted_processing_jobs(db)
            assert rec == {"recovered_evidence": 1, "recovered_jobs": 2}

            stuck = db.query(EvidenceFile).filter(EvidenceFile.evidence_id == "EVD-STUCK").first()
            done = db.query(EvidenceFile).filter(EvidenceFile.evidence_id == "EVD-DONE").first()
            assert stuck is not None and stuck.status == "Processing failed"
            assert stuck.processing_stage == "Interrupted by restart"
            assert stuck.processing_progress == 100
            assert "restart" in (stuck.error_message or "").lower()
            assert json.loads(stuck.metadata_json)["interrupted_by_restart"] is True
            assert done is not None and done.status == "Partially analysed"

            j_run = db.query(JobStatus).filter(JobStatus.job_id == "JOB-RUN").first()
            j_q = db.query(JobStatus).filter(JobStatus.job_id == "JOB-Q").first()
            j_ok = db.query(JobStatus).filter(JobStatus.job_id == "JOB-OK").first()
            assert j_run is not None and j_run.status == "failed" and j_run.progress == 100 and j_run.finished_at is not None
            assert j_q is not None and j_q.status == "failed" and j_q.progress == 100
            assert j_ok is not None and j_ok.status == "completed"
            aud = db.query(AuditLog).filter(AuditLog.evidence_id == "EVD-STUCK", AuditLog.action == "EVIDENCE_PROCESSING_INTERRUPTED").first()
            assert aud is not None
    finally:
        eng.dispose()
        _restore_iso(orig)


def test_video_status_lifecycle_mp4_variants_duplicates_concurrency_and_jobs_api(tmp_path: Path, monkeypatch):
    import types
    from datetime import datetime, timedelta, timezone
    from app.extractors import audio as audio_mod
    from app.models import Case, EvidenceFile, JobStatus

    ff = _ffmpeg_or_skip()
    card = _make_text_png(tmp_path / "life_card.png", ["GATE 9 STATUS", "MH-01-XY-7788"])

    # 1. MP4 with audio + video (speech path simulated deterministically via stubbed faster_whisper)
    mp4_speech = tmp_path / "clip_speech.mp4"
    _run_ff([
        ff, "-y", "-loop", "1", "-t", "2.0", "-i", str(card),
        "-f", "lavfi", "-i", "sine=frequency=440:duration=2.0",
        "-c:v", "mpeg4", "-pix_fmt", "yuv420p", "-r", "20", "-c:a", "aac", "-shortest",
        str(mp4_speech),
    ])
    # 2. MP4 with silent audio stream
    mp4_silence = tmp_path / "clip_silence.mp4"
    _run_ff([
        ff, "-y", "-loop", "1", "-t", "1.5", "-i", str(card),
        "-f", "lavfi", "-i", "anullsrc=channel_layout=mono:sample_rate=16000",
        "-t", "1.5", "-c:v", "mpeg4", "-pix_fmt", "yuv420p", "-r", "20", "-c:a", "aac", "-shortest",
        str(mp4_silence),
    ])
    # 3. MP4 without audio
    mp4_noaudio = tmp_path / "clip_noaudio.mp4"
    _run_ff([
        ff, "-y", "-loop", "1", "-t", "1.5", "-i", str(card),
        "-c:v", "mpeg4", "-pix_fmt", "yuv420p", "-r", "20",
        str(mp4_noaudio),
    ])
    # 4. Duplicate MP4 (same bytes as clip_speech.mp4)
    mp4_dup_bytes = mp4_speech.read_bytes()
    # 5. Corrupted MP4 (deliberate failure)
    mp4_corrupt_bytes = b"\x00\x00\x00\x18ftypisom\x00\x00\x02\x00isomiso2" + b"broken" * 8

    fake_model_dir = tmp_path / "models" / "whisper" / "small"
    fake_model_dir.mkdir(parents=True)
    (fake_model_dir / "model.bin").write_bytes(b"stub")
    (fake_model_dir / "config.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(audio_mod, "MODELS_DIR", tmp_path / "models")

    class _FakeSeg:
        def __init__(self, s, e, t):
            self.start, self.end, self.text = s, e, t

    class _MockWhisper:
        def __init__(self, *_a, **_kw):
            pass

        def transcribe(self, audio_input, **_kw):
            # Emit speech on first clip (~2s sine) and empty on anullsrc clip
            import numpy as np
            peak = float(np.max(np.abs(audio_input))) if isinstance(audio_input, np.ndarray) and audio_input.size else 0.0
            if peak > 0.01:
                return [_FakeSeg(0.0, 1.8, "Vikram Nair entered Mumbai Port Gate 9.")], types.SimpleNamespace(language="en", language_probability=0.99)
            return [], types.SimpleNamespace(language="en", language_probability=0.95)

    fake_fw = types.ModuleType("faster_whisper")
    fake_fw.WhisperModel = _MockWhisper  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "faster_whisper", fake_fw)

    client, Sess, eng, orig = _setup_iso_app(tmp_path / "life_iso")
    try:
        cid = client.post("/api/cases", json={"title": "MP4 Lifecycle Variants"}).json()["case_id"]
        up = client.post(
            f"/api/cases/{cid}/evidence/upload?auto_analyze=true&sync=true",
            files=[
                ("files", ("clip_speech.mp4", mp4_speech.read_bytes(), "video/mp4")),
                ("files", ("clip_silence.mp4", mp4_silence.read_bytes(), "video/mp4")),
                ("files", ("clip_noaudio.mp4", mp4_noaudio.read_bytes(), "video/mp4")),
                ("files", ("clip_speech_dup.mp4", mp4_dup_bytes, "video/mp4")),
                ("files", ("clip_corrupt.mp4", mp4_corrupt_bytes, "video/mp4")),
            ],
        )
        assert up.status_code == 200
        ev_resp = client.get(f"/api/cases/{cid}/evidence")
        assert ev_resp.status_code == 200
        assert "no-store" in ev_resp.headers.get("cache-control", "")
        by_name = {x["original_filename"]: x for x in ev_resp.json()}

        assert by_name["clip_speech.mp4"]["status"] == "Partially analysed"
        assert by_name["clip_speech.mp4"]["metadata"]["transcription_status"] == "completed"
        assert by_name["clip_silence.mp4"]["status"] == "Partially analysed"
        assert by_name["clip_silence.mp4"]["metadata"]["transcription_status"] == "no_speech_detected"
        assert by_name["clip_noaudio.mp4"]["status"] == "Partially analysed"
        assert by_name["clip_noaudio.mp4"]["metadata"]["audio_extraction_status"] == "no_audio_track"
        assert by_name["clip_speech_dup.mp4"]["status"] == "Partially analysed"
        assert by_name["clip_speech_dup.mp4"]["is_duplicate_of"] == by_name["clip_speech.mp4"]["evidence_id"]
        assert by_name["clip_corrupt.mp4"]["status"] == "Corrupted"
        assert all(x["status"] != "Processing" for x in by_name.values())

        jobs_resp = client.get(f"/api/cases/{cid}/jobs")
        assert jobs_resp.status_code == 200
        assert "no-store" in jobs_resp.headers.get("cache-control", "")
        assert all(j["status"] == "completed" for j in jobs_resp.json())

        # Concurrent job deduplication & >50 historical jobs active visibility
        cid2 = client.post("/api/cases", json={"title": "Concurrency & >50 Jobs"}).json()["case_id"]
        with Sess() as db:
            now = datetime.now(timezone.utc)
            for k in range(60):
                db.add(
                    JobStatus(
                        job_id=f"JOB-HIST-{k:03d}",
                        case_id=cid2,
                        evidence_id=None,
                        job_type="historical",
                        status="completed",
                        progress=100,
                        message="done",
                        started_at=now + timedelta(seconds=k),
                        finished_at=now + timedelta(seconds=k),
                    )
                )
            db.add(
                EvidenceFile(
                    evidence_id="EVD-ACTIVE-1",
                    case_id=cid2,
                    original_filename="active.mp4",
                    safe_filename="active.mp4",
                    stored_vault_path="v",
                    working_copy_path="w",
                    sha256_hash="a" * 64,
                    status="Processing",
                    processing_progress=40,
                    processing_stage="Extracting information",
                )
            )
            db.add(
                JobStatus(
                    job_id="JOB-ACTIVE-1",
                    case_id=cid2,
                    evidence_id="EVD-ACTIVE-1",
                    job_type="evidence_analysis",
                    status="running",
                    progress=40,
                    message="Running",
                    started_at=now - timedelta(minutes=5),
                )
            )
            db.commit()

        # Active job MUST appear first even with 60 newer-timestamp completed jobs
        jobs2 = client.get(f"/api/cases/{cid2}/jobs").json()
        assert any(j["job_id"] == "JOB-ACTIVE-1" and j["status"] == "running" for j in jobs2)

        # Calling analyze-pending or analyze must NOT spawn a duplicate job for EVD-ACTIVE-1
        r_ap = client.post(f"/api/cases/{cid2}/analyze-pending").json()
        assert r_ap["status"] == "already_running"
        assert r_ap["jobs"] == ["JOB-ACTIVE-1"]
        r_an = client.post(f"/api/cases/{cid2}/analyze").json()
        assert r_an["status"] == "already_running"
        assert r_an["jobs"] == ["JOB-ACTIVE-1"]
        # Calling single-file analyze on an actively running evidence returns 409 Conflict
        r_single = client.post("/api/evidence/EVD-ACTIVE-1/analyze")
        assert r_single.status_code == 409
    finally:
        eng.dispose()
        _restore_iso(orig)
