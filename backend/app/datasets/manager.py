"""Local-first forensic Dataset Registry, Licence Gate, and Provenance Manager."""

from __future__ import annotations

import json
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from ..config import get_approved_dataset_import_roots, load_settings
from ..core.errors import NotFoundError, ValidationError
from ..core.file_identifier import identify_file
from ..core.vault import compute_sha256_file
from ..extractors.generic import run_modular_extraction
from ..models import DatasetAuditLog, DatasetFileRecord, DatasetRecord


DATASET_CATEGORIES: list[str] = [
    "Messaging and chat",
    "Email",
    "Call-detail records",
    "Browser activity",
    "Documents",
    "Images and OCR",
    "Audio",
    "Video",
    "Network PCAP",
    "System logs",
    "Disk and memory",
    "Multi-source investigations",
]


DEFAULT_PUBLIC_DATASET_CATALOG: list[dict[str, Any]] = [
    {
        "dataset_id": "DS-PUB-DIGCORP-MULTI",
        "name": "Digital Corpora — Multi-Source Scenarios & GovDocs1",
        "publisher": "Digital Corpora (Simson Garfinkel et al., AWS Open Data)",
        "category": "Multi-source investigations",
        "source_url": "https://digitalcorpora.org/",
        "dataset_type": "mixed",
        "formats": ["E01", "AFF", "PCAP", "PDF", "DOCX", "JPG"],
        "size_label": "~488 GB (GovDocs1); scenario images MB–GB",
        "licence_name": "CC0 1.0 Universal (original site/scenarios); third-party embedded copyrights apply",
        "licence_url": "https://digitalcorpora.org/about/",
        "attribution_required": True,
        "commercial_permitted": "conditional",
        "training_permitted": "restricted",
        "privacy_risk": "medium",
        "notes": "Verify embedded third-party file rights inside GovDocs1/SAFEDOCS before any model training.",
    },
    {
        "dataset_id": "DS-PUB-CFREDS-MOBILE",
        "name": "NIST CFReDS — Mobile, Chat & Forensic Reference Sets",
        "publisher": "National Institute of Standards and Technology (NIST)",
        "category": "Messaging and chat",
        "source_url": "https://cfreds.nist.gov/",
        "dataset_type": "synthetic",
        "formats": ["SQLite", "XML", "CSV", "IMG", "ZIP"],
        "size_label": "Hundreds of MB to multi-GB per case",
        "licence_name": "US Government Public Domain (NIST works); contributed sets carry contributor terms",
        "licence_url": "https://cfreds.nist.gov/",
        "attribution_required": True,
        "commercial_permitted": "conditional",
        "training_permitted": "restricted",
        "privacy_risk": "low",
        "notes": "Check per-case contributor README before using contributed packages outside tool validation.",
    },
    {
        "dataset_id": "DS-PUB-ENRON-EMAIL",
        "name": "Enron Email Dataset (CMU / CALO)",
        "publisher": "Carnegie Mellon University (originally FERC public release)",
        "category": "Email",
        "source_url": "https://www.cs.cmu.edu/~enron/",
        "dataset_type": "real",
        "formats": ["EML", "RFC-822 Text"],
        "size_label": "~1.7 GB uncompressed (~500k emails)",
        "licence_name": "No formal OSS licence; FERC public domain release with privacy notice",
        "licence_url": "https://www.cs.cmu.edu/~enron/",
        "attribution_required": True,
        "commercial_permitted": "conditional",
        "training_permitted": "restricted",
        "privacy_risk": "high",
        "notes": "Real corporate/personal emails; high PII sensitivity. Prefer synthetic email packs for model fine-tuning.",
    },
    {
        "dataset_id": "DS-PUB-CFREDS-CDR",
        "name": "NIST CFReDS / Synthetic CDR Reference Scenarios",
        "publisher": "NIST CFReDS & Academic Telecom Reference Sets",
        "category": "Call-detail records",
        "source_url": "https://cfreds.nist.gov/",
        "dataset_type": "synthetic",
        "formats": ["CSV", "XLSX", "SQLite"],
        "size_label": "5–200 MB",
        "licence_name": "NIST Public Domain / per-case attribution",
        "licence_url": "https://cfreds.nist.gov/",
        "attribution_required": True,
        "commercial_permitted": "yes",
        "training_permitted": "allowed",
        "privacy_risk": "low",
        "notes": "Suitable for timeline & graph validation when sourced from synthetic CFReDS cases.",
    },
    {
        "dataset_id": "DS-PUB-CFREDS-BROWSER",
        "name": "NIST CFReDS & Digital Corpora Browser Activity Sets",
        "publisher": "NIST CFReDS / Digital Corpora",
        "category": "Browser activity",
        "source_url": "https://cfreds.nist.gov/",
        "dataset_type": "synthetic",
        "formats": ["SQLite", "JSON", "HAR", "PLIST"],
        "size_label": "10–500 MB",
        "licence_name": "US Gov Public Domain / CC0 1.0",
        "licence_url": "https://cfreds.nist.gov/",
        "attribution_required": True,
        "commercial_permitted": "yes",
        "training_permitted": "allowed",
        "privacy_risk": "low",
        "notes": "Ideal for testing Chromium History, Firefox places.sqlite, and HAR extraction.",
    },
    {
        "dataset_id": "DS-PUB-FUNSD-DOCS",
        "name": "FUNSD — Form Understanding in Noisy Scanned Documents",
        "publisher": "EPFL LTS5",
        "category": "Documents",
        "source_url": "https://guillaumejaume.github.io/FUNSD/",
        "dataset_type": "real",
        "formats": ["PNG", "JSON"],
        "size_label": "~3.3–10 MB (199 scanned forms)",
        "licence_name": "Non-Commercial Research & Educational Use Only (EPFL-LTS5 terms)",
        "licence_url": "https://guillaumejaume.github.io/FUNSD/",
        "attribution_required": True,
        "commercial_permitted": "no",
        "training_permitted": "restricted",
        "privacy_risk": "medium",
        "notes": "Commercial use prohibited; derived from IIT-CDIP / RVL-CDIP.",
    },
    {
        "dataset_id": "DS-PUB-RVLCDIP-OCR",
        "name": "RVL-CDIP — Document Image Classification & OCR Benchmark",
        "publisher": "Ryerson Vision Lab (IIT-CDIP derived)",
        "category": "Images and OCR",
        "source_url": "https://huggingface.co/datasets/aharley/rvl_cdip",
        "dataset_type": "real",
        "formats": ["TIFF", "PNG"],
        "size_label": "~45.7 GB (400,000 images)",
        "licence_name": "Custom / Research Benchmarking (Legacy Tobacco Document Library origin)",
        "licence_url": "https://huggingface.co/datasets/aharley/rvl_cdip",
        "attribution_required": True,
        "commercial_permitted": "unknown",
        "training_permitted": "restricted",
        "privacy_risk": "medium",
        "notes": "Too large for casual download; verify licence terms before any training or commercial usage.",
    },
    {
        "dataset_id": "DS-PUB-COMMONVOICE-AUDIO",
        "name": "Mozilla Common Voice — Multilingual Speech Corpus",
        "publisher": "Mozilla Foundation",
        "category": "Audio",
        "source_url": "https://commonvoice.mozilla.org/",
        "dataset_type": "real",
        "formats": ["MP3", "TSV"],
        "size_label": "Multi-TB total (per-language subset 100 MB–50 GB)",
        "licence_name": "CC0 1.0 Universal (Public Domain Dedication)",
        "licence_url": "https://creativecommons.org/publicdomain/zero/1.0/",
        "attribution_required": False,
        "commercial_permitted": "yes",
        "training_permitted": "allowed",
        "privacy_risk": "low",
        "notes": "Permissive CC0 licence; suitable for evaluating local Whisper transcription once Whisper is installed.",
    },
    {
        "dataset_id": "DS-PUB-LIBRISPEECH-AUDIO",
        "name": "LibriSpeech ASR Corpus",
        "publisher": "OpenSLR / Panayotov et al. (LibriVox)",
        "category": "Audio",
        "source_url": "https://www.openslr.org/12/",
        "dataset_type": "real",
        "formats": ["FLAC", "TXT"],
        "size_label": "~60 GB total (`dev-clean` ~337 MB)",
        "licence_name": "CC BY 4.0",
        "licence_url": "https://creativecommons.org/licenses/by/4.0/",
        "attribution_required": True,
        "commercial_permitted": "yes",
        "training_permitted": "allowed",
        "privacy_risk": "low",
        "notes": "Attribution required under CC BY 4.0.",
    },
    {
        "dataset_id": "DS-PUB-DIGCORP-VIDEO",
        "name": "Digital Corpora / NIST CFReDS Multimedia Video Test Clips",
        "publisher": "Digital Corpora / NIST CFReDS",
        "category": "Video",
        "source_url": "https://digitalcorpora.org/",
        "dataset_type": "synthetic",
        "formats": ["MP4", "MOV", "AVI"],
        "size_label": "50 MB–5 GB per clip collection",
        "licence_name": "CC0 1.0 / NIST Public Domain",
        "licence_url": "https://digitalcorpora.org/",
        "attribution_required": True,
        "commercial_permitted": "yes",
        "training_permitted": "allowed",
        "privacy_risk": "low",
        "notes": "Video frame extraction and frame OCR remain pending until FFmpeg and Tesseract are installed locally.",
    },
    {
        "dataset_id": "DS-PUB-UNSW-NB15",
        "name": "UNSW-NB15 Network Intrusion & PCAP Dataset",
        "publisher": "UNSW Canberra (Nour Moustafa & Jill Slay)",
        "category": "Network PCAP",
        "source_url": "https://research.unsw.edu.au/projects/unsw-nb15-dataset",
        "dataset_type": "synthetic",
        "formats": ["CSV", "PCAP"],
        "size_label": "~550–600 MB CSV; ~100 GB raw PCAPs",
        "licence_name": "Academic Research Only (Commercial requires author approval)",
        "licence_url": "https://research.unsw.edu.au/projects/unsw-nb15-dataset",
        "attribution_required": True,
        "commercial_permitted": "no",
        "training_permitted": "restricted",
        "privacy_risk": "low",
        "notes": "Commercial use prohibited without explicit author permission.",
    },
    {
        "dataset_id": "DS-PUB-CICIDS2017",
        "name": "CIC-IDS-2017 Network Traffic Flows & PCAPs",
        "publisher": "Canadian Institute for Cybersecurity (UNB)",
        "category": "Network PCAP",
        "source_url": "https://www.unb.ca/cic/datasets/ids-2017.html",
        "dataset_type": "synthetic",
        "formats": ["PCAP", "CSV"],
        "size_label": "~1.2–2.5 GB zip CSV; >40 GB raw PCAPs",
        "licence_name": "Academic & Educational Redistribution with Citation",
        "licence_url": "https://www.unb.ca/cic/datasets/ids-2017.html",
        "attribution_required": True,
        "commercial_permitted": "conditional",
        "training_permitted": "restricted",
        "privacy_risk": "low",
        "notes": "Cite Sharafaldin et al. (ICISSP 2017). Large download size requires explicit approval.",
    },
    {
        "dataset_id": "DS-PUB-MORDOR-LOGS",
        "name": "Mordor / OTRF Security-Datasets (Sysmon, EVTX, Logs)",
        "publisher": "Open Threat Research Forge (OTRF)",
        "category": "System logs",
        "source_url": "https://github.com/OTRF/Security-Datasets",
        "dataset_type": "synthetic",
        "formats": ["JSON", "EVTX", "PCAP"],
        "size_label": "1 MB–500 MB per scenario archive",
        "licence_name": "MIT License",
        "licence_url": "https://github.com/OTRF/Security-Datasets/blob/master/LICENSE",
        "attribution_required": True,
        "commercial_permitted": "yes",
        "training_permitted": "allowed",
        "privacy_risk": "low",
        "notes": "Permissive MIT-licensed JSON & PCAP adversarial telemetry mapped to MITRE ATT&CK.",
    },
    {
        "dataset_id": "DS-PUB-EVIDENCEFORGE",
        "name": "SANS / Cisco Talos EvidenceForge Synthetic DFIR Generator",
        "publisher": "Cisco Talos (featured via SANS)",
        "category": "System logs",
        "source_url": "https://www.sans.org/tools/evidenceforge",
        "dataset_type": "synthetic",
        "formats": ["JSON", "LOG", "PCAP", "EVTX", "Markdown"],
        "size_label": "Tool-generated (few MB per scenario)",
        "licence_name": "MIT License (Cisco Systems, Inc.)",
        "licence_url": "https://github.com/Cisco-Talos/EvidenceForge/blob/main/LICENSE",
        "attribution_required": True,
        "commercial_permitted": "yes",
        "training_permitted": "allowed",
        "privacy_risk": "low",
        "notes": "Generates causally consistent multi-source logs + GROUND_TRUTH.md under MIT licence.",
    },
    {
        "dataset_id": "DS-PUB-DFRWS-DISKMEM",
        "name": "DFRWS Forensic Challenge Disk & Memory Datasets",
        "publisher": "Digital Forensic Research Workshop (DFRWS)",
        "category": "Disk and memory",
        "source_url": "https://dfrws.org/forensic-challenges/",
        "dataset_type": "synthetic",
        "formats": ["RAW", "E01", "PCAP", "IMG"],
        "size_label": "100 MB–8 GB per challenge",
        "licence_name": "DFRWS Educational & Tool-Benchmarking Terms",
        "licence_url": "https://dfrws.org/forensic-challenges/",
        "attribution_required": True,
        "commercial_permitted": "conditional",
        "training_permitted": "restricted",
        "privacy_risk": "low",
        "notes": "Raw disk carving & memory volatility analysis remain pending external forensics suites.",
    },
]


