"""Isolated benchmark evaluation and strictly separated training-data preparation."""

from __future__ import annotations

import io
import json
import shutil
import tempfile
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from ..config import TRAINING_DIR, load_settings
from ..core.errors import ValidationError
from ..core.vault import EvidenceVault
from ..database import Base
from ..demo.generator import SYNTHETIC_BENCHMARK_GROUND_TRUTH, build_synthetic_benchmark_payloads
from ..intelligence.assistant import answer_case_question
from ..intelligence.case_pipeline import correlate_case, process_evidence_file
from ..models import AnomalyFinding, BenchmarkRun, Case, DatasetRecord, Entity, EvidenceFile, InvestigationEvent, RelationshipEdge


TRAINING_CATEGORIES: list[str] = [
    "evidence_grounded_qa",
    "timeline_explanations",
    "entity_relationships",
    "cross_evidence_correlation",
    "contradiction_identification",
    "anomaly_explanations",
    "evidence_citations",
    "uncertainty_handling",
]


def _build_authorized_synthetic_training_corpus() -> list[dict[str, Any]]:
    """
    Create 24 structured, source-cited synthetic training examples strictly disjoint
    from evaluation benchmark cases (CW-BENCH-SYNTH-001 & CW-SYNTH-ADVANCED-001).
    """
    corpus = [
        # 1. Evidence-grounded question answering (3 examples)
        (
            "evidence_grounded_qa",
            "CW-TRAIN-SYNTH-01",
            ["EVD-TRN-101 (chat_train.txt line 2)", "EVD-TRN-102 (cdr_train.csv row 3)"],
            "Which terminal logged the badge swipe for Trainer Alpha?",
            "Badge TRN-401 swiped at North Annex Door at 2026-11-04T08:12:00+05:30 [EVD-TRN-101 | line 2], matching outgoing call metadata from +91-9800011122 [EVD-TRN-102 | row 3].",
        ),
        (
            "evidence_grounded_qa",
            "CW-TRAIN-SYNTH-01",
            ["EVD-TRN-103 (dispatch_train.eml)"],
            "What attachment name was referenced in the training dispatch email?",
            "The email references 'pallet_manifest_nov04.csv' sent from dispatch.train@example.local to ops.train@example.local [EVD-TRN-103 | eml:message].",
        ),
        (
            "evidence_grounded_qa",
            "CW-TRAIN-SYNTH-02",
            ["EVD-TRN-201 (sqlite_train.db row 4)"],
            "Did browser history on Workstation T2 record any external file sync URL?",
            "Chromium visits table records 'https://sync-train.example.local/pkg' visited at 2026-11-05T14:22:10+00:00 [EVD-TRN-201 | sqlite:visits row #4].",
        ),
        # 2. Timeline explanations (3 examples)
        (
            "timeline_explanations",
            "CW-TRAIN-SYNTH-01",
            ["EVD-TRN-101 (line 1)", "EVD-TRN-102 (row 2)", "EVD-TRN-103 (Date header)"],
            "Explain the sequence of morning events in UTC and +05:30.",
            "Events occurred between 02:35:00 UTC (08:05 IST) [EVD-TRN-101 | line 1] and 02:45:00 UTC (08:15 IST) [EVD-TRN-103 | eml:message], sorted using normalized UTC keys while retaining original offsets.",
        ),
        (
            "timeline_explanations",
            "CW-TRAIN-SYNTH-02",
            ["EVD-TRN-202 (syslog line 8)", "EVD-TRN-203 (gps_train.csv row 5)"],
            "Why is the syslog entry flagged next to the GPS record?",
            "The syslog entry 'Nov  5 19:50:00' lacks a timezone offset and is labelled TZ:UNKNOWN [EVD-TRN-202 | line 8], whereas GPS telemetry specifies +05:30 [EVD-TRN-203 | row 5].",
        ),
        (
            "timeline_explanations",
            "CW-TRAIN-SYNTH-03",
            ["EVD-TRN-301 (cdr_train.csv row 9)"],
            "Where are records without timestamps placed on the timeline?",
            "Records lacking valid timestamps are marked is_missing_timestamp=true and placed at the end with sort_key 9999-99-99T99:99:99 so chronology is never guessed [EVD-TRN-301 | row 9].",
        ),
        # 3. Entity relationships (3 examples)
        (
            "entity_relationships",
            "CW-TRAIN-SYNTH-01",
            ["EVD-TRN-104 (contacts_train.vcf vcard #1)"],
            "What connects person 'Neha Joshi' to phone +91-9800011122?",
            "A direct OWNS_PHONE relationship extracted from vCard #1 links 'Neha Joshi' to '+91-9800011122' and email 'neha.j@example.local' [EVD-TRN-104 | vcard #1].",
        ),
        (
            "entity_relationships",
            "CW-TRAIN-SYNTH-02",
            ["EVD-TRN-204 (pcap_train.pcap packet #3)"],
            "How are 192.0.2.50 and 198.51.100.88 related in the packet trace?",
            "A direct CONNECTED_TO TCP packet edge links source 192.0.2.50:52110 to destination 198.51.100.88:443 [EVD-TRN-204 | pcap packet #3].",
        ),
        (
            "entity_relationships",
            "CW-TRAIN-SYNTH-03",
            ["EVD-TRN-302 (chat_train.txt line 7)"],
            "Is the MENTIONED_TOGETHER link between 'R. Nair' and 'TRN-BAY-7' confirmed?",
            "No. Co-occurrence in the same chat line produces an inferred MENTIONED_TOGETHER hypothesis (confidence 0.62) requiring investigator review [EVD-TRN-302 | line 7].",
        ),
        # 4. Cross-evidence correlation (3 examples)
        (
            "cross_evidence_correlation",
            "CW-TRAIN-SYNTH-01",
            ["EVD-TRN-101 (line 4)", "EVD-TRN-102 (row 3)", "EVD-TRN-105 (photo_train.jpg EXIF)"],
            "Which identifier links the chat log, call records, and tablet inventory?",
            "IMEI 357100001234567 appears independently in chat [EVD-TRN-101 | line 4], CDR [EVD-TRN-102 | row 3], and device plist [EVD-TRN-105 | plist:$.IMEI].",
        ),
        (
            "cross_evidence_correlation",
            "CW-TRAIN-SYNTH-02",
            ["EVD-TRN-202 (auth_train.log line 4)", "EVD-TRN-204 (pcap_train.pcap packet #1)"],
            "How do network logs and packet capture reinforce IP 203.0.113.99?",
            "SSH login acceptance from 203.0.113.99 for account ops_trn [EVD-TRN-202 | line 4] aligns within 60 seconds with TCP flows involving 203.0.113.99 [EVD-TRN-204 | pcap packet #1].",
        ),
        (
            "cross_evidence_correlation",
            "CW-TRAIN-SYNTH-04",
            ["EVD-TRN-401 (manifest_train.xlsx)", "EVD-TRN-402 (gate_ocr_train.png)"],
            "Does image OCR corroborate the Excel vehicle manifest?",
            "OCR from the synthetic gate photo extracted vehicle plate MH-02-TR-1001 (confidence 0.94) [EVD-TRN-402 | OCR], matching row 2 of the Excel manifest [EVD-TRN-401 | Manifest row 2].",
        ),
        # 5. Contradiction identification (3 examples)
        (
            "contradiction_identification",
            "CW-TRAIN-SYNTH-02",
            ["EVD-TRN-203 (gps_train.csv row 2)", "EVD-TRN-203 (gps_train.csv row 3)"],
            "Are there physically implausible locations in the GPS tracker log?",
            "Two GPS records separated by 6 minutes show a ~95 km distance between Sector A and Depot West, flagged as a Location & Time Conflict requiring clock/sensor verification [EVD-TRN-203 | rows 2-3].",
        ),
        (
            "contradiction_identification",
            "CW-TRAIN-SYNTH-03",
            ["EVD-TRN-303 (spoofed_train.jpg)"],
            "Why was 'spoofed_train.jpg' flagged with a high-priority alert?",
            "Magic-byte analysis detected '%PDF-' despite the '.jpg' extension, indicating an extension mismatch [EVD-TRN-303 | magic_byte_extension_check].",
        ),
        (
            "contradiction_identification",
            "CW-TRAIN-SYNTH-04",
            ["EVD-TRN-403 (chat_a.txt)", "EVD-TRN-404 (chat_b.txt)"],
            "Why do two files show identical SHA-256 digests under different filenames?",
            "Both uploads share the identical SHA-256 fingerprint, indicating duplicate evidence content rather than independent corroboration [EVD-TRN-403, EVD-TRN-404 | sha256_exact_match].",
        ),
        # 6. Anomaly explanations (3 examples)
        (
            "anomaly_explanations",
            "CW-TRAIN-SYNTH-01",
            ["EVD-TRN-106 (photo_stripped.jpg)"],
            "What does missing EXIF DateTimeOriginal mean for an uploaded JPEG?",
            "Stripped EXIF tags commonly occur when photos are re-saved by messaging apps or edited; it is a metadata completeness finding, not proof of tampering [EVD-TRN-106 | exif_completeness_check].",
        ),
        (
            "anomaly_explanations",
            "CW-TRAIN-SYNTH-02",
            ["EVD-TRN-205 (unparsed.bin)"],
            "Why is an unknown binary listed under anomalies?",
            "Unsupported binary format means file contents could not be parsed onto the timeline; original bytes remain safely hashed in the vault [EVD-TRN-205 | extraction_status_audit].",
        ),
        (
            "anomaly_explanations",
            "CW-TRAIN-SYNTH-03",
            ["EVD-TRN-304 (log_gap.txt)"],
            "How should an unusual 6-hour timeline gap be interpreted?",
            "A gap indicates no recorded events during that window, possibly due to device shutdown, missing log rotation, or normal inactivity; verify against power/syslog records [EVD-TRN-304 | timeline_gap_detector].",
        ),
        # 7. Evidence citations (3 examples)
        (
            "evidence_citations",
            "CW-TRAIN-SYNTH-01",
            ["EVD-TRN-102 (row 4)", "EVD-TRN-103 (eml:message)"],
            "Provide exact source citations for the 08:20 transfer confirmation.",
            "Supporting records: [EVD-TRN-102 | row 4 | 2026-11-04T08:20:00+05:30] call record and [EVD-TRN-103 | eml:message | Tue, 04 Nov 2026 08:21:00 +0530] email header.",
        ),
        (
            "evidence_citations",
            "CW-TRAIN-SYNTH-02",
            ["EVD-TRN-202 (line 12)", "EVD-TRN-204 (pcap packet #5)"],
            "Cite sources for SSH access from 198.51.100.42.",
            "Citations: [EVD-TRN-202 | line 12] Linux auth.log SSH failure entry and [EVD-TRN-204 | pcap packet #5] IPv4 TCP connection packet.",
        ),
        (
            "evidence_citations",
            "CW-TRAIN-SYNTH-04",
            ["EVD-TRN-405 (cam_train.mp4 frame @0.50s)"],
            "Which evidence reference supports the vehicle sighting in the video?",
            "Video frame OCR citation: [EVD-TRN-405 | video frame @0.50s] extracted from sampled frame via FFmpeg + local OCR.",
        ),
        # 8. Uncertainty handling (3 examples)
        (
            "uncertainty_handling",
            "CW-TRAIN-SYNTH-01",
            ["EVD-TRN-107 (corrupt_clip.mp4)"],
            "What happened inside the corrupted video clip?",
            "Information unavailable: the MP4 container lacks a readable 'moov' atom and ended as Corrupted; CASEWEAVE refuses to guess unextracted video contents [EVD-TRN-107 | video_header_parser].",
        ),
        (
            "uncertainty_handling",
            "CW-TRAIN-SYNTH-03",
            ["EVD-TRN-305 (roster.csv row 3)", "EVD-TRN-306 (chat.txt line 1)"],
            "Are 'N. Joshi' and 'Neha Joshi' automatically the same person?",
            "Unverified hypothesis (similarity 0.88): initial+surname overlap is surfaced as a human-review proposal and never merged automatically [EVD-TRN-305, EVD-TRN-306 | entity_resolution_check].",
        ),
        (
            "uncertainty_handling",
            "CW-TRAIN-SYNTH-04",
            ["EVD-TRN-406 (voice_note.wav)"],
            "What did the guard say in the voice note?",
            "Spoken content cannot be reported unless local Whisper model weights are installed and transcription succeeds; only container metadata (duration/sample rate) is confirmed [EVD-TRN-406 | Audio Container Tags].",
        ),
    ]
    examples: list[dict[str, Any]] = []
    for idx, (cat, case_ref, refs, prompt_txt, answer_txt) in enumerate(corpus, start=1):
        examples.append({
            "example_id": f"TRN-EX-{idx:03d}",
            "split": "training_only_synthetic",
            "benchmark_disjoint": True,
            "synthetic": True,
            "training_case_ref": case_ref,
            "category": cat,
            "source_provenance": "CASEWEAVE-Authorized-Synthetic-Train-Corpus",
            "licence": "CC0-1.0",
            "source_references": refs,
            "messages": [
                {
                    "role": "system",
                    "content": "You are CASEWEAVE's local forensic assistant. Answer strictly from cited evidence, distinguish facts from unverified hypotheses, and state uncertainty honestly.",
                },
                {"role": "user", "content": prompt_txt},
                {"role": "assistant", "content": answer_txt},
            ],
            "instruction": prompt_txt,
            "output": answer_txt,
            "requires_human_review": False,
        })
    return examples


