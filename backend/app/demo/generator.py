"""Optional synthetic demonstration case generator (CW-DEMO-001) for CASEWEAVE v2."""

from __future__ import annotations

import io
import math
import struct
import wave

from PIL import Image, ImageDraw
from PIL.TiffImagePlugin import IFDRational
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas
from sqlalchemy.orm import Session

from ..config import RuntimeSettings
from ..core.audit import record_audit
from ..core.vault import EvidenceVault
from ..intelligence.case_pipeline import correlate_case, process_evidence_file
from ..models import Case, EvidenceFile


DEMO_CASE_ID = "CW-DEMO-001"


def seed_synthetic_demo_case(db: Session, settings: RuntimeSettings, *, actor: str = "Demo Seeder") -> Case:
    existing = db.query(Case).filter(Case.case_id == DEMO_CASE_ID).first()
    if existing:
        return existing

    case_obj = Case(
        case_id=DEMO_CASE_ID,
        title="Mall Theft Investigation [SYNTHETIC DEMO]",
        case_reference="SYNTHETIC-DEMO-2026",
        description="Optional synthetic demonstration case showing multi-format extraction, timeline reconstruction, and contradiction detection.",
        lead_investigator="Demo Investigator",
        status="active",
        is_demo=True,
    )
    db.add(case_obj)
    db.commit()
    record_audit(db, actor=actor, action="DEMO_CASE_CREATED", case_id=DEMO_CASE_ID, details={"synthetic": True}, commit=True)

    # Build synthetic files cleanly in memory
    wa = (
        "[20/12/2026, 19:32:10] Arjun Mehta: [SYNTHETIC] Reaching Central Mall Loading Bay B2 in vehicle MH-12-XY-4821.\n"
        "[20/12/2026, 19:46:05] Vikram Nair: [SYNTHETIC] Gate code ACC-7721. Phone +91-9822011223.\n"
        "[20/12/2026, 20:14:22] Arjun Mehta: [SYNTHETIC] Parked at Central Mall Loading Bay B2. Call +91-9876543210.\n"
    ).encode("utf-8")

    cdr = (
        "timestamp,caller,callee,duration_sec,imei,cell_tower,location,notes\n"
        "2026-12-20T19:30:15+05:30,+91-9876543210,+91-9822011223,48,356938035643809,TOWER-CM-01,Central Mall Perimeter,SYNTHETIC call\n"
        "2026-12-20T20:13:50+05:30,+91-9876543210,+91-9900112233,19,356938035643809,TOWER-CM-02,Central Mall Loading Bay B2,SYNTHETIC call\n"
    ).encode("utf-8")

    gps = (
        "timestamp,device_id,vehicle_reg,latitude,longitude,location,speed_kmh,notes\n"
        "2026-12-20T19:45:00+05:30,DEV-GPS-4821,MH-12-XY-4821,18.52040,73.85670,Central Mall Loading Bay B2,12,SYNTHETIC GPS\n"
        "2026-12-20T20:15:00+05:30,DEV-GPS-4821,MH-12-XY-4821,18.71500,73.98200,North Highway Toll Plaza,68,SYNTHETIC contradictory GPS 25 km north\n"
    ).encode("utf-8")

    img = Image.new("RGB", (640, 400), color=(18, 28, 46))
    ImageDraw.Draw(img).text((40, 80), "SYNTHETIC PHOTO - CENTRAL MALL LOADING BAY B2", fill=(245, 158, 11))
    exif = Image.Exif()
    exif[0x010F], exif[0x0110], exif[0x9003] = "SyntheticCam", "SC-2026", "2026:12:20 20:14:10"
    exif[0x8825] = {1: "N", 2: (IFDRational(18, 1), IFDRational(31, 1), IFDRational(1344, 100)), 3: "E", 4: (IFDRational(73, 1), IFDRational(51, 1), IFDRational(2412, 100))}
    jpg_buf = io.BytesIO()
    img.save(jpg_buf, format="JPEG", exif=exif.tobytes(), quality=85)

    pdf_buf = io.BytesIO()
    c = canvas.Canvas(pdf_buf, pagesize=A4)
    c.setAuthor("Guard Ramesh Patel (SYNTHETIC)")
    c.drawString(50, 760, "SYNTHETIC SECURITY INCIDENT BRIEF - CW-DEMO-001")
    c.drawString(50, 730, "2026-12-20T20:14:00+05:30 - Vehicle MH-12-XY-4821 observed at Central Mall Loading Bay B2 (18.52040, 73.85670).")
    c.showPage()
    c.save()

    wav_buf = io.BytesIO()
    with wave.open(wav_buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(16000)
        wf.writeframes(b"".join(struct.pack("<h", int(3000 * math.sin(2 * math.pi * 440 * i / 16000))) for i in range(16000)))

    corrupt_mp4 = b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom\x00\x00\x00\x20moovTRUNCATED"

    items = [
        ("whatsapp_chat_SYNTHETIC.txt", wa),
        ("cdr_records_SYNTHETIC.csv", cdr),
        ("gps_tracker_SYNTHETIC.csv", gps),
        ("loading_bay_photo_SYNTHETIC.jpg", jpg_buf.getvalue()),
        ("security_incident_brief_SYNTHETIC.pdf", pdf_buf.getvalue()),
        ("guard_voice_note_SYNTHETIC.wav", wav_buf.getvalue()),
        ("corrupted_cctv_clip_SYNTHETIC.mp4", corrupt_mp4),
    ]

    for idx, (fname, data) in enumerate(items, start=1):
        ev_id = f"EVD-DEMO-{idx:03d}"
        vi = EvidenceVault.ingest_local_stream(io.BytesIO(data), filename=fname, case_id=DEMO_CASE_ID, evidence_id=ev_id, max_upload_bytes=settings.max_upload_bytes)
        ef = EvidenceFile(
            evidence_id=ev_id,
            case_id=DEMO_CASE_ID,
            original_filename=fname,
            original_relative_path=fname,
            safe_filename=str(vi["safe_filename"]),
            stored_vault_path=str(vi["stored_vault_path"]),
            working_copy_path=str(vi["working_copy_path"]),
            file_size=int(vi["file_size"]),
            sha256_hash=str(vi["sha256_hash"]),
            status="Uploaded",
            uploaded_by="SYNTHETIC_SEEDER",
            is_synthetic=True,
        )
        db.add(ef)
        db.commit()
        process_evidence_file(db, ef, settings, actor="SYNTHETIC_SEEDER")

    correlate_case(db, DEMO_CASE_ID, actor="SYNTHETIC_SEEDER")
    return case_obj


SYNTHETIC_BENCHMARK_CASE_ID = "CW-BENCH-SYNTH-001"

SYNTHETIC_BENCHMARK_GROUND_TRUTH = {
    "expected_files": 9,
    "expected_entities": [
        ("person", "rohan kulkarni"),
        ("phone", "+919823011445"),
        ("email", "rohan.k@synthcorp.local"),
        ("ip", "192.168.10.44"),
        ("ip", "10.20.30.40"),
        ("device_id", "358911023456789"),
        ("vehicle_reg", "MH14ZX9090"),
    ],
    "expected_min_events": 10,
    "expected_min_cross_file_entities": 4,
    "expected_conflict_categories": ["Location & Time Conflict", "Timezone Ambiguity"],
}


def build_synthetic_benchmark_payloads() -> list[tuple[str, bytes]]:
    """Build deterministic multi-source synthetic evidence files with known ground truth."""
    wa = (
        "[22/12/2026, 09:10:00] Rohan Kulkarni: [SYNTHETIC] Dispatching server backup from device IMEI 358911023456789 in vehicle MH-14-ZX-9090.\n"
        "[22/12/2026, 09:24:00] Meera Joshi: [SYNTHETIC] Reach +91-9823011445 or email rohan.k@synthcorp.local at Dockyard Gate 4.\n"
    ).encode("utf-8")

    eml = (
        "From: Rohan Kulkarni <rohan.k@synthcorp.local>\r\n"
        "To: Meera Joshi <meera.j@synthcorp.local>\r\n"
        "Subject: [SYNTHETIC] Gate Transfer Authorization\r\n"
        "Date: Tue, 22 Dec 2026 09:15:00 +0530\r\n"
        "MIME-Version: 1.0\r\n"
        "Content-Type: text/plain; charset=utf-8\r\n\r\n"
        "[SYNTHETIC] Confirming transfer from IP 192.168.10.44 on phone +91-9823011445.\r\n"
    ).encode("utf-8")

    cdr = (
        "timestamp,caller,callee,duration_sec,imei,cell_tower,location,notes\n"
        "2026-12-22T09:18:00+05:30,+91-9823011445,+91-9811100222,64,358911023456789,TOWER-DY-01,Dockyard Gate 4,SYNTHETIC CDR\n"
    ).encode("utf-8")

    gps = (
        "timestamp,device_id,vehicle_reg,latitude,longitude,location,notes\n"
        "2026-12-22T09:20:00+05:30,358911023456789,MH-14-ZX-9090,18.92200,72.83470,Dockyard Gate 4,SYNTHETIC GPS A\n"
        "2026-12-22T09:25:00+05:30,358911023456789,MH-14-ZX-9090,19.21830,72.97810,Thane Express Checkpoint,SYNTHETIC GPS B (36km conflict)\n"
    ).encode("utf-8")

    auth_log = (
        "2026-12-22T03:46:00Z sshd[4102]: Accepted publickey for rohan_acct from 192.168.10.44 port 51204 ssh2\n"
        "2026-12-22 09:22:00 sudo: rohan_acct : TTY=pts/0 ; USER=root ; COMMAND=/bin/tar\n"
    ).encode("utf-8")

    # Ethernet(14) + IPv4(20) + TCP(20) + HTTP ASCII payload
    ip_src = bytes([192, 168, 10, 44])
    ip_dst = bytes([10, 20, 30, 40])
    payload = b"GET /archive HTTP/1.1\r\nHost: vault.synthcorp.local\r\n\r\n"
    tcp_hdr = struct.pack(">HHIIHHHH", 51204, 8080, 1, 1, (5 << 12) | 0x18, 65535, 0, 0)
    ip_total = 20 + len(tcp_hdr) + len(payload)
    ip_hdr = struct.pack(">BBHHHBBH4s4s", 0x45, 0, ip_total, 1, 0, 64, 6, 0, ip_src, ip_dst)
    eth_hdr = b"\x00\x11\x22\x33\x44\x55\x66\x77\x88\x99\xaa\xbb\x08\x00"
    frame = eth_hdr + ip_hdr + tcp_hdr + payload
    pcap_ghdr = struct.pack("<IHHIIII", 0xA1B2C3D4, 2, 4, 0, 0, 65535, 1)
    pcap_bytes = pcap_ghdr + struct.pack("<IIII", 1797911520, 0, len(frame), len(frame)) + frame

    img = Image.new("RGB", (480, 320), color=(20, 36, 58))
    ImageDraw.Draw(img).text((24, 60), "SYNTHETIC DOCKYARD PHOTO", fill=(250, 204, 21))
    exif = Image.Exif()
    exif[0x010F], exif[0x0110], exif[0x9003] = "SynthCam", "SC-90", "2026:12:22 09:20:30"
    exif[0x8825] = {1: "N", 2: (IFDRational(18, 1), IFDRational(55, 1), IFDRational(1920, 100)), 3: "E", 4: (IFDRational(72, 1), IFDRational(50, 1), IFDRational(492, 100))}
    jpg_buf = io.BytesIO()
    img.save(jpg_buf, format="JPEG", exif=exif.tobytes(), quality=85)

    pdf_buf = io.BytesIO()
    c = canvas.Canvas(pdf_buf, pagesize=A4)
    c.setAuthor("Inspector K. Deshmukh (SYNTHETIC)")
    c.drawString(50, 760, "SYNTHETIC BENCHMARK BRIEF - CW-BENCH-SYNTH-001")
    c.drawString(50, 730, "2026-12-22T09:20:10+05:30 Vehicle MH-14-ZX-9090 logged at Dockyard Gate 4 (18.92200, 72.83470).")
    c.showPage()
    c.save()

    import sqlite3
    import tempfile

    with tempfile.NamedTemporaryFile(suffix=".sqlite", delete=False) as tf:
        tmp_db = tf.name
    conn = sqlite3.connect(tmp_db)
    conn.execute("CREATE TABLE urls (id INTEGER PRIMARY KEY, url TEXT, title TEXT)")
    conn.execute("CREATE TABLE visits (id INTEGER PRIMARY KEY, url INTEGER, visit_time INTEGER)")
    conn.execute("INSERT INTO urls VALUES (1, 'http://10.20.30.40:8080/archive', 'Synth Vault Portal')")
    conn.execute("INSERT INTO visits VALUES (1, 1, 13410868800000000)")
    conn.commit()
    conn.close()
    with open(tmp_db, "rb") as fh:
        sqlite_bytes = fh.read()
    import os
    os.unlink(tmp_db)

    return [
        ("whatsapp_synth_BENCH.txt", wa),
        ("transfer_notice_BENCH.eml", eml),
        ("cdr_records_BENCH.csv", cdr),
        ("gps_tracker_BENCH.csv", gps),
        ("linux_auth_BENCH.log", auth_log),
        ("gateway_capture_BENCH.pcap", pcap_bytes),
        ("dockyard_photo_BENCH.jpg", jpg_buf.getvalue()),
        ("incident_brief_BENCH.pdf", pdf_buf.getvalue()),
        ("browser_History_BENCH.sqlite", sqlite_bytes),
    ]


def seed_synthetic_benchmark_case(db: Session, settings: RuntimeSettings, *, actor: str = "Synthetic Generator") -> Case:
    """Create a clearly labeled multi-source synthetic ground-truth case on explicit request."""
    existing = db.query(Case).filter(Case.case_id == SYNTHETIC_BENCHMARK_CASE_ID).first()
    if existing:
        return existing

    case_obj = Case(
        case_id=SYNTHETIC_BENCHMARK_CASE_ID,
        title="Multi-Source Harbour Benchmark [SYNTHETIC BENCHMARK]",
        case_reference="SYNTHETIC-BENCHMARK-2026",
        description="Controlled synthetic benchmark case linking chat, EML, CDR, GPS, Chromium SQLite, Linux auth.log, PCAP, EXIF photo, and PDF with known contradictions.",
        lead_investigator="Synthetic Benchmark Suite",
        status="active",
        is_demo=True,
    )
    db.add(case_obj)
    db.commit()
    record_audit(db, actor=actor, action="SYNTHETIC_BENCHMARK_CASE_CREATED", case_id=SYNTHETIC_BENCHMARK_CASE_ID, details={"synthetic": True}, commit=True)

    for idx, (fname, data) in enumerate(build_synthetic_benchmark_payloads(), start=1):
        ev_id = f"EVD-BNCH-{idx:03d}"
        vi = EvidenceVault.ingest_local_stream(io.BytesIO(data), filename=fname, case_id=SYNTHETIC_BENCHMARK_CASE_ID, evidence_id=ev_id, max_upload_bytes=settings.max_upload_bytes)
        ef = EvidenceFile(
            evidence_id=ev_id,
            case_id=SYNTHETIC_BENCHMARK_CASE_ID,
            original_filename=fname,
            original_relative_path=fname,
            safe_filename=str(vi["safe_filename"]),
            stored_vault_path=str(vi["stored_vault_path"]),
            working_copy_path=str(vi["working_copy_path"]),
            file_size=int(vi["file_size"]),
            sha256_hash=str(vi["sha256_hash"]),
            status="Uploaded",
            uploaded_by=actor,
            is_synthetic=True,
        )
        db.add(ef)
        db.commit()
        process_evidence_file(db, ef, settings, actor=actor)

    correlate_case(db, SYNTHETIC_BENCHMARK_CASE_ID, actor=actor)
    return case_obj