def _audit_dataset(
    db: Session,
    *,
    dataset_id: str | None,
    actor: str,
    action: str,
    details: dict[str, Any] | None = None,
) -> None:
    db.add(
        DatasetAuditLog(
            dataset_id=dataset_id,
            actor=actor,
            action=action,
            details_json=json.dumps(details or {}, default=str),
        )
    )


def _serialize_dataset(d: DatasetRecord) -> dict[str, Any]:
    return {
        "dataset_id": d.dataset_id,
        "name": d.name,
        "publisher": d.publisher,
        "category": d.category,
        "source_url": d.source_url,
        "dataset_type": d.dataset_type,
        "formats": json.loads(d.formats_json or "[]"),
        "size_label": d.size_label,
        "licence_name": d.licence_name,
        "licence_url": d.licence_url,
        "attribution_required": d.attribution_required,
        "commercial_permitted": d.commercial_permitted,
        "training_permitted": d.training_permitted,
        "privacy_risk": d.privacy_risk,
        "download_status": d.download_status,
        "local_path": d.local_path,
        "file_count": d.file_count,
        "total_bytes": d.total_bytes,
        "sha256_manifest": json.loads(d.sha256_manifest_json or "{}"),
        "processing_status": d.processing_status,
        "extraction_summary": json.loads(d.extraction_summary_json or "{}"),
        "failed_files": json.loads(d.failed_files_json or "[]"),
        "notes": d.notes,
        "registered_by": d.registered_by,
        "created_at": d.created_at.isoformat() if d.created_at else None,
        "updated_at": d.updated_at.isoformat() if d.updated_at else None,
    }


