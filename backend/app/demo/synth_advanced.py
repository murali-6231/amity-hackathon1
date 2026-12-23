"""Comprehensive synthetic multi-source forensic dataset generator (CW-SYNTH-ADVANCED-001)."""

from __future__ import annotations

import hashlib
import io
import json
import math
import os
import plistlib
import shutil
import sqlite3
import struct
import subprocess
import tempfile
import wave
from pathlib import Path
from typing import Any

import openpyxl
from PIL import Image, ImageDraw, ImageFont
from PIL.TiffImagePlugin import IFDRational
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas
from sqlalchemy.orm import Session

from ..config import DATASETS_DIR, RuntimeSettings, resolve_tool_binary
from ..core.audit import record_audit
from ..core.vault import EvidenceVault
from ..intelligence.case_pipeline import correlate_case, process_evidence_file
from ..models import Case, EvidenceFile


ADVANCED_SYNTH_CASE_ID = "CW-SYNTH-ADVANCED-001"
ADVANCED_SYNTH_DATASET_ID = "DS-SYNTH-ADVANCED-001"


def _build_large_text_image(lines: list[str], *, fmt: str = "PNG", exif_bytes: bytes | None = None) -> bytes:
    img = Image.new("RGB", (1100, 420), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("arial.ttf", 34)
    except Exception:
        font = ImageFont.load_default()
    y = 38
    for ln in lines:
        draw.text((40, y), ln, fill=(15, 23, 42), font=font)
        y += 66
    buf = io.BytesIO()
    if exif_bytes and fmt.upper() in {"JPEG", "JPG"}:
        img.save(buf, format="JPEG", exif=exif_bytes, quality=92)
    else:
        img.save(buf, format=fmt)
    return buf.getvalue()


def _build_synthetic_mp4(tmp_dir: Path) -> bytes | None:
    ffmpeg_bin = resolve_tool_binary("ffmpeg")
    if not ffmpeg_bin:
        return None
    img1 = tmp_dir / "cam_frame1.png"
    img2 = tmp_dir / "cam_frame2.png"
    mp4_out = tmp_dir / "cam_synth.mp4"
    img1.write_bytes(
        _build_large_text_image(
            [
                "SYNTHETIC GATE CAM 01",
                "2026-12-22 09:32:00 IST",
                "VEHICLE MH-01-XY-7788",
            ]
        )
    )
    img2.write_bytes(
        _build_large_text_image(
            [
                "SYNTHETIC GATE CAM 01",
                "2026-12-22 09:33:00 IST",
                "BADGE ACC-9941 CLEARED",
            ]
        )
    )
    try:
        proc = subprocess.run(
            [
                ffmpeg_bin,
                "-y",
                "-framerate",
                "1",
                "-i",
                str(tmp_dir / "cam_frame%d.png"),
                "-f",
                "lavfi",
                "-i",
                "sine=frequency=440:duration=2",
                "-c:v",
                "mpeg4",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                "-t",
                "2",
                "-metadata",
                "creation_time=2026-12-22T04:02:00Z",
                str(mp4_out),
            ],
            capture_output=True,
            text=True,
            timeout=25,
            check=False,
        )
        if proc.returncode == 0 and mp4_out.exists() and mp4_out.stat().st_size > 200:
            return mp4_out.read_bytes()
    except Exception:
        return None
    return None


def build_advanced_synthetic_files() -> tuple[list[tuple[str, bytes]], dict[str, Any]]:
    """Build 19+ interconnected synthetic evidence files plus separate ground-truth JSON."""
    tmp_dir = Path(tempfile.mkdtemp(prefix="cw_synth_adv_"))
    try:
        wa_bytes = (
            "[22/12/2026, 09:05:10] Meera Nair: [SYNTHETIC] Routine morning shift check-in at Mumbai Port Gate 2.\n"
            "[22/12/2026, 09:14:22] Vikram Deshmukh: [SYNTHETIC] Vehicle MH-01-XY-7788 arriving with manifest #409. Call +91-9820333444.\n"
            "[22/12/2026, 09:21:05] Kabir Sharma: [SYNTHETIC] Gate code ACC-9941 active. Reach +91-9820555666 or kabir.s@extpartner.local.\n"
            "[22/12/2026, 09:29:40] Asha Kulkarni: [SYNTHETIC] Secondary escort KA-03-MN-4455 parked near Pier 4. Phone +91-9820777888.\n"
            "[22/12/2026, 09:44:12] Suresh Rao: [SYNTHETIC] Routine canteen inventory completed (normal operations).\n"
            "[22/12/2026, 09:50:18] Vikram Deshmukh: [SYNTHETIC] Synced tablet IMEI 358441098765432 with Meera Nair (+91-9820111222).\n"
        ).encode("utf-8")

        telegram_bytes = json.dumps(
            {
                "name": "SYNTHETIC Logistics Ops Group",
                "type": "private_group",
                "messages": [
                    {
                        "id": 101,
                        "date": "2026-12-22T09:16:00+05:30",
                        "from": "Kabir Sharma",
                        "actor_id": "@ksharma_ops",
                        "text": "[SYNTHETIC] Staging upload node at 198.51.100.42 https://ops-sync.synth.local/drop for MH-01-XY-7788.",
                    },
                    {
                        "id": 102,
                        "date": "2026-12-22T03:54:00Z",
                        "from": "Vikram Deshmukh",
                        "actor_id": "@vdeshmukh_port",
                        "text": "[SYNTHETIC] Received manifest package from IP 203.0.113.77; checking tablet IMEI 358441098765432.",
                    },
                    {
                        "id": 103,
                        "date": "2026-12-22T09:38:00+05:30",
                        "from": "Asha Kulkarni",
                        "actor_id": "@akulkarni_sec",
                        "text": "[SYNTHETIC] Normal shift handover logged with Suresh Rao.",
                    },
                ],
            },
            indent=2,
        ).encode("utf-8")

        eml_bytes = (
            "From: Meera Nair <meera.nair@synthfreight.local>\r\n"
            "To: Vikram Deshmukh <vikram.d@synthfreight.local>, Audit Desk <audit@synthfreight.local>\r\n"
            "Subject: [SYNTHETIC] Port Gate 2 Dispatch & Seal Confirmation\r\n"
            "Date: Tue, 22 Dec 2026 09:18:00 +0530\r\n"
            "Received: from relay.synthfreight.local ([203.0.113.77]) by mail.synthfreight.local; Tue, 22 Dec 2026 09:18:01 +0530\r\n"
            "MIME-Version: 1.0\r\n"
            "Content-Type: text/plain; charset=utf-8\r\n\r\n"
            "[SYNTHETIC] Dispatching container via MH-01-XY-7788. Contact +91-9820111222 or +91-9820333444.\r\n"
        ).encode("utf-8")

        mbox_bytes = (
            "From audit@synthfreight.local Tue Dec 22 04:05:00 2026\n"
            "From: Audit Desk <audit@synthfreight.local>\n"
            "To: Kabir Sharma <kabir.s@extpartner.local>\n"
            "Subject: [SYNTHETIC] Routine Compliance Check\n"
            "Date: Tue, 22 Dec 2026 09:35:00 +0530\n\n"
            "[SYNTHETIC] Routine monthly manifest verification for vehicle KA-03-MN-4455 (normal activity).\n\n"
            "From vikram.d@synthfreight.local Tue Dec 22 04:12:00 2026\n"
            "From: Vikram Deshmukh <vikram.d@synthfreight.local>\n"
            "To: Meera Nair <meera.nair@synthfreight.local>\n"
            "Subject: [SYNTHETIC] Late Transfer Notice\n"
            "Date: Tue, 22 Dec 2026 09:42:00 +0530\n\n"
            "[SYNTHETIC] Backup archive sent to 198.51.100.42 from workstation DEV-SN-9904.\n"
        ).encode("utf-8")

        cdr_bytes = (
            "timestamp,caller,callee,duration_sec,imei,cell_tower,location,notes\n"
            "2026-12-22T09:12:00+05:30,+91-9820111222,+91-9820333444,45,358441098765432,TOWER-MUM-PORT-01,Mumbai Port Gate 2,SYNTHETIC dispatch call\n"
            "2026-12-22T09:20:00+05:30,+91-9820333444,+91-9820555666,112,358441098765432,TOWER-MUM-PORT-02,Mumbai Port Pier 4,SYNTHETIC coordination call\n"
            "2026-12-22T09:40:00+05:30,+91-9820777888,+91-9820111222,28,358441098765433,TOWER-MUM-PORT-01,Mumbai Port Gate 2,SYNTHETIC routine security check\n"
            ",+91-9820555666,+91-9820999000,14,358441098765439,TOWER-UNKNOWN,,SYNTHETIC missing timestamp and location record\n"
        ).encode("utf-8")

        vcf_bytes = (
            "BEGIN:VCARD\nVERSION:3.0\nFN:Meera Nair\nTEL:+91-9820111222\nEMAIL:meera.nair@synthfreight.local\nORG:SynthFreight Ops\nEND:VCARD\n"
            "BEGIN:VCARD\nVERSION:3.0\nFN:Vikram Deshmukh\nTEL:+91-9820333444\nEMAIL:vikram.d@synthfreight.local\nORG:SynthFreight Ops\nEND:VCARD\n"
            "BEGIN:VCARD\nVERSION:3.0\nFN:Kabir Sharma\nTEL:+91-9820555666\nEMAIL:kabir.s@extpartner.local\nORG:ExtPartner Logistics\nEND:VCARD\n"
            "BEGIN:VCARD\nVERSION:3.0\nFN:Asha Kulkarni\nTEL:+91-9820777888\nEMAIL:asha.k@synthfreight.local\nORG:Port Security\nEND:VCARD\n"
            "BEGIN:VCARD\nVERSION:3.0\nFN:Suresh Rao\nTEL:+91-9820999000\nEMAIL:suresh.r@synthfreight.local\nORG:Canteen & Facilities\nEND:VCARD\n"
        ).encode("utf-8")

        hist_db = tmp_dir / "browser_History.sqlite"
        conn = sqlite3.connect(str(hist_db))
        conn.execute("CREATE TABLE urls (id INTEGER PRIMARY KEY, url TEXT, title TEXT)")
        conn.execute("CREATE TABLE visits (id INTEGER PRIMARY KEY, url INTEGER, visit_time INTEGER)")
        conn.execute("INSERT INTO urls VALUES (1, 'https://portal.synthfreight.local/schedule', 'SYNTHETIC Freight Shift Schedule')")
        conn.execute("INSERT INTO urls VALUES (2, 'https://ops-sync.synth.local/drop', 'SYNTHETIC External Staging Drop')")
        conn.execute("INSERT INTO urls VALUES (3, 'https://weather.synth.local/mumbai', 'SYNTHETIC Port Weather')")
        # 2026-12-22 03:50Z, 04:08Z, 04:10Z in Chromium WebKit microseconds since 1601
        conn.execute("INSERT INTO visits VALUES (1, 1, 13410849000000000)")
        conn.execute("INSERT INTO visits VALUES (2, 2, 13410850080000000)")
        conn.execute("INSERT INTO visits VALUES (3, 3, 13410850200000000)")
        conn.commit()
        conn.close()
        sqlite_bytes = hist_db.read_bytes()

        plist_bytes = plistlib.dumps(
            {
                "DeviceName": "Gate-Tablet-04",
                "SerialNumber": "DEV-SN-9904",
                "IMEI": "358441098765432",
                "Operator": "Vikram Deshmukh",
                "LastSyncUTC": "2026-12-22T03:56:00Z",
                "Label": "SYNTHETIC",
            },
            fmt=plistlib.FMT_BINARY,
        )

        gps_bytes = (
            "timestamp,device_id,vehicle_reg,latitude,longitude,location,notes\n"
            "2026-12-22T09:15:00+05:30,358441098765432,MH-01-XY-7788,18.93880,72.83540,Mumbai Port Gate 2,SYNTHETIC GPS Port entry\n"
            "2026-12-22T09:23:00+05:30,358441098765432,MH-01-XY-7788,18.52040,73.85670,Pune Inland Depot,SYNTHETIC CONTRADICTORY GPS (~117 km away in 8 min)\n"
            "2026-12-22T09:36:00+05:30,358441098765433,KA-03-MN-4455,18.94100,72.83900,Mumbai Port Pier 4,SYNTHETIC normal escort GPS\n"
            "2026-12-22T09:45:00+05:30,DEV-SN-9904,MH-01-XY-7788,,,Mumbai Port Yard,SYNTHETIC missing coordinates\n"
        ).encode("utf-8")

        nginx_bytes = (
            '203.0.113.77 - vd_admin [22/Dec/2026:09:19:10 +0530] "GET /schedule HTTP/1.1" 200 1840 "-" "Mozilla/5.0"\n'
            '198.51.100.42 - ks_ext [22/Dec/2026:09:28:40 +0530] "POST /api/export HTTP/1.1" 200 9420 "-" "curl/8.4"\n'
            '192.0.2.15 - sr_staff [22/Dec/2026:09:39:05 +0530] "GET /canteen/menu HTTP/1.1" 200 520 "-" "Edge/130"\n'
        ).encode("utf-8")

        auth_bytes = (
            "2026-12-22T03:52:00Z sshd[4100]: Accepted publickey for vd_admin from 203.0.113.77 port 54312 ssh2\n"
            "2026-12-22T03:57:30Z sshd[4128]: Failed password for invalid user backup_ops from 198.51.100.42 port 60110 ssh2\n"
            "Dec 22 09:41:00 port-gw-01 sudo: vd_admin : TTY=pts/1 ; USER=root ; COMMAND=/usr/bin/tar -czf /tmp/export.tgz\n"
        ).encode("utf-8")

        # Network PCAP with two IPv4 TCP packets
        def _pkt(src_oct: tuple[int, int, int, int], dst_oct: tuple[int, int, int, int], sp: int, dp: int, pay: bytes) -> bytes:
            tcp = struct.pack(">HHIIHHHH", sp, dp, 1, 1, (5 << 12) | 0x18, 65535, 0, 0)
            ip = struct.pack(">BBHHHBBH4s4s", 0x45, 0, 20 + len(tcp) + len(pay), 1, 0, 64, 6, 0, bytes(src_oct), bytes(dst_oct))
            eth = b"\x00\x11\x22\x33\x44\x55\x66\x77\x88\x99\xaa\xbb\x08\x00"
            return eth + ip + tcp + pay

        f1 = _pkt((203, 0, 113, 77), (198, 51, 100, 42), 54312, 8443, b"POST /drop HTTP/1.1\r\nHost: ops-sync.synth.local\r\n\r\n")
        f2 = _pkt((192, 0, 2, 15), (10, 44, 0, 10), 51000, 80, b"GET /canteen/menu HTTP/1.1\r\nHost: portal.synthfreight.local\r\n\r\n")
        pcap_bytes = (
            struct.pack("<IHHIIII", 0xA1B2C3D4, 2, 4, 0, 0, 65535, 1)
            + struct.pack("<IIII", 1797911500, 0, len(f1), len(f1)) + f1
            + struct.pack("<IIII", 1797911700, 0, len(f2), len(f2)) + f2
        )

        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "CargoManifest"
        ws.append(["timestamp", "vehicle_reg", "driver", "phone", "location", "status", "notes"])
        ws.append(["2026-12-22T09:17:00+05:30", "MH-01-XY-7788", "Vikram Deshmukh", "+91-9820333444", "Mumbai Port Gate 2", "Dispatched", "SYNTHETIC manifest #409"])
        ws.append(["2026-12-22T09:37:00+05:30", "KA-03-MN-4455", "Asha Kulkarni", "+91-9820777888", "Mumbai Port Pier 4", "Inspected", "SYNTHETIC routine escort"])
        xb = io.BytesIO()
        wb.save(xb)
        xlsx_bytes = xb.getvalue()

        roster_bytes = (
            "timestamp,employee,account_id,location,activity,notes\n"
            "2026-12-22T09:00:00+05:30,Meera Nair,ACC-9940,Mumbai Port Gate 2,Shift Start,SYNTHETIC normal duty\n"
            "2026-12-22T09:02:00+05:30,Suresh Rao,sr_staff,Mumbai Port Canteen,Shift Start,SYNTHETIC normal duty\n"
            "2026-12-22T09:26:00+05:30,V. Deshmukh,vd_admin,Mumbai Port Gate 2,Manifest Override,SYNTHETIC initial+surname test\n"
        ).encode("utf-8")

        pdf_buf = io.BytesIO()
        c = canvas.Canvas(pdf_buf, pagesize=A4)
        c.setAuthor("Inspector R. Verma (SYNTHETIC)")
        c.drawString(48, 770, "SYNTHETIC FORENSIC BRIEF - CW-SYNTH-ADVANCED-001")
        c.drawString(48, 742, "2026-12-22T09:25:00+05:30 V. Deshmukh verified MH-01-XY-7788 at Mumbai Port Gate 2 (18.93880, 72.83540).")
        c.drawString(48, 718, "2026-12-22T09:46:00+05:30 Review discrepancy vs Pune GPS fix and 198.51.100.42 transfer.")
        c.showPage()
        c.save()
        pdf_bytes = pdf_buf.getvalue()

        png_ocr_bytes = _build_large_text_image(
            [
                "SYNTHETIC GATE NOTICE",
                "VEHICLE MH-01-XY-7788",
                "CLEARED BY MEERA NAIR",
                "2026-12-22 09:30 IST",
                "CODE ACC-9941",
            ],
            fmt="PNG",
        )

        exif = Image.Exif()
        exif[0x010F], exif[0x0110], exif[0x9003] = "SynthCam", "PortCam-X", "2026:12:22 09:34:00"
        exif[0x8825] = {1: "N", 2: (IFDRational(18, 1), IFDRational(56, 1), IFDRational(1968, 100)), 3: "E", 4: (IFDRational(72, 1), IFDRational(50, 1), IFDRational(744, 100))}
        jpg_bytes = _build_large_text_image(
            ["SYNTHETIC BAY PHOTO", "PIER 4 GATE 2", "2026-12-22 09:34 IST"],
            fmt="JPEG",
            exif_bytes=exif.tobytes(),
        )

        wav_buf = io.BytesIO()
        with wave.open(wav_buf, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(16000)
            wf.writeframes(b"".join(struct.pack("<h", int(2400 * math.sin(2 * math.pi * 520 * i / 16000))) for i in range(16000)))
        wav_bytes = wav_buf.getvalue()

        files: list[tuple[str, bytes]] = [
            ("whatsapp_chat_SYNTHETIC.txt", wa_bytes),
            ("whatsapp_chat_duplicate_SYNTHETIC.txt", wa_bytes),
            ("telegram_export_SYNTHETIC.json", telegram_bytes),
            ("dispatch_correspondence_SYNTHETIC.eml", eml_bytes),
            ("ops_mailbox_SYNTHETIC.mbox", mbox_bytes),
            ("cdr_records_SYNTHETIC.csv", cdr_bytes),
            ("contacts_SYNTHETIC.vcf", vcf_bytes),
            ("browser_History_SYNTHETIC.sqlite", sqlite_bytes),
            ("device_sync_SYNTHETIC.plist", plist_bytes),
            ("gps_tracker_SYNTHETIC.csv", gps_bytes),
            ("nginx_access_SYNTHETIC.log", nginx_bytes),
            ("linux_auth_SYNTHETIC.log", auth_bytes),
            ("network_capture_SYNTHETIC.pcap", pcap_bytes),
            ("cargo_manifest_SYNTHETIC.xlsx", xlsx_bytes),
            ("shift_roster_SYNTHETIC.csv", roster_bytes),
            ("security_brief_SYNTHETIC.pdf", pdf_bytes),
            ("gate_notice_board_SYNTHETIC.png", png_ocr_bytes),
            ("warehouse_bay_photo_SYNTHETIC.jpg", jpg_bytes),
            ("guard_memo_SYNTHETIC.wav", wav_bytes),
        ]

        mp4_bytes = _build_synthetic_mp4(tmp_dir)
        if mp4_bytes:
            files.append(("warehouse_cam_SYNTHETIC.mp4", mp4_bytes))

        ground_truth: dict[str, Any] = {
            "case_id": ADVANCED_SYNTH_CASE_ID,
            "dataset_id": ADVANCED_SYNTH_DATASET_ID,
            "synthetic": True,
            "file_count": len(files),
            "expected_entities": [
                {"type": "person", "value": "meera nair"},
                {"type": "person", "value": "vikram deshmukh"},
                {"type": "person", "value": "kabir sharma"},
                {"type": "person", "value": "asha kulkarni"},
                {"type": "person", "value": "suresh rao"},
                {"type": "person", "value": "v. deshmukh"},
                {"type": "phone", "value": "+919820111222"},
                {"type": "phone", "value": "+919820333444"},
                {"type": "phone", "value": "+919820555666"},
                {"type": "phone", "value": "+919820777888"},
                {"type": "email", "value": "meera.nair@synthfreight.local"},
                {"type": "email", "value": "vikram.d@synthfreight.local"},
                {"type": "email", "value": "kabir.s@extpartner.local"},
                {"type": "email", "value": "asha.k@synthfreight.local"},
                {"type": "email", "value": "audit@synthfreight.local"},
                {"type": "device_id", "value": "358441098765432"},
                {"type": "device_id", "value": "358441098765433"},
                {"type": "device_id", "value": "DEV-SN-9904"},
                {"type": "ip", "value": "203.0.113.77"},
                {"type": "ip", "value": "198.51.100.42"},
                {"type": "ip", "value": "192.0.2.15"},
                {"type": "vehicle_reg", "value": "MH01XY7788"},
                {"type": "vehicle_reg", "value": "KA03MN4455"},
                {"type": "account_id", "value": "ACC-9941"},
                {"type": "account_id", "value": "vd_admin"},
            ],
            "expected_min_events": 30,
            "expected_contradictions": [
                "GPS Pune Inland Depot vs Mumbai Port Gate 2 (~117 km within 8 minutes)",
                "Mixed timezone awareness (+05:30, UTC, naive syslog TZ:UNKNOWN)",
                "Duplicate file content (whatsapp_chat_SYNTHETIC.txt vs whatsapp_chat_duplicate_SYNTHETIC.txt)",
                "Missing CDR timestamp & missing GPS coordinates",
                "Entity resolution proposal: V. Deshmukh vs Vikram Deshmukh",
            ],
            "benign_baseline_activity": [
                "Suresh Rao normal shift & canteen inventory (192.0.2.15)",
                "Routine weather/schedule portal visits and KA-03-MN-4455 inspection",
            ],
            "file_hashes": {fname: hashlib.sha256(data).hexdigest() for fname, data in files},
        }
        return files, ground_truth
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def materialize_advanced_synthetic_dataset_dir() -> tuple[Path, Path, dict[str, Any]]:
    """Write CW-SYNTH-ADVANCED-001 synthetic files and separate ground-truth JSON cleanly to data/datasets/."""
    ds_dir = DATASETS_DIR / "cw_synth_advanced_001_files"
    gt_dir = DATASETS_DIR / "cw_synth_advanced_001_ground_truth"
    ds_dir.mkdir(parents=True, exist_ok=True)
    gt_dir.mkdir(parents=True, exist_ok=True)

    files, gt = build_advanced_synthetic_files()
    for fname, data in files:
        (ds_dir / fname).write_bytes(data)
    gt_path = gt_dir / "GROUND_TRUTH_SYNTHETIC.json"
    gt_path.write_text(json.dumps(gt, indent=2), encoding="utf-8")
    return ds_dir, gt_path, gt


def seed_advanced_synthetic_case_and_dataset(
    db: Session,
    settings: RuntimeSettings,
    *,
    actor: str = "Synthetic Dataset Seeder",
) -> dict[str, Any]:
    """Create CW-SYNTH-ADVANCED-001 investigation and register/import it in Dataset Library."""
    from ..datasets import import_local_dataset_files, register_dataset
    from ..models import DatasetRecord

    ds_dir, gt_path, gt = materialize_advanced_synthetic_dataset_dir()

    if not db.query(DatasetRecord).filter(DatasetRecord.dataset_id == ADVANCED_SYNTH_DATASET_ID).first():
        register_dataset(
            db,
            {
                "dataset_id": ADVANCED_SYNTH_DATASET_ID,
                "name": "CASEWEAVE Advanced Multi-Source Synthetic Pack (CW-SYNTH-ADVANCED-001)",
                "publisher": "CASEWEAVE Local Synthetic Generator",
                "category": "Multi-source investigations",
                "source_url": "local://synthetic/cw_synth_advanced_001",
                "dataset_type": "synthetic",
                "formats": ["TXT", "JSON", "EML", "MBOX", "CSV", "VCF", "SQLite", "PLIST", "LOG", "PCAP", "XLSX", "PDF", "PNG", "JPG", "WAV", "MP4"],
                "size_label": "~150 KB (20 synthetic files)",
                "licence_name": "CC0 1.0 Universal (Local Synthetic Benchmark)",
                "licence_url": "https://creativecommons.org/publicdomain/zero/1.0/",
                "attribution_required": False,
                "commercial_permitted": "yes",
                "training_permitted": "restricted",
                "privacy_risk": "low",
                "notes": "Evaluation benchmark dataset kept separate from training JSONL; contains intentional contradictions and normal baseline activity.",
            },
            actor=actor,
        )
    ds_detail = import_local_dataset_files(db, ADVANCED_SYNTH_DATASET_ID, local_path=str(ds_dir), max_files=100, actor=actor)

    existing_case = db.query(Case).filter(Case.case_id == ADVANCED_SYNTH_CASE_ID).first()
    if not existing_case:
        case_obj = Case(
            case_id=ADVANCED_SYNTH_CASE_ID,
            title="Port Freight Dispatch & Network Anomaly [SYNTHETIC ADVANCED]",
            case_reference="SYNTH-ADV-2026",
            description="20-file synthetic multi-source forensic dataset with WhatsApp, Telegram, EML/MBOX, CDR, VCF, Chromium SQLite, PLIST, GPS, Nginx, auth.log, PCAP, XLSX, PDF, OCR PNG, EXIF JPG, WAV, and MP4.",
            lead_investigator="Synthetic Investigation Lead",
            status="active",
            is_demo=True,
        )
        db.add(case_obj)
        db.commit()
        record_audit(db, actor=actor, action="ADVANCED_SYNTHETIC_CASE_CREATED", case_id=ADVANCED_SYNTH_CASE_ID, details={"synthetic": True, "files": gt["file_count"]}, commit=True)

        files, _ = build_advanced_synthetic_files()
        for idx, (fname, data) in enumerate(files, start=1):
            ev_id = f"EVD-ADV-{idx:03d}"
            vi = EvidenceVault.ingest_local_stream(io.BytesIO(data), filename=fname, case_id=ADVANCED_SYNTH_CASE_ID, evidence_id=ev_id, max_upload_bytes=settings.max_upload_bytes)
            dup = db.query(EvidenceFile).filter(EvidenceFile.case_id == ADVANCED_SYNTH_CASE_ID, EvidenceFile.sha256_hash == str(vi["sha256_hash"])).first()
            ef = EvidenceFile(
                evidence_id=ev_id,
                case_id=ADVANCED_SYNTH_CASE_ID,
                original_filename=fname,
                original_relative_path=fname,
                safe_filename=str(vi["safe_filename"]),
                stored_vault_path=str(vi["stored_vault_path"]),
                working_copy_path=str(vi["working_copy_path"]),
                file_size=int(vi["file_size"]),
                sha256_hash=str(vi["sha256_hash"]),
                status="Uploaded",
                uploaded_by=actor,
                is_duplicate_of=dup.evidence_id if dup else None,
                is_synthetic=True,
            )
            db.add(ef)
            db.flush()
            process_evidence_file(db, ef, settings, actor=actor)
        correlate_case(db, ADVANCED_SYNTH_CASE_ID, actor=actor)

    return {
        "case_id": ADVANCED_SYNTH_CASE_ID,
        "dataset_id": ADVANCED_SYNTH_DATASET_ID,
        "dataset_dir": str(ds_dir),
        "ground_truth_path": str(gt_path),
        "expected_entity_count": len(gt["expected_entities"]),
        "expected_min_events": gt["expected_min_events"],
        "dataset_file_count": ds_detail["file_count"],
    }