def run_sovereign_benchmark(db: Session, *, actor: str = "Benchmark Evaluator") -> dict[str, Any]:
    """
    Execute an isolated synthetic ground-truth benchmark against CASEWEAVE v2's pipeline.
    Runs in a temporary SQLite DB and temporary vault copies without altering user cases.
    """
    t0 = time.perf_counter()
    settings = load_settings()
    tmp_dir = Path(tempfile.mkdtemp(prefix="cw_v2_bench_"))
    bench_db_path = tmp_dir / "bench.db"
    eng = create_engine(f"sqlite:///{bench_db_path.as_posix()}", connect_args={"check_same_thread": False}, future=True)
    Base.metadata.create_all(bind=eng)
    BenchSession = sessionmaker(autocommit=False, autoflush=False, bind=eng, future=True)

    cid = "BENCH-ISO-001"
    metrics: dict[str, Any] = {}
    try:
        with BenchSession() as bdb:
            c_obj = Case(
                case_id=cid,
                title="Isolated Synthetic Ground-Truth Benchmark",
                case_reference="BENCH-ISO",
                description="Ephemeral benchmark evaluation case.",
                lead_investigator=actor,
                status="active",
                is_demo=True,
            )
            bdb.add(c_obj)
            bdb.commit()

            payloads = build_synthetic_benchmark_payloads()
            for idx, (fname, raw_bytes) in enumerate(payloads, start=1):
                ev_id = f"EVD-ISO-{idx:03d}"
                # Store inside temp dir rather than production vault
                v_file = tmp_dir / f"vault_{ev_id}_{fname}"
                w_file = tmp_dir / f"work_{ev_id}_{fname}"
                v_file.write_bytes(raw_bytes)
                w_file.write_bytes(raw_bytes)
                import hashlib

                sha = hashlib.sha256(raw_bytes).hexdigest()
                ef = EvidenceFile(
                    evidence_id=ev_id,
                    case_id=cid,
                    original_filename=fname,
                    original_relative_path=fname,
                    safe_filename=fname,
                    stored_vault_path=str(v_file),
                    working_copy_path=str(w_file),
                    file_size=len(raw_bytes),
                    sha256_hash=sha,
                    status="Uploaded",
                    uploaded_by=actor,
                    pre_hash_verified=True,
                    post_hash_verified=True,
                    is_synthetic=True,
                )
                bdb.add(ef)
                bdb.commit()
                process_evidence_file(bdb, ef, settings, actor=actor)

            correlate_case(bdb, cid, actor=actor)

            files = bdb.query(EvidenceFile).filter(EvidenceFile.case_id == cid).all()
            events = bdb.query(InvestigationEvent).filter(InvestigationEvent.case_id == cid).order_by(InvestigationEvent.sort_key.asc()).all()
            entities = bdb.query(Entity).filter(Entity.case_id == cid).all()
            edges = bdb.query(RelationshipEdge).filter(RelationshipEdge.case_id == cid).all()
            findings = bdb.query(AnomalyFinding).filter(AnomalyFinding.case_id == cid).all()

            gt = SYNTHETIC_BENCHMARK_GROUND_TRUTH
            extracted_ok = sum(1 for f in files if f.status in {"Successfully analysed", "Partially analysed"})
            extraction_rate = round(extracted_ok / max(1, len(payloads)), 4)

            found_keys = {(e.entity_type, e.normalized_value) for e in entities}
            expected_keys = set(gt["expected_entities"])
            tp_ent = len(expected_keys.intersection(found_keys))
            entity_recall = round(tp_ent / max(1, len(expected_keys)), 4)

            cross_entities = [e for e in entities if len(json.loads(e.source_evidence_ids_json or "[]")) >= 2]
            sort_keys = [ev.sort_key for ev in events if not ev.is_missing_timestamp]
            timeline_sorted = sort_keys == sorted(sort_keys)
            tz_preserved = any(ev.timezone_info == "UNKNOWN" for ev in events) and any(ev.timezone_info != "UNKNOWN" for ev in events)

            found_cats = {f.category for f in findings}
            expected_cats = set(gt["expected_conflict_categories"])
            anomaly_recall = round(len(expected_cats.intersection(found_cats)) / max(1, len(expected_cats)), 4)

            qa = answer_case_question(bdb, cid, "Are there conflicting timestamps?", settings)
            qa_citations = len(qa.get("citations", []))
            integrity_ok = all(f.pre_hash_verified and f.post_hash_verified for f in files)
            traced_edges = sum(1 for e in edges if json.loads(e.supporting_evidence_ids_json or "[]"))
            edge_traceability = round(traced_edges / max(1, len(edges)), 4)

            duration_ms = int((time.perf_counter() - t0) * 1000)
            passed = (
                extraction_rate == 1.0
                and entity_recall >= 0.85
                and len(cross_entities) >= gt["expected_min_cross_file_entities"]
                and timeline_sorted
                and anomaly_recall == 1.0
                and qa_citations >= 1
                and integrity_ok
                and edge_traceability >= 0.9
            )
            metrics = {
                "split": "benchmark_isolated",
                "files_evaluated": len(files),
                "extraction_success_rate": extraction_rate,
                "entity_ground_truth_recall": entity_recall,
                "entities_total": len(entities),
                "cross_file_entities_matched": len(cross_entities),
                "events_total": len(events),
                "timeline_chronological_ok": timeline_sorted,
                "timezone_preservation_ok": tz_preserved,
                "anomaly_expected_recall": anomaly_recall,
                "anomalies_detected": len(findings),
                "edges_total": len(edges),
                "edge_source_traceability_rate": edge_traceability,
                "assistant_citation_count": qa_citations,
                "offline_mode": True,
                "pre_post_hash_integrity_ok": integrity_ok,
                "duration_ms": duration_ms,
            }
    finally:
        eng.dispose()
        shutil.rmtree(tmp_dir, ignore_errors=True)

    run_id = f"BNCH-{uuid.uuid4().hex[:8].upper()}"
    rec = BenchmarkRun(
        run_id=run_id,
        suite_name="CASEWEAVE-v2-Synthetic-MultiSource-Benchmark",
        passed=bool(metrics.get("extraction_success_rate") == 1.0 and passed),
        duration_ms=int(metrics.get("duration_ms", 0)),
        metrics_json=json.dumps(metrics),
    )
    db.add(rec)
    db.commit()
    return {
        "run_id": run_id,
        "suite_name": rec.suite_name,
        "passed": rec.passed,
        "duration_ms": rec.duration_ms,
        "metrics": metrics,
        "created_at": rec.created_at.isoformat() if rec.created_at else None,
    }