def seed_default_dataset_catalog(db: Session, *, actor: str = "System Catalog Seeder") -> int:
    """Idempotently register the verified public forensic dataset catalog without downloading data."""
    added = 0
    for item in DEFAULT_PUBLIC_DATASET_CATALOG:
        if db.query(DatasetRecord).filter(DatasetRecord.dataset_id == item["dataset_id"]).first():
            continue
        rec = DatasetRecord(
            dataset_id=item["dataset_id"],
            name=item["name"],
            publisher=item["publisher"],
            category=item["category"],
            source_url=item["source_url"],
            dataset_type=item["dataset_type"],
            formats_json=json.dumps(item["formats"]),
            size_label=item["size_label"],
            licence_name=item["licence_name"],
            licence_url=item["licence_url"],
            attribution_required=item["attribution_required"],
            commercial_permitted=item["commercial_permitted"],
            training_permitted=item["training_permitted"],
            privacy_risk=item["privacy_risk"],
            download_status="catalogued",
            processing_status="Not imported",
            notes=item["notes"],
            registered_by=actor,
        )
        db.add(rec)
        added += 1
    if added:
        _audit_dataset(db, dataset_id=None, actor=actor, action="PUBLIC_CATALOG_SEEDED", details={"added": added})
        db.commit()
    return added


