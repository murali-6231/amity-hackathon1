"""Comprehensive test suite for CASEWEAVE v2 (isolated on test storage)."""

from __future__ import annotations

import io
import json
import os
import shutil
import sqlite3
import struct
import sys
import tempfile
import wave
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import openpyxl
import pytest
from docx import Document as DocxDocument
from fastapi.testclient import TestClient
from PIL import Image
from PIL.TiffImagePlugin import IFDRational
from pptx import Presentation
from pypdf import PdfReader, PdfWriter
from reportlab.pdfgen import canvas


TEST_V2_DATA_DIR = Path(tempfile.mkdtemp(prefix="caseweave_v2_test_"))
os.environ["CASEWEAVE_V2_DATA_DIR"] = str(TEST_V2_DATA_DIR)

V2_BACKEND_DIR = Path(__file__).resolve().parents[2] / "backend"
if str(V2_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(V2_BACKEND_DIR))

from app.core.errors import ArchiveSecurityError  # noqa: E402
from app.core.security import ensure_safe_child_path  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as tc:
        yield tc
    shutil.rmtree(TEST_V2_DATA_DIR, ignore_errors=True)


def _pdf(text: str, password: str | None = None) -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    c.drawString(50, 750, text)
    c.showPage()
    c.save()
    if not password:
        return buf.getvalue()
    buf.seek(0)
    r = PdfReader(buf)
    w = PdfWriter()
    for p in r.pages:
        w.add_page(p)
    w.encrypt(password)
    out = io.BytesIO()
    w.write(out)
    return out.getvalue()


def _docx(text: str) -> bytes:
    d = DocxDocument()
    d.add_paragraph(text)
    b = io.BytesIO()
    d.save(b)
    return b.getvalue()


def _xlsx() -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["timestamp", "caller", "callee", "location"])
    ws.append(["2026-12-20T18:10:00+05:30", "+91-9811122233", "+91-9844455566", "Harbor Warehouse"])
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def _pptx() -> bytes:
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[1])
    s.shapes.title.text = "2026-12-20T18:05:00+05:30 Gate Briefing"
    s.placeholders[1].text = "Vehicle KA-01-AB-9999 logged."
    b = io.BytesIO()
    prs.save(b)
    return b.getvalue()


def _exif_jpg() -> bytes:
    img = Image.new("RGB", (200, 150), color=(30, 50, 90))
    exif = Image.Exif()
    exif[0x010F], exif[0x0110], exif[0x9003] = "TestCam", "T-1", "2026:12:20 18:15:00"
    exif[0x8825] = {1: "N", 2: (IFDRational(12, 1), IFDRational(58, 1), IFDRational(0, 1)), 3: "E", 4: (IFDRational(77, 1), IFDRational(35, 1), IFDRational(0, 1))}
    b = io.BytesIO()
    img.save(b, format="JPEG", exif=exif.tobytes())
    return b.getvalue()