def list_benchmark_runs(db: Session, limit: int = 20) -> list[dict[str, Any]]:
    rows = db.query(BenchmarkRun).order_by(BenchmarkRun.created_at.desc()).limit(limit).all()
    return [
        {
            "run_id": r.run_id,
            "suite_name": r.suite_name,
            "passed": r.passed,
            "duration_ms": r.duration_ms,
            "metrics": json.loads(r.metrics_json or "{}"),
            "created_at": r.created_at.isoformat() if r.created_at else None,
        }
        for r in rows
    ]


def prepare_training_examples(
    db: Session,
    *,
    dataset_ids: list[str],
    include_synthetic_benchmark_cases: bool = False,
    max_examples_per_category: int = 25,
) -> dict[str, Any]:
    """
    Prepare strictly licence-checked, separated JSONL training-candidate examples.
    Never uses benchmark cases unless explicitly requested, never uses restricted datasets,
    and NEVER begins model fine-tuning automatically.
    """
    TRAINING_DIR.mkdir(parents=True, exist_ok=True)
    approved_datasets: list[DatasetRecord] = []
    rejected_datasets: list[dict[str, str]] = []

    for did in dataset_ids:
        ds = db.query(DatasetRecord).filter(DatasetRecord.dataset_id == did).first()
        if not ds:
            rejected_datasets.append({"dataset_id": did, "reason": "Dataset not found in registry."})
            continue
        if ds.training_permitted != "allowed":
            rejected_datasets.append({
                "dataset_id": did,
                "reason": f"Training gate blocked: training_permitted='{ds.training_permitted}' (licence: {ds.licence_name}).",
            })
            continue
        if ds.download_status != "local_imported":
            rejected_datasets.append({
                "dataset_id": did,
                "reason": f"Dataset not imported locally yet (download_status='{ds.download_status}').",
            })
            continue
        approved_datasets.append(ds)

    if dataset_ids and not approved_datasets and not include_synthetic_benchmark_cases:
        raise ValidationError(
            "No approved local datasets passed licence & import checks: "
            + "; ".join(f"{r['dataset_id']} ({r['reason']})" for r in rejected_datasets)
        )

    examples: list[dict[str, Any]] = []
    if include_synthetic_benchmark_cases:
        # Strict split separation: build authorized training-only examples disjoint from evaluation benchmark cases
        by_cat: dict[str, int] = {}
        for item in _build_authorized_synthetic_training_corpus():
            c_name = item["category"]
            if by_cat.get(c_name, 0) < max_examples_per_category:
                examples.append(item)
                by_cat[c_name] = by_cat.get(c_name, 0) + 1

    for ds in approved_datasets:
        examples.append({
            "split": "training_candidate_licensed_local",
            "category": "source_citation",
            "source_provenance": f"{ds.dataset_id}:{ds.name}",
            "licence": ds.licence_name,
            "instruction": f"Summarize extracted file inventory and provenance for {ds.name}.",
            "target_output_guidelines": f"Imported {ds.file_count} verified local files ({ds.total_bytes} bytes) under {ds.licence_name}.",
            "requires_human_review": True,
        })

    ts_slug = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    out_file = TRAINING_DIR / f"training_candidates_{ts_slug}.jsonl"
    out_file.write_text("\n".join(json.dumps(ex) for ex in examples) + ("\n" if examples else ""), encoding="utf-8")

    return {
        "status": "prepared_not_trained",
        "fine_tuning_started": False,
        "approval_required_for_training": True,
        "output_path": str(out_file),
        "examples_count": len(examples),
        "categories_covered": sorted({e["category"] for e in examples}),
        "approved_datasets": [d.dataset_id for d in approved_datasets],
        "rejected_datasets": rejected_datasets,
        "benchmark_separation_enforced": True,
    }