def list_datasets(
    db: Session,
    *,
    category: str | None = None,
    training_permitted: str | None = None,
    download_status: str | None = None,
) -> list[dict[str, Any]]:
    q = db.query(DatasetRecord)
    if category and category != "all":
        q = q.filter(DatasetRecord.category == category)
    if training_permitted and training_permitted != "all":
        q = q.filter(DatasetRecord.training_permitted == training_permitted)
    if download_status and download_status != "all":
        q = q.filter(DatasetRecord.download_status == download_status)
    rows = q.order_by(DatasetRecord.category.asc(), DatasetRecord.name.asc()).all()
    return [_serialize_dataset(r) for r in rows]


def get_dataset_detail(db: Session, dataset_id: str) -> dict[str, Any]:
    d = db.query(DatasetRecord).filter(DatasetRecord.dataset_id == dataset_id).first()
    if not d:
        raise NotFoundError(f"Dataset '{dataset_id}' not found.")
    files = db.query(DatasetFileRecord).filter(DatasetFileRecord.dataset_id == dataset_id).order_by(DatasetFileRecord.relative_path.asc()).limit(500).all()
    logs = db.query(DatasetAuditLog).filter(DatasetAuditLog.dataset_id == dataset_id).order_by(DatasetAuditLog.created_at.desc(), DatasetAuditLog.log_id.desc()).limit(100).all()
    data = _serialize_dataset(d)
    data["files"] = [
        {
            "file_id": f.file_id,
            "relative_path": f.relative_path,
            "file_size": f.file_size,
            "sha256_hash": f.sha256_hash,
            "is_duplicate_of": f.is_duplicate_of,
            "detected_format": f.detected_format,
            "processing_status": f.processing_status,
            "error_message": f.error_message,
            "record_count": f.record_count,
            "imported_at": f.imported_at.isoformat() if f.imported_at else None,
        }
        for f in files
    ]
    data["audit_logs"] = [
        {
            "log_id": lg.log_id,
            "actor": lg.actor,
            "action": lg.action,
            "details": json.loads(lg.details_json or "{}"),
            "created_at": lg.created_at.isoformat() if lg.created_at else None,
        }
        for lg in logs
    ]
    return data


