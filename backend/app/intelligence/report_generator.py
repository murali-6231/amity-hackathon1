"""Reproducible evidence-linked PDF and JSON forensic report generator for CASEWEAVE v2."""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pypdf import PdfReader
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy.orm import Session

from ..config import REPORTS_DIR, ensure_directories, load_settings
from ..models import (
    AnomalyFinding,
    Case,
    ContradictionRecord,
    DevilsAdvocateChallenge,
    Entity,
    EntityResolutionProposal,
    EvidenceCustodyEvent,
    EvidenceFile,
    EvidenceGap,
    EvidenceSelectionDecision,
    InvestigationEvent,
    InvestigationHypothesis,
    InvestigatorFeedbackEntry,
    InvestigatorReview,
    RelationshipEdge,
    SimulationRun,
    ValidatedLearningRecord,
)
from .approach3.common import (
    PAIRWISE_SCORER_ALGORITHM_ID,
    PAIRWISE_SCORER_ALGORITHM_LABEL,
    get_active_policy,
    loads_json as _a3_loads_json,
)
from .contradiction_engine import serialize_contradiction
from .devils_advocate_engine import serialize_challenge
from .evidence_shadow_engine import serialize_evidence_gap
from .graph_engine import _confidence_metadata
from .hypothesis_engine import serialize_hypothesis
from .simulation_engine import serialize_simulation


NAVY = colors.HexColor("#0F172A")
LIGHT_BG = colors.HexColor("#F1F5F9")
BORDER = colors.HexColor("#CBD5E1")
AMBER_BG = colors.HexColor("#FEF3C7")
AMBER_TXT = colors.HexColor("#92400E")
BLUE_ACCENT = colors.HexColor("#1D4ED8")


