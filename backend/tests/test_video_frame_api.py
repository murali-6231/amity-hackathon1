"""Security and integration tests for GET /api/evidence/{evidence_id}/frames/{frame_file}."""

from __future__ import annotations

import hashlib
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
from app.config import resolve_tool_binary  # noqa: E402
from app.core import vault as vault_mod  # noqa: E402
from app.database import Base, get_db  # noqa: E402
from app.intelligence import report_generator as rg_mod  # noqa: E402
from app.main import create_app  # noqa: E402
from app.models import EvidenceFile  # noqa: E402


def _setup_iso(tmp_path: Path):
    d = tmp_path / "data"
    vd, wd, rd = d / "storage" / "vault", d / "storage" / "working", d / "storage" / "reports"
    for p in (vd, wd, rd):
        p.mkdir(parents=True, exist_ok=True)
    eng = create_engine(f"sqlite:///{d / 'frame_api.db'}", connect_args={"check_same_thread": False})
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


def _make_video_with_text(tmp_path: Path) -> bytes:
    ff = resolve_tool_binary("ffmpeg")
    if not ff:
        pytest.skip("Staging FFmpeg unavailable")
    card = tmp_path / "card.png"
    img = Image.new("RGB", (640, 260), color=(248, 250, 252))
    draw = ImageDraw.Draw(img)
    font = ImageFont.truetype(r"C:\Windows\Fonts\arialbd.ttf", 40) if Path(r"C:\Windows\Fonts\arialbd.ttf").exists() else ImageFont.load_default()
    draw.text((36, 80), "FRAME API MH-01-XY-7788", fill=(15, 23, 42), font=font)
    img.save(str(card), format="PNG")
    out_mp4 = tmp_path / "clip_frame_api.mp4"
    proc = subprocess.run(
        [
            ff, "-y", "-loop", "1", "-t", "2", "-i", str(card),
            "-c:v", "mpeg4", "-pix_fmt", "yuv420p", "-r", "20",
            "-metadata", "creation_time=2026-12-22T11:00:00Z", str(out_mp4),
        ],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr[-300:]
    return out_mp4.read_bytes()


def test_video_frame_api_serving_ownership_and_security(tmp_path: Path):
    raw_mp4 = _make_video_with_text(tmp_path)
    expected_sha = hashlib.sha256(raw_mp4).hexdigest()
    client, Sess, eng, orig = _setup_iso(tmp_path)
    try:
        cid = client.post("/api/cases", json={"title": "Frame API Security Test"}).json()["case_id"]
        up = client.post(
            f"/api/cases/{cid}/evidence/upload?auto_analyze=true&sync=true",
            files=[
                ("files", ("clip_a.mp4", raw_mp4, "video/mp4")),
                ("files", ("clip_b.mp4", raw_mp4, "video/mp4")),
            ],
        )
        assert up.status_code == 200
        uploaded = {it["original_filename"]: it for it in up.json()["uploaded"]}
        eid_a = uploaded["clip_a.mp4"]["evidence_id"]
        eid_b = uploaded["clip_b.mp4"]["evidence_id"]

        det_a = client.get(f"/api/evidence/{eid_a}").json()
        frames_a = det_a["metadata"]["sampled_frames"]
        assert len(frames_a) >= 1
        fname = frames_a[0]["frame_file"]

        # 1. Valid PNG served inline with no-store cache header
        ok = client.get(f"/api/evidence/{eid_a}/frames/{fname}")
        assert ok.status_code == 200
        assert ok.headers["content-type"] == "image/png"
        assert ok.content.startswith(b"\x89PNG\r\n\x1a\n")
        assert hashlib.sha256(ok.content).hexdigest().startswith(frames_a[0]["frame_sha256"])
        assert "no-store" in ok.headers.get("cache-control", "")

        # 2. Nonexistent evidence ID -> 404
        assert client.get(f"/api/evidence/EVD-DOESNOTEXIST/frames/{fname}").status_code == 404

        # 3. Unregistered frame filename / fake valid-pattern frame -> 404
        assert client.get(f"/api/evidence/{eid_a}/frames/frame_99_99.00s.png").status_code == 404

        # 4. Path traversal & invalid filenames blocked (never leak arbitrary files!)
        for bad in ("../clip_a.mp4", "..\\clip_a.mp4", "secret.txt", "frame_01_0.10s.jpg", "..%2Fclip_a.mp4", "sub/frame_01_0.10s.png"):
            resp = client.get(f"/api/evidence/{eid_a}/frames/{bad}")
            assert resp.status_code in {400, 403, 404, 422}, f"Unexpected {resp.status_code} for {bad}"

        # 5. Cross-evidence ownership check: file placed on disk for clip_b cannot be fetched unless registered in clip_b
        db = Sess()
        try:
            ef_b = db.query(EvidenceFile).filter(EvidenceFile.evidence_id == eid_b).first()
            assert ef_b is not None
            rogue = Path(ef_b.working_copy_path).parent / "sampled_frames" / "frame_77_1.00s.png"
            rogue.parent.mkdir(parents=True, exist_ok=True)
            rogue.write_bytes(ok.content)
        finally:
            db.close()
        assert client.get(f"/api/evidence/{eid_b}/frames/frame_77_1.00s.png").status_code == 404

        # 6. Non-PNG / corrupted bytes at registered frame path -> 404
        db = Sess()
        try:
            ef_a = db.query(EvidenceFile).filter(EvidenceFile.evidence_id == eid_a).first()
            assert ef_a is not None
            target_png = Path(ef_a.working_copy_path).parent / "sampled_frames" / fname
            saved_bytes = target_png.read_bytes()
            target_png.write_bytes(b"NOT_A_PNG")
        finally:
            db.close()
        assert client.get(f"/api/evidence/{eid_a}/frames/{fname}").status_code == 404

        # 7. Missing frame on disk -> 404
        target_png.unlink()
        assert client.get(f"/api/evidence/{eid_a}/frames/{fname}").status_code == 404
        target_png.write_bytes(saved_bytes)

        # 8. Empty working_copy_path returns clean 404 (never falls back to CWD)
        db = Sess()
        try:
            ef_b2 = db.query(EvidenceFile).filter(EvidenceFile.evidence_id == eid_b).first()
            assert ef_b2 is not None
            orig_wpath = ef_b2.working_copy_path
            ef_b2.working_copy_path = ""
            db.commit()
        finally:
            db.close()
        assert client.get(f"/api/evidence/{eid_b}/frames/{fname}").status_code == 404
        db = Sess()
        try:
            ef_b2 = db.query(EvidenceFile).filter(EvidenceFile.evidence_id == eid_b).first()
            assert ef_b2 is not None
            ef_b2.working_copy_path = orig_wpath
            db.commit()
        finally:
            db.close()

        # 9. Original vault video remains bit-for-bit intact
        vh = client.post(f"/api/evidence/{eid_a}/verify-hash").json()
        assert vh["matches"] is True and vh["current_hash"] == expected_sha
    finally:
        eng.dispose()
        _restore(orig)