def register_dataset(db: Session, payload: dict[str, Any], *, actor: str) -> dict[str, Any]:
    cat = payload.get("category", "")
    if cat not in DATASET_CATEGORIES:
        raise ValidationError(f"Dataset category must be one of: {', '.join(DATASET_CATEGORIES)}")
    raw_id = (payload.get("dataset_id") or "").strip().upper()
    if raw_id:
        if not re.fullmatch(r"[A-Z0-9_-]{3,40}", raw_id):
            raise ValidationError("Dataset ID must be 3-40 alphanumeric/dash/underscore characters.")
        if db.query(DatasetRecord).filter(DatasetRecord.dataset_id == raw_id).first():
            raise ValidationError(f"Dataset ID '{raw_id}' already exists.")
        dataset_id = raw_id
    else:
        dataset_id = f"DS-LOC-{uuid.uuid4().hex[:8].upper()}"

    rec = DatasetRecord(
        dataset_id=dataset_id,
        name=payload["name"].strip(),
        publisher=payload["publisher"].strip(),
        category=cat,
        source_url=payload.get("source_url", "").strip(),
        dataset_type=payload.get("dataset_type", "synthetic"),
        formats_json=json.dumps(payload.get("formats", [])),
        size_label=payload.get("size_label", "Unknown"),
        licence_name=payload["licence_name"].strip(),
        licence_url=payload.get("licence_url", "").strip(),
        attribution_required=bool(payload.get("attribution_required", True)),
        commercial_permitted=payload.get("commercial_permitted", "unknown"),
        training_permitted=payload.get("training_permitted", "restricted"),
        privacy_risk=payload.get("privacy_risk", "low"),
        download_status="catalogued",
        processing_status="Not imported",
        notes=payload.get("notes", "").strip(),
        registered_by=actor,
    )
    db.add(rec)
    _audit_dataset(db, dataset_id=dataset_id, actor=actor, action="DATASET_REGISTERED", details={"name": rec.name, "licence": rec.licence_name, "training_permitted": rec.training_permitted})
    db.commit()
    db.refresh(rec)
    return _serialize_dataset(rec)