def _esc(text: object) -> str:
    return str(text if text is not None else "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _add_page_number(canvas, doc) -> None:
    canvas.saveState()
    canvas.setFont("Helvetica", 8)
    canvas.setFillColor(colors.HexColor("#64748B"))
    canvas.drawString(16 * mm, 12 * mm, "CASEWEAVE v2 — Sovereign Local Digital Forensics Report (Machine Aid vs Investigator Review Separated)")
    canvas.drawRightString(A4[0] - 16 * mm, 12 * mm, f"Page {doc.page}")
    canvas.restoreState()


def build_case_report_bundle(db: Session, case_id: str, *, generated_by: str) -> dict[str, Any]:
    """Assemble deterministic report data clearly separating machine outputs from investigator decisions."""
    case_obj = db.query(Case).filter(Case.case_id == case_id).first()
    if not case_obj:
        raise ValueError(f"Case '{case_id}' not found.")

    settings = load_settings()
    evidence_files = db.query(EvidenceFile).filter(EvidenceFile.case_id == case_id).order_by(EvidenceFile.evidence_id.asc()).all()
    custody_events = (
        db.query(EvidenceCustodyEvent)
        .filter(EvidenceCustodyEvent.case_id == case_id)
        .order_by(EvidenceCustodyEvent.created_at.asc(), EvidenceCustodyEvent.custody_id.asc())
        .all()
    )
    events = db.query(InvestigationEvent).filter(InvestigationEvent.case_id == case_id).order_by(InvestigationEvent.sort_key.asc(), InvestigationEvent.event_id.asc()).all()
    entities = db.query(Entity).filter(Entity.case_id == case_id).order_by(Entity.mention_count.desc(), Entity.entity_id.asc()).all()
    edges = db.query(RelationshipEdge).filter(RelationshipEdge.case_id == case_id).order_by(RelationshipEdge.weight.desc(), RelationshipEdge.edge_id.asc()).all()
    proposals = db.query(EntityResolutionProposal).filter(EntityResolutionProposal.case_id == case_id).order_by(EntityResolutionProposal.proposal_id.asc()).all()
    findings = db.query(AnomalyFinding).filter(AnomalyFinding.case_id == case_id).order_by(AnomalyFinding.finding_id.asc()).all()
    contradictions = db.query(ContradictionRecord).filter(ContradictionRecord.case_id == case_id).order_by(ContradictionRecord.contradiction_id.asc()).all()
    hypotheses = db.query(InvestigationHypothesis).filter(InvestigationHypothesis.case_id == case_id).order_by(InvestigationHypothesis.confidence.desc(), InvestigationHypothesis.hypothesis_id.asc()).all()
    challenges = db.query(DevilsAdvocateChallenge).filter(DevilsAdvocateChallenge.case_id == case_id).order_by(DevilsAdvocateChallenge.challenge_id.asc()).all()
    gaps = db.query(EvidenceGap).filter(EvidenceGap.case_id == case_id).order_by(EvidenceGap.priority_score.desc(), EvidenceGap.gap_id.asc()).all()
    simulations = db.query(SimulationRun).filter(SimulationRun.case_id == case_id).order_by(SimulationRun.created_at.desc(), SimulationRun.simulation_id.asc()).all()
    reviews = db.query(InvestigatorReview).filter(InvestigatorReview.case_id == case_id).order_by(InvestigatorReview.created_at.asc(), InvestigatorReview.review_id.asc()).all()

    # Non-destructive Approach 3 read-only telemetry for this case:
    # - Scope decisions strictly to task_type == "evidence_selection" so repeated report generation
    #   (which logs its own task_type="report_generation" telemetry row) preserves reproducible report_content_sha256!
    # - Unverified feedback is strictly excluded from verified learning records.
    a3_decisions = (
        db.query(EvidenceSelectionDecision)
        .filter(
            EvidenceSelectionDecision.case_id == case_id,
            EvidenceSelectionDecision.is_benchmark_run == False,  # noqa: E712
            EvidenceSelectionDecision.task_type == "evidence_selection",
        )
        .order_by(EvidenceSelectionDecision.created_at.desc(), EvidenceSelectionDecision.decision_id.asc())
        .all()
    )
    a3_feedback = (
        db.query(InvestigatorFeedbackEntry)
        .filter(
            InvestigatorFeedbackEntry.case_deleted == False,  # noqa: E712
            (
                (InvestigatorFeedbackEntry.associated_case_id == case_id)
                | (InvestigatorFeedbackEntry.ui_case_id == case_id)
            ),
        )
        .order_by(InvestigatorFeedbackEntry.created_at.desc())
        .all()
    )
    a3_verified_learning = (
        db.query(ValidatedLearningRecord)
        .filter(ValidatedLearningRecord.source_case_id == case_id, ValidatedLearningRecord.validation_result == "verified")
        .all()
    )
    active_pol, _ = get_active_policy(db)
    active_pol_label = (
        PAIRWISE_SCORER_ALGORITHM_LABEL
        if active_pol.algorithm_name == PAIRWISE_SCORER_ALGORITHM_ID
        else ("Deterministic Baseline Scorer" if "baseline" in active_pol.algorithm_name else active_pol.algorithm_name)
    )
    fb_outcome_counts: dict[str, int] = {}
    fb_status_counts: dict[str, int] = {}
    for fb in a3_feedback:
        fb_outcome_counts[fb.validation_outcome] = fb_outcome_counts.get(fb.validation_outcome, 0) + 1
        fb_status_counts[fb.status] = fb_status_counts.get(fb.status, 0) + 1
    approach3_summary = {
        "active_policy_version": active_pol.policy_version,
        "active_algorithm_label": active_pol_label,
        "genuine_rl_implemented": False,
        "decisions_total": len(a3_decisions),
        "abstained_decisions_count": sum(1 for d in a3_decisions if d.completion_status == "abstained"),
        "escalated_decisions_count": sum(1 for d in a3_decisions if d.completion_status == "escalated_human_review"),
        "revised_decisions_count": sum(1 for d in a3_decisions if (d.reasoning_loops or 0) > 0),
        "latest_decisions": [
            {
                "decision_id": d.decision_id,
                "task_type": d.task_type,
                "policy_version": d.policy_version,
                "selected_evidence_ids": _a3_loads_json(d.selected_evidence_ids_json, []),
                "total_rejected_count": int(_a3_loads_json(d.decision_details_json, {}).get("total_rejected_count", len(_a3_loads_json(d.rejected_evidence_ids_json, [])))),
                "confidence_score": _a3_loads_json(d.confidence_assessment_json, {}).get("confidence_score"),
                "stance": _a3_loads_json(d.confidence_assessment_json, {}).get("stance"),
                "abstained": bool(_a3_loads_json(d.confidence_assessment_json, {}).get("abstained", False)),
                "reasoning_loops": int(d.reasoning_loops or 0),
                "completion_status": d.completion_status,
                "has_initial_snapshot": bool(_a3_loads_json(d.initial_snapshot_json, {})),
                "created_at": d.created_at.isoformat() if d.created_at else None,
            }
            for d in a3_decisions[:10]
        ],
        "feedback_summary": {
            "total": len(a3_feedback),
            "by_validation_outcome": dict(sorted(fb_outcome_counts.items())),
            "by_status": dict(sorted(fb_status_counts.items())),
            "unverified_excluded_from_learning": sum(1 for fb in a3_feedback if fb.validation_outcome != "ACCEPTED"),
        },
        "verified_learning_records_count": len(a3_verified_learning),
        "separation_notice": "Unverified, quarantined, rejected, or clarification-pending feedback is strictly excluded from verified learning records and never alters established conclusions.",
    }

    all_limitations: list[str] = []
    evidence_inv = []
    for ef in evidence_files:
        lims = json.loads(ef.limitations_json or "[]")
        for l in lims:
            all_limitations.append(f"{ef.evidence_id} ({ef.original_filename}): {l}")
        evidence_inv.append({
            "evidence_id": ef.evidence_id,
            "original_filename": ef.original_filename,
            "file_size": ef.file_size,
            "sha256_hash": ef.sha256_hash,
            "detected_format": ef.detected_format,
            "extension_mismatch": ef.extension_mismatch,
            "status": ef.status,
            "extraction_method": ef.extraction_method,
            "pre_hash_verified": bool(getattr(ef, "pre_hash_verified", False)),
            "post_hash_verified": bool(getattr(ef, "post_hash_verified", False)),
            "acquired_at": ef.acquired_at.isoformat() if getattr(ef, "acquired_at", None) else (ef.uploaded_at.isoformat() if ef.uploaded_at else None),
            "access_count": int(getattr(ef, "access_count", 0) or 0),
            "is_duplicate_of": ef.is_duplicate_of,
            "is_synthetic": ef.is_synthetic,
            "warnings": json.loads(ef.warnings_json or "[]"),
            "limitations": lims,
            "plain_summary": ef.plain_summary or ef.extraction_summary,
        })

    investigator_approved = {
        "confirmed_findings": [
            {
                "finding_id": f.finding_id,
                "title": f.title,
                "reviewed_by": f.reviewed_by,
                "reviewed_at": f.reviewed_at.isoformat() if f.reviewed_at else None,
                "investigator_notes": f.investigator_notes,
            }
            for f in findings
            if f.verification_status == "Confirmed"
        ],
        "confirmed_hypotheses": [serialize_hypothesis(h) for h in hypotheses if h.status == "investigator_confirmed"],
        "resolved_contradictions": [serialize_contradiction(c) for c in contradictions if c.resolution_status in {"resolved_verified", "resolved_timezone_or_format"}],
        "reviewed_entity_resolutions": [
            {
                "proposal_id": p.proposal_id,
                "entity_a_label": p.entity_a_label,
                "entity_b_label": p.entity_b_label,
                "status": p.status,
                "reviewed_by": p.reviewed_by,
                "notes": p.notes,
            }
            for p in proposals
            if p.status != "pending"
        ],
        "review_audit_trail": [
            {
                "review_id": r.review_id,
                "target_type": r.target_type,
                "target_id": r.target_id,
                "decision": r.decision,
                "previous_status": r.previous_status,
                "new_status": r.new_status,
                "notes": r.notes,
                "reviewer": r.reviewer,
                "is_investigator_approved": bool(r.is_investigator_approved),
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in reviews
        ],
        "ai_interpretations_reviewed": [
            {
                "review_id": r.review_id,
                "target_id": r.target_id,
                "decision": r.decision,
                "notes": r.notes,
                "reviewer": r.reviewer,
                "is_investigator_approved": bool(r.is_investigator_approved),
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in reviews
            if r.target_type == "ai_interpretation"
        ],
    }

    core_payload = {
        "report_schema_version": "1.1.0",
        "classification_notice": {
            "policy": "Machine-generated extractions, findings, AI interpretations, hypotheses, challenges, and simulations are strictly separated from investigator-approved conclusions.",
            "never_auto_determines_guilt": True,
            "sha256_scope": "SHA-256 verification confirms bit-identity with uploaded files and does not independently establish external legal chain of custody.",
        },
        "epistemic_summary": {
            "deterministic_findings_count": len(findings),
            "investigator_confirmed_findings_count": len(investigator_approved["confirmed_findings"]),
            "investigator_rejected_findings_count": sum(1 for f in findings if f.verification_status == "Rejected"),
            "findings_pending_verification_count": sum(1 for f in findings if f.verification_status in {"Requires verification", "Requires further examination"}),
            "unverified_hypotheses_count": sum(1 for h in hypotheses if h.status != "investigator_confirmed"),
            "ai_interpretation_reviews_count": len(investigator_approved["ai_interpretations_reviewed"]),
            "non_evidentiary_simulations_count": len(simulations),
            "total_review_audit_entries": len(reviews),
        },
        "case": {
            "case_id": case_obj.case_id,
            "case_reference": case_obj.case_reference,
            "title": case_obj.title,
            "description": case_obj.description,
            "lead_investigator": case_obj.lead_investigator,
            "status": case_obj.status,
            "is_demo": case_obj.is_demo,
            "created_at": case_obj.created_at.isoformat() if case_obj.created_at else None,
        },
        "runtime_environment": {
            "ai_provider": settings.ai_provider,
            "ollama_model": settings.ollama_model if settings.ollama_enabled or settings.ai_provider == "ollama" else None,
            "privacy_mode": "localhost_only_offline_capable",
        },
        "evidence_inventory": evidence_inv,
        "custody_records": [
            {
                "custody_id": c.custody_id,
                "evidence_id": c.evidence_id,
                "event_action": c.event_action,
                "actor": c.actor,
                "sha256_observed": c.sha256_observed,
                "integrity_matched": c.integrity_matched,
                "notes": c.notes,
                "created_at": c.created_at.isoformat() if c.created_at else None,
            }
            for c in custody_events
        ],
        "timeline": [
            {
                "event_id": ev.event_id,
                "source_evidence_id": ev.source_evidence_id,
                "source_location": ev.source_location,
                "timestamp_original": ev.timestamp_original,
                "timestamp_normalized": ev.timestamp_normalized,
                "timezone_info": ev.timezone_info,
                "timestamp_precision": ev.timestamp_precision,
                "is_missing_timestamp": ev.is_missing_timestamp,
                "event_type": ev.event_type,
                "description": ev.description,
                "location": ev.location,
                "confidence": ev.confidence,
            }
            for ev in events
        ],
        "entities_and_relationships": {
            "entities": [
                {
                    "entity_id": e.entity_id,
                    "entity_type": e.entity_type,
                    "display_label": e.display_label,
                    "normalized_value": e.normalized_value,
                    "mention_count": e.mention_count,
                    "source_evidence_ids": json.loads(e.source_evidence_ids_json or "[]"),
                }
                for e in entities
            ],
            "relationships": [
                {
                    "edge_id": ed.edge_id,
                    "source_label": ed.source_label,
                    "relationship_type": ed.relationship_type,
                    "target_label": ed.target_label,
                    "origin": ed.relationship_origin,
                    "confidence": _confidence_metadata(ed.relationship_type, ed.relationship_origin, getattr(ed, "confidence", None))[0],
                    "confidence_basis": _confidence_metadata(ed.relationship_type, ed.relationship_origin, getattr(ed, "confidence", None))[1],
                    "match_reason": getattr(ed, "match_reason", "") or ed.description,
                    "supporting_evidence_ids": json.loads(ed.supporting_evidence_ids_json or "[]"),
                }
                for ed in edges
                if ed.relationship_type != "FOUND_IN_FILE"
            ],
        },
        "machine_generated_findings": [
            {
                "finding_id": f.finding_id,
                "category": f.category,
                "severity": f.severity,
                "title": f.title,
                "description": f.description,
                "supporting_evidence_ids": json.loads(f.supporting_evidence_ids_json or "[]"),
                "detection_method": f.detection_method,
                "explanation": f.explanation,
                "verification_status": f.verification_status,
                "is_machine_generated": True,
            }
            for f in findings
        ],
        "competing_hypotheses": [serialize_hypothesis(h) for h in hypotheses],
        "contradictions": [serialize_contradiction(c) for c in contradictions],
        "devils_advocate_challenges": [serialize_challenge(c) for c in challenges],
        "evidence_gaps": [serialize_evidence_gap(g) for g in gaps],
        "simulation_results": [serialize_simulation(s) for s in simulations],
        "investigator_approved_conclusions": investigator_approved,
        "approach3_summary": approach3_summary,
        "limitations": all_limitations or ["No processing limitations reported across uploaded files."],
    }

    canonical_json = json.dumps(core_payload, sort_keys=True, separators=(",", ":"), default=str)
    core_payload["report_content_sha256"] = hashlib.sha256(canonical_json.encode("utf-8")).hexdigest()
    core_payload["generated_at"] = datetime.now(timezone.utc).isoformat()
    core_payload["generated_by"] = generated_by
    return core_payload


def validate_generated_report(report_path: Path, expected_case_id: str) -> dict[str, Any]:
    """Verify the created PDF or JSON report exists, is non-empty, parses cleanly, and matches the case."""
    if not report_path.exists() or not report_path.is_file():
        raise RuntimeError(f"Report file was not created: {report_path.name}")
    size_bytes = report_path.stat().st_size
    if size_bytes <= 0:
        raise RuntimeError(f"Generated report file is empty (0 bytes): {report_path.name}")
    suffix = report_path.suffix.lower()
    if suffix == ".pdf":
        raw_head = report_path.read_bytes()[:8]
        if not raw_head.startswith(b"%PDF-"):
            raise RuntimeError(f"Generated file does not have a valid PDF header: {report_path.name}")
        reader = PdfReader(str(report_path))
        page_count = len(reader.pages)
        if page_count < 1:
            raise RuntimeError(f"Generated PDF contains zero pages: {report_path.name}")
        first_text = reader.pages[0].extract_text() or ""
        if expected_case_id not in first_text:
            raise RuntimeError(f"Generated PDF first page does not reference expected case '{expected_case_id}'.")
        return {"validated": True, "format": "pdf", "size_bytes": size_bytes, "page_count": page_count}
    if suffix == ".json":
        parsed = json.loads(report_path.read_text(encoding="utf-8"))
        actual_case_id = str(((parsed.get("case") or {}).get("case_id")) or "")
        if actual_case_id != expected_case_id:
            raise RuntimeError(f"JSON report case_id mismatch: expected '{expected_case_id}', got '{actual_case_id}'.")
        digest = str(parsed.get("report_content_sha256") or "")
        if len(digest) != 64:
            raise RuntimeError("JSON report is missing valid 64-character report_content_sha256 digest.")
        return {"validated": True, "format": "json", "size_bytes": size_bytes, "content_sha256": digest}
    raise RuntimeError(f"Unsupported report format '{suffix}'.")


def generate_case_json_report(db: Session, case_id: str, *, generated_by: str) -> Path:
    ensure_directories()
    bundle = build_case_report_bundle(db, case_id, generated_by=generated_by)
    ts_slug = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    uniq = uuid.uuid4().hex[:6]
    out_path = REPORTS_DIR / f"CASEWEAVE_v2_Report_{case_id}_{ts_slug}_{uniq}.json"
    out_path.write_text(json.dumps(bundle, indent=2, default=str), encoding="utf-8")
    validate_generated_report(out_path, case_id)
    return out_path


def generate_case_pdf_report(db: Session, case_id: str, *, generated_by: str) -> Path:
    ensure_directories()
    bundle = build_case_report_bundle(db, case_id, generated_by=generated_by)
    case_meta = bundle["case"]
    ev_list = bundle["evidence_inventory"]
    custody = bundle["custody_records"]
    timeline = bundle["timeline"]
    rels = bundle["entities_and_relationships"]["relationships"]
    entities = bundle["entities_and_relationships"]["entities"]
    findings = bundle["machine_generated_findings"]
    hypotheses = bundle["competing_hypotheses"]
    contradictions = bundle["contradictions"]
    challenges = bundle["devils_advocate_challenges"]
    gaps = bundle["evidence_gaps"]
    sims = bundle["simulation_results"]
    inv_approved = bundle["investigator_approved_conclusions"]
    all_lims = bundle["limitations"]

    ts_slug = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    uniq = uuid.uuid4().hex[:6]
    out_path = REPORTS_DIR / f"CASEWEAVE_v2_Report_{case_id}_{ts_slug}_{uniq}.pdf"

    doc = SimpleDocTemplate(
        str(out_path),
        pagesize=A4,
        leftMargin=14 * mm,
        rightMargin=14 * mm,
        topMargin=16 * mm,
        bottomMargin=18 * mm,
        title=f"CASEWEAVE v2 Report - {case_id}",
    )
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle("CWTitle", parent=styles["Heading1"], fontSize=17, textColor=NAVY, spaceAfter=4)
    h2_style = ParagraphStyle("CWH2", parent=styles["Heading2"], fontSize=11.5, textColor=BLUE_ACCENT, spaceBefore=10, spaceAfter=5)
    body_style = ParagraphStyle("CWBody", parent=styles["BodyText"], fontSize=8.5, leading=11.5, textColor=colors.HexColor("#1E293B"))
    cell_style = ParagraphStyle("CWCell", parent=styles["BodyText"], fontSize=7.2, leading=9.5, textColor=colors.HexColor("#0F172A"))
    mono_style = ParagraphStyle("CWMono", parent=styles["BodyText"], fontName="Courier", fontSize=6.5, leading=8.5)
    warn_style = ParagraphStyle("CWWarn", parent=styles["BodyText"], fontSize=8.2, leading=11, textColor=AMBER_TXT)

    story: list = []
    demo_tag = " [SYNTHETIC DEMONSTRATION CASE]" if case_meta["is_demo"] else ""
    story.append(Paragraph(f"CASEWEAVE Sovereign Forensic Report{demo_tag}", title_style))
    story.append(
        Paragraph(
            f"Generated: {bundle['generated_at']} | Investigator: {_esc(generated_by)} | Content Digest: <code>{_esc(bundle['report_content_sha256'][:16])}</code>",
            body_style,
        )
    )
    story.append(Spacer(1, 5))

    disclaimer = Table(
        [[
            Paragraph(
                "<b>CLASSIFICATION & CUSTODY NOTICE:</b> Machine-generated findings, hypotheses, Devil's Advocate challenges, "
                "and simulation outputs are strictly separated from <b>Investigator-Approved Conclusions</b>. "
                "Matching SHA-256 hashes verify bit-identity with stored vault files and do not independently establish legal admissibility.",
                warn_style,
            )
        ]],
        colWidths=[182 * mm],
    )
    disclaimer.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), AMBER_BG), ("BOX", (0, 0), (-1, -1), 0.75, colors.HexColor("#F59E0B")), ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5), ("LEFTPADDING", (0, 0), (-1, -1), 7), ("RIGHTPADDING", (0, 0), (-1, -1), 7)]))
    story.append(disclaimer)
    story.append(Spacer(1, 6))

    story.append(Paragraph("1. Investigation Details & Counts", h2_style))
    t_case = Table([
        [Paragraph("<b>Case ID / Ref</b>", cell_style), Paragraph(f"{_esc(case_meta['case_id'])} {('(' + _esc(case_meta['case_reference']) + ')') if case_meta['case_reference'] else ''}", cell_style)],
        [Paragraph("<b>Title</b>", cell_style), Paragraph(_esc(case_meta["title"]), cell_style)],
        [Paragraph("<b>Lead Investigator</b>", cell_style), Paragraph(_esc(case_meta["lead_investigator"]), cell_style)],
        [Paragraph("<b>Description</b>", cell_style), Paragraph(_esc(case_meta["description"] or "No description provided."), cell_style)],
        [Paragraph("<b>Totals</b>", cell_style), Paragraph(f"Files: {len(ev_list)} | Events: {len(timeline)} | Entities: {len(entities)} | Relationships: {len(rels)} | Findings: {len(findings)} | Contradictions: {len(contradictions)} | Hypotheses: {len(hypotheses)} | Challenges: {len(challenges)} | Gaps: {len(gaps)} | Simulations: {len(sims)}", cell_style)],
    ], colWidths=[38 * mm, 144 * mm])
    t_case.setStyle(TableStyle([("BACKGROUND", (0, 0), (0, -1), LIGHT_BG), ("GRID", (0, 0), (-1, -1), 0.4, BORDER), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    story.append(t_case)

    story.append(Paragraph("2. Evidence Inventory, SHA-256 Hashes & Custody Checks", h2_style))
    ev_rows = [[Paragraph("<b>ID</b>", cell_style), Paragraph("<b>Filename & Format</b>", cell_style), Paragraph("<b>Size & Verify</b>", cell_style), Paragraph("<b>SHA-256 Digest</b>", cell_style), Paragraph("<b>Status & Summary</b>", cell_style)]]
    for ef in ev_list:
        vtxt = f"{ef['file_size']:,} B<br/>Pre:{'OK' if ef['pre_hash_verified'] else '-'} Post:{'OK' if ef['post_hash_verified'] else '-'}"
        ev_rows.append([
            Paragraph(_esc(ef["evidence_id"]), cell_style),
            Paragraph(f"{_esc(ef['original_filename'])}{' [SYNTH]' if ef['is_synthetic'] else ''}<br/><i>{_esc(ef['detected_format'].upper())}</i>", cell_style),
            Paragraph(vtxt, cell_style),
            Paragraph(_esc(ef["sha256_hash"]), mono_style),
            Paragraph(f"<b>{_esc(ef['status'])}</b><br/>{_esc((ef['plain_summary'] or '')[:150])}", cell_style),
        ])
    if len(ev_rows) == 1:
        ev_rows.append([Paragraph("-", cell_style), Paragraph("No evidence uploaded.", cell_style), Paragraph("-", cell_style), Paragraph("-", cell_style), Paragraph("-", cell_style)])
    t_ev = Table(ev_rows, colWidths=[27 * mm, 41 * mm, 23 * mm, 45 * mm, 46 * mm], repeatRows=1)
    t_ev.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), LIGHT_BG), ("GRID", (0, 0), (-1, -1), 0.4, BORDER), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    story.append(t_ev)
    story.append(Paragraph(f"Recorded custody audit events: {len(custody)} entries (acquisition, pre/post SHA-256 checks, inspector/download access).", body_style))

    story.append(Paragraph("3. Chronological Timeline (Top 50 Events)", h2_style))
    tl_rows = [[Paragraph("<b>Timestamp</b>", cell_style), Paragraph("<b>TZ</b>", cell_style), Paragraph("<b>Source</b>", cell_style), Paragraph("<b>Event Description & Location</b>", cell_style)]]
    for ev in timeline[:50]:
        ts_txt = _esc(ev["timestamp_original"] or "NO TIMESTAMP")
        loc_txt = f"<br/><i>Location: {_esc(ev['location'])}</i>" if ev["location"] else ""
        tl_rows.append([Paragraph(ts_txt, cell_style), Paragraph(_esc(ev["timezone_info"]), cell_style), Paragraph(f"{_esc(ev['source_evidence_id'])}<br/><i>{_esc(ev['source_location'][:35])}</i>", cell_style), Paragraph(f"{_esc(ev['description'][:200])}{loc_txt}", cell_style)])
    if len(tl_rows) == 1:
        tl_rows.append([Paragraph("-", cell_style), Paragraph("-", cell_style), Paragraph("-", cell_style), Paragraph("No timeline events recorded.", cell_style)])
    t_tl = Table(tl_rows, colWidths=[38 * mm, 22 * mm, 34 * mm, 88 * mm], repeatRows=1)
    t_tl.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), LIGHT_BG), ("GRID", (0, 0), (-1, -1), 0.4, BORDER), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    story.append(t_tl)

    story.append(Paragraph("4. Entities & Relationships (Direct vs Inferred)", h2_style))
    rel_rows = [[Paragraph("<b>From</b>", cell_style), Paragraph("<b>Connection</b>", cell_style), Paragraph("<b>To</b>", cell_style), Paragraph("<b>Origin & Conf</b>", cell_style), Paragraph("<b>Evidence Refs</b>", cell_style)]]
    for e in rels[:35]:
        conf_lbl = (
            f"{_esc(e['origin'].upper())} ({int(e['confidence'] * 100)}% similarity)"
            if e.get("confidence_basis") == "calibrated_similarity" and e.get("confidence") is not None
            else (
                "INVESTIGATOR CONFIRMED"
                if e.get("confidence_basis") == "investigator_verified"
                else ("DIRECT RECORD" if e.get("origin") == "direct" else "INFERRED (unverified)")
            )
        )
        rel_rows.append([Paragraph(_esc(e["source_label"][:40]), cell_style), Paragraph(_esc(e["relationship_type"]), cell_style), Paragraph(_esc(e["target_label"][:40]), cell_style), Paragraph(conf_lbl, cell_style), Paragraph(_esc(", ".join(e["supporting_evidence_ids"]) or "-"), cell_style)])
    if len(rel_rows) == 1:
        rel_rows.append([Paragraph("-", cell_style), Paragraph("-", cell_style), Paragraph("-", cell_style), Paragraph("-", cell_style), Paragraph("No relationships recorded.", cell_style)])
    t_rel = Table(rel_rows, colWidths=[40 * mm, 32 * mm, 40 * mm, 28 * mm, 42 * mm], repeatRows=1)
    t_rel.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), LIGHT_BG), ("GRID", (0, 0), (-1, -1), 0.4, BORDER), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    story.append(t_rel)

    story.append(Paragraph("5. Machine-Generated Anomalies, Findings & Contradictions", h2_style))
    story.append(Paragraph("<b>5A. Automated Anomalies &amp; Findings (DETERMINISTIC FINDING — Human Verification Required)</b>", body_style))
    story.append(Spacer(1, 3))
    fnd_rows = [[
        Paragraph("<b>ID &amp; Severity</b>", cell_style),
        Paragraph("<b>Category &amp; Finding</b>", cell_style),
        Paragraph("<b>Evidence &amp; Method</b>", cell_style),
        Paragraph("<b>Review Status</b>", cell_style),
    ]]
    for f in findings[:60]:
        ev_refs = ", ".join(f["supporting_evidence_ids"]) or "Case-wide"
        fnd_rows.append([
            Paragraph(f"<b>{_esc(f['finding_id'])}</b><br/>{_esc(f['severity'])}", cell_style),
            Paragraph(f"<b>{_esc(f['category'])}:</b> {_esc(f['title'])}<br/><i>{_esc(f['explanation'][:160])}</i>", cell_style),
            Paragraph(f"{_esc(ev_refs)}<br/><i>{_esc(f['detection_method'])}</i>", cell_style),
            Paragraph(f"<b>{_esc(f['verification_status'])}</b>", cell_style),
        ])
    if len(fnd_rows) == 1:
        fnd_rows.append([Paragraph("-", cell_style), Paragraph("No automated anomalies or findings detected for this case.", cell_style), Paragraph("-", cell_style), Paragraph("-", cell_style)])
    t_fnd = Table(fnd_rows, colWidths=[38 * mm, 76 * mm, 38 * mm, 30 * mm], repeatRows=1)
    t_fnd.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), LIGHT_BG), ("GRID", (0, 0), (-1, -1), 0.4, BORDER), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    story.append(t_fnd)
    story.append(Spacer(1, 6))
    story.append(Paragraph("<b>5B. Structured Cross-Evidence Contradictions</b>", body_style))
    story.append(Spacer(1, 3))
    ctr_rows = [[Paragraph("<b>Type & Priority</b>", cell_style), Paragraph("<b>Side A vs Side B</b>", cell_style), Paragraph("<b>Resolution Status</b>", cell_style)]]
    for c in contradictions[:25]:
        tz_tag = " [TZ/Format Only]" if c["is_formatting_or_tz_only"] else ""
        ctr_rows.append([
            Paragraph(f"<b>{_esc(c['contradiction_id'])}</b><br/>{_esc(c['contradiction_type'])}{tz_tag}", cell_style),
            Paragraph(f"<b>{_esc(c['title'])}</b><br/>Side A: {_esc(c['side_a_summary'][:120])}<br/>Side B: {_esc(c['side_b_summary'][:120])}", cell_style),
            Paragraph(f"<b>{_esc(c['resolution_status'])}</b><br/>{_esc(c['resolution_notes'] or '')}", cell_style),
        ])
    if len(ctr_rows) == 1:
        ctr_rows.append([Paragraph("-", cell_style), Paragraph("No structured contradictions recorded.", cell_style), Paragraph("-", cell_style)])
    t_ctr = Table(ctr_rows, colWidths=[42 * mm, 102 * mm, 38 * mm], repeatRows=1)
    t_ctr.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), LIGHT_BG), ("GRID", (0, 0), (-1, -1), 0.4, BORDER), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    story.append(t_ctr)

    story.append(Paragraph("6. Competing Hypotheses, Challenges & Evidence Gaps (Machine Aid)", h2_style))
    hyp_rows = [[Paragraph("<b>ID / Version</b>", cell_style), Paragraph("<b>Hypothesis & Methodology</b>", cell_style), Paragraph("<b>Status</b>", cell_style)]]
    for h in hypotheses[:15]:
        tag = "MACHINE" if h["is_machine_generated"] else "INVESTIGATOR"
        hyp_rows.append([
            Paragraph(f"{_esc(h['hypothesis_id'])} v{h['version']}<br/>{int(h['confidence'] * 100)}% ({_esc(h['assessment_level'])})", cell_style),
            Paragraph(f"<b>[{tag}] {_esc(h['title'])}</b><br/>{_esc(h['description'][:180])}<br/><i>{_esc(h['assessment_methodology'][:150])}</i>", cell_style),
            Paragraph(_esc(h["status"]), cell_style),
        ])
    if len(hyp_rows) == 1:
        hyp_rows.append([Paragraph("-", cell_style), Paragraph("No competing hypotheses generated yet.", cell_style), Paragraph("-", cell_style)])
    t_hyp = Table(hyp_rows, colWidths=[38 * mm, 114 * mm, 30 * mm], repeatRows=1)
    t_hyp.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), LIGHT_BG), ("GRID", (0, 0), (-1, -1), 0.4, BORDER), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    story.append(t_hyp)

    if challenges or gaps:
        story.append(Spacer(1, 4))
        for ch in challenges[:8]:
            story.append(Paragraph(f"• <b>Challenge [{_esc(ch['challenge_id'])} | {_esc(ch['challenge_category'])}]:</b> {_esc(ch['title'])} — <i>Alt: {_esc(ch['alternative_explanation'][:160])}</i>", body_style))
        for gp in gaps[:8]:
            story.append(Paragraph(f"• <b>Evidence Gap [{_esc(gp['gap_id'])} | Impact: {_esc(gp['impact_level'].upper())} ({gp['priority_score']})]:</b> {_esc(gp['title'])}", body_style))

    story.append(Paragraph("7. Crash Test Simulation Results (Non-Evidentiary Sensitivity)", h2_style))
    if sims:
        for sim in sims[:5]:
            rm = sim["robustness_metrics"]
            story.append(
                Paragraph(
                    f"• <b>{_esc(sim['simulation_id'])} ({_esc(sim['simulation_type'])}, seed={_esc(sim['reproducible_seed_hash'][:12])}):</b> "
                    f"Affected={rm.get('affected_findings_count', 0)}, Corroborated={rm.get('independently_corroborated_findings_count', 0)}, "
                    f"Single-source={rm.get('single_source_dependencies_count', 0)}, Weakened Hypotheses={rm.get('hypotheses_weakened_count', 0)}, "
                    f"Change Rate={rm.get('source_removal_change_rate', 0)} — <i>{_esc(sim['non_evidentiary_disclaimer'][:110])}</i>",
                    body_style,
                )
            )
    else:
        story.append(Paragraph("No crash test simulations executed for this investigation yet.", body_style))

    story.append(Paragraph("8. Investigator-Approved Conclusions, AI Reviews & Review Audit Trail", h2_style))
    ep = bundle["epistemic_summary"]
    story.append(
        Paragraph(
            f"Summary: <b>{ep['investigator_confirmed_findings_count']}</b> confirmed finding(s), "
            f"<b>{ep['investigator_rejected_findings_count']}</b> rejected finding(s), "
            f"<b>{ep['findings_pending_verification_count']}</b> pending verification, "
            f"<b>{ep['ai_interpretation_reviews_count']}</b> reviewed AI interpretation(s), "
            f"<b>{ep['total_review_audit_entries']}</b> total audit entry(ies).",
            body_style,
        )
    )
    story.append(Spacer(1, 3))
    approved_total = (
        len(inv_approved["confirmed_findings"])
        + len(inv_approved["confirmed_hypotheses"])
        + len(inv_approved["resolved_contradictions"])
        + len(inv_approved["reviewed_entity_resolutions"])
        + len(inv_approved["ai_interpretations_reviewed"])
    )
    if approved_total == 0 and not inv_approved["review_audit_trail"]:
        story.append(Paragraph("<b>No investigator review decisions recorded yet.</b> All findings, hypotheses, and AI interpretations above remain unverified automated outputs requiring human review.", body_style))
    else:
        for cf in inv_approved["confirmed_findings"][:15]:
            story.append(Paragraph(f"• <b>Confirmed Finding [{_esc(cf['finding_id'])}]</b> by {_esc(cf['reviewed_by'])} ({_esc(cf['reviewed_at'] or '')}): {_esc(cf['title'])} — <i>{_esc(cf['investigator_notes'])}</i>", body_style))
        for ch in inv_approved["confirmed_hypotheses"][:10]:
            story.append(Paragraph(f"• <b>Confirmed Hypothesis [{_esc(ch['hypothesis_id'])}]</b> by {_esc(ch['reviewed_by'])}: {_esc(ch['title'])}", body_style))
        for rc in inv_approved["resolved_contradictions"][:10]:
            story.append(Paragraph(f"• <b>Resolved Contradiction [{_esc(rc['contradiction_id'])}]</b> ({_esc(rc['resolution_status'])}): {_esc(rc['title'])}", body_style))
        for ar in inv_approved["ai_interpretations_reviewed"][:10]:
            tag = "APPROVED NOTE" if ar["is_investigator_approved"] else ar["decision"].upper()
            story.append(Paragraph(f"• <b>AI Interpretation Review [{_esc(ar['target_id'])} | {_esc(tag)}]</b> by {_esc(ar['reviewer'])} ({_esc(ar['created_at'] or '')}): {_esc(ar['notes'][:180])}", body_style))
        if inv_approved["review_audit_trail"]:
            story.append(Spacer(1, 4))
            rev_rows = [[
                Paragraph("<b>Review ID</b>", cell_style),
                Paragraph("<b>Target</b>", cell_style),
                Paragraph("<b>Decision / Transition</b>", cell_style),
                Paragraph("<b>Reviewer &amp; Time</b>", cell_style),
                Paragraph("<b>Notes / Reason</b>", cell_style),
            ]]
            for rv in inv_approved["review_audit_trail"][:40]:
                trans = f"{rv.get('previous_status') or '-'} -> {rv.get('new_status') or rv['decision']}"
                rev_rows.append([
                    Paragraph(_esc(rv["review_id"]), cell_style),
                    Paragraph(f"{_esc(rv['target_type'])}<br/>{_esc(rv['target_id'])}", cell_style),
                    Paragraph(f"<b>{_esc(rv['decision'])}</b><br/><i>{_esc(trans)}</i>", cell_style),
                    Paragraph(f"{_esc(rv['reviewer'])}<br/><i>{_esc((rv['created_at'] or '')[:19])}</i>", cell_style),
                    Paragraph(_esc((rv["notes"] or "")[:160]), cell_style),
                ])
            t_rev = Table(rev_rows, colWidths=[24 * mm, 34 * mm, 34 * mm, 38 * mm, 52 * mm], repeatRows=1)
            t_rev.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), LIGHT_BG), ("GRID", (0, 0), (-1, -1), 0.4, BORDER), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
            story.append(t_rev)

    story.append(Paragraph("9. Known Extraction & Methodological Limitations", h2_style))
    for lim in all_lims[:20]:
        story.append(Paragraph(f"• {_esc(lim)}", body_style))

    a3 = bundle["approach3_summary"]
    story.append(Paragraph("10. Approach 3 — Evidence Justification, Feedback & Adaptive Reasoning Summary", h2_style))
    story.append(
        Paragraph(
            f"Active policy: <b>{_esc(a3['active_policy_version'])}</b> ({_esc(a3['active_algorithm_label'])}; genuine RL implemented: <b>No</b>) · "
            f"Decisions recorded: <b>{a3['decisions_total']}</b> (revised: {a3['revised_decisions_count']}, abstained: {a3['abstained_decisions_count']}, escalated: {a3['escalated_decisions_count']}) · "
            f"Feedback submissions: <b>{a3['feedback_summary']['total']}</b> (unverified excluded from learning: {a3['feedback_summary']['unverified_excluded_from_learning']}) · "
            f"Verified learning records: <b>{a3['verified_learning_records_count']}</b>.",
            body_style,
        )
    )
    story.append(Paragraph(f"<i>{_esc(a3['separation_notice'])}</i>", cell_style))
    if a3["latest_decisions"]:
        story.append(Spacer(1, 3))
        a3_rows = [[
            Paragraph("<b>Decision ID</b>", cell_style),
            Paragraph("<b>Task / Policy</b>", cell_style),
            Paragraph("<b>Selected / Rejected</b>", cell_style),
            Paragraph("<b>Confidence / Stance</b>", cell_style),
            Paragraph("<b>Loops / Status</b>", cell_style),
        ]]
        for dec in a3["latest_decisions"][:8]:
            conf_val = dec["confidence_score"]
            conf_txt = f"{conf_val:.0%}" if isinstance(conf_val, (int, float)) else "N/A"
            a3_rows.append([
                Paragraph(_esc(dec["decision_id"]), cell_style),
                Paragraph(f"{_esc(dec['task_type'])}<br/><i>{_esc(dec['policy_version'])}</i>", cell_style),
                Paragraph(f"{len(dec['selected_evidence_ids'])} sel / {dec['total_rejected_count']} rej", cell_style),
                Paragraph(f"{_esc(conf_txt)} ({_esc(dec['stance'] or 'n/a')})", cell_style),
                Paragraph(f"{dec['reasoning_loops']} loop(s) · {_esc(dec['completion_status'])}", cell_style),
            ])
        t_a3 = Table(a3_rows, colWidths=[34 * mm, 42 * mm, 30 * mm, 42 * mm, 34 * mm], repeatRows=1)
        t_a3.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), LIGHT_BG), ("GRID", (0, 0), (-1, -1), 0.4, BORDER), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
        story.append(t_a3)

    doc.build(story, onFirstPage=_add_page_number, onLaterPages=_add_page_number)
    validate_generated_report(out_path, case_id)
    return out_path