def _wav() -> bytes:
    b = io.BytesIO()
    with wave.open(b, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(8000)
        wf.writeframes(struct.pack("<h", 800) * 4000)
    return b.getvalue()


def _mp4() -> bytes:
    """Return a valid playable synthetic MP4 when local FFmpeg is available, else header-only fallback."""
    import subprocess
    from app.config import resolve_tool_binary

    ffmpeg_bin = resolve_tool_binary("ffmpeg")
    if ffmpeg_bin:
        out_mp4 = TEST_V2_DATA_DIR / "tmp_valid_synth.mp4"
        proc = subprocess.run(
            [
                ffmpeg_bin, "-y",
                "-f", "lavfi", "-i", "color=c=navy:s=160x120:d=1",
                "-f", "lavfi", "-i", "sine=frequency=440:duration=1",
                "-c:v", "mpeg4", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest",
                str(out_mp4),
            ],
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
        if proc.returncode == 0 and out_mp4.exists() and out_mp4.stat().st_size > 200:
            return out_mp4.read_bytes()
    mvhd = struct.pack(">IIIIII", 0, 3880000000, 3880000000, 1000, 4000, 0) + b"\x00" * 76
    mvhd_box = struct.pack(">I4s", 8 + len(mvhd), b"mvhd") + mvhd
    moov_box = struct.pack(">I4s", 8 + len(mvhd_box), b"moov") + mvhd_box
    ftyp_box = struct.pack(">I4s4sI", 16, b"ftyp", b"isom", 512)
    return ftyp_box + moov_box


def _sqlite_browser() -> bytes:
    p = TEST_V2_DATA_DIR / "tmp_hist.sqlite"
    conn = sqlite3.connect(p)
    conn.execute("CREATE TABLE urls (id INTEGER PRIMARY KEY, url TEXT, title TEXT)")
    conn.execute("CREATE TABLE visits (id INTEGER PRIMARY KEY, url INTEGER, visit_time INTEGER)")
    conn.execute("INSERT INTO urls VALUES (1, 'https://harbor.example/gate', 'Harbor Gate')")
    conn.execute("INSERT INTO visits VALUES (1, 1, 13410727800000000)")
    conn.commit()
    conn.close()
    return p.read_bytes()


def test_clean_start_no_forced_demo_and_health(client: TestClient):
    assert client.get("/api/cases").json() == []
    h = client.get("/api/health").json()
    assert h["status"] == "ok"
    assert h["bind_port"] == 8001
    assert "optional_tools" in h


def test_user_created_case_upload_analyze_search_and_report(client: TestClient):
    # Step 1: User creates their own investigation
    c1 = client.post("/api/cases", json={"title": "Harbor Cargo Inquiry", "case_reference": "FIR-2026-88", "description": "User-created case"}).json()
    cid = c1["case_id"]

    # Create a second independent case to ensure zero cross-case mixing
    c2 = client.post("/api/cases", json={"title": "Unrelated Office Audit"}).json()
    cid2 = c2["case_id"]

    # Step 2: Upload mixed batch WITHOUT auto_analyze (folder relative path included!)
    inner_pdf = _pdf("2026-12-20T18:18:00+05:30 Inner archive memo mentioning Harbor Warehouse and KA-01-AB-9999")
    zip_buf = io.BytesIO()
    with zipfile.ZipFile(zip_buf, "w") as zf:
        zf.writestr("sub/archive_memo.pdf", inner_pdf)
        zf.writestr("sub/photo.jpg", _exif_jpg())

    telegram_json = json.dumps({"messages": [{"date": "2026-12-20T18:12:00+05:30", "from": "Kiran Rao", "text": ["Truck ", {"type": "plain", "text": "KA-01-AB-9999"}, " arrived at Harbor Warehouse."]}]}).encode()
    sms_xml = b"<?xml version='1.0'?><smses><sms address='+91-9811122233' date='1797770700000' body='Gate unlocked' /></smses>"

    files = [
        ("files", ("Exports/WhatsApp/chat.txt", b"[20/12/2026, 18:08:00] Kiran Rao: Calling +91-9811122233 from Harbor Warehouse\n", "text/plain")),
        ("files", ("cdr.xlsx", _xlsx(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")),
        ("files", ("brief.pptx", _pptx(), "application/vnd.openxmlformats-officedocument.presentationml.presentation")),
        ("files", ("notes.docx", _docx("2026-12-20T18:11:00+05:30 Guard spoke with K. Rao"), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")),
        ("files", ("statement.pdf", _pdf("2026-12-20T18:15:00+05:30 GPS fix near Harbor Warehouse (12.96670, 77.58330)"), "application/pdf")),
        ("files", ("locked.pdf", _pdf("Secret", password="secret"), "application/pdf")),
        ("files", ("photo.jpg", _exif_jpg(), "image/jpeg")),
        ("files", ("audio.wav", _wav(), "audio/wav")),
        ("files", ("video.mp4", _mp4(), "video/mp4")),
        ("files", ("corrupt.mp4", b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42\x00\x00\x00\x20moovBAD", "video/mp4")),
        ("files", ("History.sqlite", _sqlite_browser(), "application/octet-stream")),
        ("files", ("bundle.zip", zip_buf.getvalue(), "application/zip")),
        ("files", ("telegram.json", telegram_json, "application/json")),
        ("files", ("sms.xml", sms_xml, "application/xml")),
        ("files", ("bad.json", b"{invalid: [1, 2", "application/json")),
        ("files", ("empty.bin", b"", "application/octet-stream")),
        ("files", ("unknown.dat", b"\xCA\xFE\xBA\xBE\x00\x01RAW_DATA", "application/octet-stream")),
        ("files", ("spoofed.png", _pdf("Disguised PDF"), "image/png")),
        ("files", ("chat_dup.txt", b"[20/12/2026, 18:08:00] Kiran Rao: Calling +91-9811122233 from Harbor Warehouse\n", "text/plain")),
    ]

    up = client.post(f"/api/cases/{cid}/evidence/upload?auto_analyze=false", files=files)
    assert up.status_code == 200
    up_data = up.json()
    assert len(up_data["uploaded"]) == 19
    assert up_data["errors"] == []
    assert any(it["original_relative_path"] == "Exports/WhatsApp/chat.txt" for it in up_data["uploaded"])

    # Step 3: Trigger explicit Analyse Evidence (analyze-pending)
    an = client.post(f"/api/cases/{cid}/analyze-pending?sync=true")
    assert an.status_code == 200
    assert an.json()["processed"] == 19

    ev_list = client.get(f"/api/cases/{cid}/evidence").json()
    by_name = {e["original_filename"]: e for e in ev_list}
    assert by_name["chat.txt"]["status"] == "Successfully analysed"
    assert by_name["locked.pdf"]["status"] == "Encrypted"
    assert by_name["corrupt.mp4"]["status"] == "Corrupted"
    assert by_name["bad.json"]["status"] == "Partially analysed"
    assert by_name["empty.bin"]["status"] == "Partially analysed"
    assert by_name["unknown.dat"]["status"] == "Unsupported format"
    assert by_name["audio.wav"]["status"] == "Partially analysed"
    assert by_name["video.mp4"]["status"] == "Partially analysed"
    if by_name["video.mp4"]["metadata"].get("frame_extraction_status") == "completed":
        assert by_name["video.mp4"]["metadata"].get("sampled_frames_count", 0) >= 1
        assert by_name["video.mp4"]["metadata"].get("audio_extraction_status") == "extracted"
        assert by_name["video.mp4"]["metadata"].get("extracted_audio_bytes", 0) > 44
    assert by_name["spoofed.png"]["extension_mismatch"] is True
    assert by_name["spoofed.png"]["detected_format"] == "pdf"
    assert by_name["chat_dup.txt"]["is_duplicate_of"] == by_name["chat.txt"]["evidence_id"]

    # Step 4: Verify Summary, Timeline, Entities, Connections, Anomalies, and Search come strictly from USER evidence
    summary = client.get(f"/api/cases/{cid}/summary").json()
    assert summary["counts"]["files_total"] == 19
    assert summary["counts"]["events_total"] >= 10
    assert summary["counts"]["entities_total"] >= 4
    assert summary["is_demo"] is False

    search = client.get(f"/api/cases/{cid}/search?q=Harbor Warehouse").json()
    assert search["total_hits"] >= 3
    assert any(h["filename"] == "chat.txt" for h in search["file_hits"])

    # Case 2 remains completely isolated and empty
    c2_sum = client.get(f"/api/cases/{cid2}/summary").json()
    assert c2_sum["counts"]["files_total"] == 0
    assert client.get(f"/api/cases/{cid2}/search?q=Harbor").json()["total_hits"] == 0

    # Step 5: Generate PDF report from user's uploaded evidence
    rep = client.post(f"/api/cases/{cid}/reports/generate").json()
    pdf_resp = client.get(rep["download_url"])
    assert pdf_resp.status_code == 200
    assert pdf_resp.content.startswith(b"%PDF-")


def test_many_files_concurrent_uploads_and_archive_safety(client: TestClient):
    c = client.post("/api/cases", json={"title": "High-Volume Batch & Safety Test"}).json()
    cid = c["case_id"]

    # Path traversal archive check
    base = TEST_V2_DATA_DIR / "safe_dir"
    base.mkdir(exist_ok=True)
    with pytest.raises(ArchiveSecurityError):
        ensure_safe_child_path(base, "../evil.exe")

    # 22 simultaneous / batched files
    def _post_batch(batch_idx: int):
        batch = [
            ("files", (f"file_{batch_idx}_{j}.txt", f"2026-12-20T19:{j:02d}:00Z Batch {batch_idx} item {j}".encode(), "text/plain"))
            for j in range(5)
        ]
        return client.post(f"/api/cases/{cid}/evidence/upload?auto_analyze=true&sync=true", files=batch)

    with ThreadPoolExecutor(max_workers=4) as pool:
        resps = list(pool.map(_post_batch, range(5)))
    assert all(r.status_code == 200 for r in resps)
    assert len(client.get(f"/api/cases/{cid}/evidence").json()) == 25
    assert (TEST_V2_DATA_DIR / "logs" / "caseweave_v2.log").exists()


def test_large_file_malformed_csv_zipbomb_and_demo_isolation(client: TestClient):
    # Create clean user case
    uc = client.post("/api/cases", json={"title": "User Isolation & Edge Cases"}).json()
    uid = uc["case_id"]

    # Large 6 MB text log upload (streaming)
    large_log = (b"2026-12-20T15:00:00Z Device check OK\n" * 170_000)
    assert len(large_log) > 5 * 1024 * 1024

    # Zip bomb
    zb = io.BytesIO()
    with zipfile.ZipFile(zb, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("zeros.txt", b"0" * (12 * 1024 * 1024))

    # Malformed CSV (unclosed quote + ragged columns)
    bad_csv = b'timestamp,caller,callee\n2026-12-20T15:05:00Z,"unclosed_quote,123\n2026-12-20T15:06:00Z,9811122233\n'

    res = client.post(
        f"/api/cases/{uid}/evidence/upload?auto_analyze=true&sync=true",
        files=[
            ("files", ("large_device.log", large_log, "text/plain")),
            ("files", ("ragged.csv", bad_csv, "text/csv")),
            ("files", ("zipbomb.zip", zb.getvalue(), "application/zip")),
        ],
    )
    assert res.status_code == 200
    by_name = {x["original_filename"]: x for x in res.json()["uploaded"]}
    assert by_name["large_device.log"]["status"] == "Successfully analysed"
    assert by_name["ragged.csv"]["status"] == "Partially analysed"
    assert by_name["zipbomb.zip"]["status"] == "Processing failed"

    # Enforce upload size limit cleanly
    client.patch("/api/settings", json={"max_upload_mb": 1})
    too_big = client.post(
        f"/api/cases/{uid}/evidence/upload?auto_analyze=false",
        files=[("files", ("oversized.bin", b"X" * (1024 * 1024 + 512), "application/octet-stream"))],
    ).json()
    assert len(too_big["errors"]) == 1
    client.patch("/api/settings", json={"max_upload_mb": 500})

    # Seed optional demo case and confirm user case remains uncontaminated
    demo = client.post("/api/demo/seed").json()
    assert demo["case_id"] == "CW-DEMO-001"
    user_ev = client.get(f"/api/cases/{uid}/evidence").json()
    assert all(not e["is_synthetic"] for e in user_ev)
    assert len(user_ev) == 3

    # External AI endpoint rejected (strict localhost-only privacy)
    bad_ai = client.patch("/api/settings", json={"ollama_base_url": "https://cloud.ai.example"})
    assert bad_ai.status_code == 422


def test_upgraded_formats_and_honest_partial_statuses(client: TestClient):
    import plistlib

    c = client.post("/api/cases", json={"title": "Upgraded Extractors & Honest Statuses"}).json()
    cid = c["case_id"]

    empty_docx = _docx("")
    corrupt_jpg = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00\xff\xdaTRUNCATED"
    plist_bin = plistlib.dumps({"Device": "Phone-X", "IMEI": "356938035643888", "LastSync": "2026-12-20T19:15:00Z"}, fmt=plistlib.FMT_BINARY)
    jsonl_bytes = b'{"timestamp":"2026-12-20T19:16:00Z","ip":"10.10.1.5","event":"Login"}\n{"timestamp":"2026-12-20T19:17:00Z","ip":"10.10.1.6","event":"Logout"}\n'
    ghdr = struct.pack("<IHHIIII", 0xA1B2C3D4, 2, 4, 0, 0, 65535, 1)
    pkt = b"GET /check HTTP/1.1\r\nHost: 10.10.1.5\r\n\r\n"
    pcap_bytes = ghdr + struct.pack("<IIII", 1797774600, 0, len(pkt), len(pkt)) + pkt
    har_bytes = json.dumps({"log": {"entries": [{"startedDateTime": "2026-12-20T19:18:00Z", "serverIPAddress": "10.10.1.5", "request": {"method": "GET", "url": "https://check.local/api"}}]}}).encode()

    files = [
        ("files", ("blank.docx", empty_docx, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")),
        ("files", ("corrupt.jpg", corrupt_jpg, "image/jpeg")),
        ("files", ("info.plist", plist_bin, "application/octet-stream")),
        ("files", ("stream.jsonl", jsonl_bytes, "application/json")),
        ("files", ("trace.pcap", pcap_bytes, "application/octet-stream")),
        ("files", ("net.har", har_bytes, "application/json")),
        ("files", ("rar_archive.rar", b"Rar!\x1a\x07\x01\x00RAW", "application/octet-stream")),
    ]
    res = client.post(f"/api/cases/{cid}/evidence/upload?auto_analyze=true&sync=true", files=files)
    assert res.status_code == 200
    by_name = {x["original_filename"]: x for x in res.json()["uploaded"]}

    assert by_name["blank.docx"]["status"] == "Partially analysed"
    assert by_name["corrupt.jpg"]["status"] == "Corrupted"
    assert by_name["info.plist"]["detected_format"] == "plist"
    assert by_name["info.plist"]["status"] == "Successfully analysed"
    assert by_name["stream.jsonl"]["detected_format"] == "json"
    assert by_name["stream.jsonl"]["extension_mismatch"] is False
    assert by_name["stream.jsonl"]["status"] == "Successfully analysed"
    assert by_name["trace.pcap"]["detected_format"] == "pcap"
    assert by_name["trace.pcap"]["status"] == "Partially analysed"
    assert by_name["net.har"]["detected_format"] == "json"
    assert by_name["net.har"]["extension_mismatch"] is False
    assert by_name["rar_archive.rar"]["detected_format"] == "rar"
    assert by_name["rar_archive.rar"]["status"] == "Unsupported format"