def import_local_dataset_files(
    db: Session,
    dataset_id: str,
    *,
    local_path: str,
    max_files: int,
    actor: str,
) -> dict[str, Any]:
    """Import already-local files into a dataset registry entry with SHA-256, dedup, and extractor checks."""
    d = db.query(DatasetRecord).filter(DatasetRecord.dataset_id == dataset_id).first()
    if not d:
        raise NotFoundError(f"Dataset '{dataset_id}' not found.")

    allowed_roots = get_approved_dataset_import_roots()
    datasets_dir_display = str(allowed_roots[0]) if allowed_roots else ""

    def _is_within_allowed(path_obj: Path) -> bool:
        try:
            resolved = path_obj.resolve()
        except OSError:
            return False
        return any(resolved == root or root in resolved.parents for root in allowed_roots)

    raw_path = Path(local_path).expanduser()
    try:
        src = raw_path.resolve()
    except OSError as exc:
        raise ValidationError(f"Invalid local dataset path: {local_path}") from exc
    if not _is_within_allowed(src):
        roots_label = ", ".join(str(r) for r in allowed_roots)
        raise ValidationError(
            f"Local dataset import path is outside approved directories. Place files inside: {roots_label}"
        )
    if not src.exists():
        raise ValidationError(f"Local dataset path does not exist: {local_path}")

    settings = load_settings()
    if src.is_file():
        candidates = [src]
    else:
        candidates = sorted(p for p in src.rglob("*") if p.is_file() and _is_within_allowed(p))
    if not candidates:
        raise ValidationError("No approved files found at the specified local path.")

    db.query(DatasetFileRecord).filter(DatasetFileRecord.dataset_id == dataset_id).delete()
    seen_hashes: dict[str, str] = {}
    manifest: dict[str, str] = {}
    failed_files: list[dict[str, str]] = []
    status_counts: dict[str, int] = {}
    total_bytes = 0
    total_events = 0
    duplicates = 0

    for idx, fpath in enumerate(candidates[:max_files], start=1):
        rel = fpath.name if src.is_file() else fpath.relative_to(src).as_posix()
        file_id = f"DSF-{dataset_id[:8]}-{idx:04d}"
        try:
            fsize = fpath.stat().st_size
            total_bytes += fsize
            sha = compute_sha256_file(fpath)
            dup_of = seen_hashes.get(sha)
            if dup_of:
                duplicates += 1
            else:
                seen_hashes[sha] = file_id
            manifest[rel] = sha
            ident = identify_file(fpath, original_filename=fpath.name)
            res = run_modular_extraction(fpath, fpath.name, settings)
            status_counts[res.status] = status_counts.get(res.status, 0) + 1
            total_events += len(res.events)
            err_msg = "; ".join(res.errors) if res.errors else None
            if res.status in {"Processing failed", "Corrupted", "Encrypted", "Unsupported format"}:
                failed_files.append({"file": rel, "status": res.status, "error": err_msg or res.plain_summary})
            db.add(
                DatasetFileRecord(
                    file_id=file_id,
                    dataset_id=dataset_id,
                    relative_path=rel[:390],
                    file_size=fsize,
                    sha256_hash=sha,
                    is_duplicate_of=dup_of,
                    detected_format=ident.detected_format,
                    processing_status=res.status,
                    error_message=err_msg,
                    record_count=len(res.events),
                )
            )
        except Exception as exc:
            failed_files.append({"file": rel, "status": "Error", "error": str(exc)[:240]})
            db.add(
                DatasetFileRecord(
                    file_id=file_id,
                    dataset_id=dataset_id,
                    relative_path=rel[:390],
                    file_size=0,
                    sha256_hash="",
                    detected_format="unknown",
                    processing_status="Failed",
                    error_message=str(exc)[:240],
                    record_count=0,
                )
            )

    d.local_path = str(src.resolve())
    d.download_status = "local_imported"
    d.file_count = min(len(candidates), max_files)
    d.total_bytes = total_bytes
    d.sha256_manifest_json = json.dumps(manifest)
    d.processing_status = "Processed" if not failed_files else "Processed with warnings"
    d.extraction_summary_json = json.dumps({
        "status_counts": status_counts,
        "events_extracted": total_events,
        "duplicates_detected": duplicates,
        "truncated_by_max_files": len(candidates) > max_files,
        "datasets_dir": datasets_dir_display,
    })
    d.failed_files_json = json.dumps(failed_files[:200])
    d.updated_at = datetime.now(timezone.utc)

    _audit_dataset(
        db,
        dataset_id=dataset_id,
        actor=actor,
        action="DATASET_LOCAL_IMPORTED",
        details={"path": d.local_path, "files": d.file_count, "duplicates": duplicates, "failed": len(failed_files)},
    )
    db.commit()
    db.refresh(d)
    return get_dataset_detail(db, dataset_id)


def request_dataset_download(db: Session, dataset_id: str, *, actor: str) -> dict[str, Any]:
    """Never silently download remote datasets; record pending_approval & enforce licence check."""
    d = db.query(DatasetRecord).filter(DatasetRecord.dataset_id == dataset_id).first()
    if not d:
        raise NotFoundError(f"Dataset '{dataset_id}' not found.")
    if d.training_permitted == "prohibited":
        d.download_status = "blocked_licence"
        msg = f"Download blocked pending review: dataset '{d.name}' has restrictive/prohibited terms."
    else:
        d.download_status = "pending_approval"
        msg = (
            f"Approval required before downloading '{d.name}' ({d.size_label}). "
            f"Licence: {d.licence_name}. Automatic external downloads are disabled."
        )
    d.updated_at = datetime.now(timezone.utc)
    _audit_dataset(db, dataset_id=dataset_id, actor=actor, action="DATASET_DOWNLOAD_REQUESTED", details={"status": d.download_status, "licence": d.licence_name})
    db.commit()
    return {
        "dataset_id": d.dataset_id,
        "download_status": d.download_status,
        "approval_required": True,
        "licence_name": d.licence_name,
        "training_permitted": d.training_permitted,
        "message": msg,
        "source_url": d.source_url,
    }


def list_dataset_audit_logs(db: Session, *, dataset_id: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
    q = db.query(DatasetAuditLog)
    if dataset_id:
        q = q.filter(DatasetAuditLog.dataset_id == dataset_id)
    rows = q.order_by(DatasetAuditLog.created_at.desc(), DatasetAuditLog.log_id.desc()).limit(limit).all()
    return [
        {
            "log_id": r.log_id,
            "dataset_id": r.dataset_id,
            "actor": r.actor,
            "action": r.action,
            "details": json.loads(r.details_json or "{}"),
            "created_at": r.created_at.isoformat() if r.created_at else None,
        }
        for r in rows
    ]
