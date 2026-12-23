"""Devil's Advocate Engine: systematically challenges findings, relationships, and hypotheses."""

from __future__ import annotations

import json
import uuid
from typing import Any

from sqlalchemy.orm import Session

from ..models import (
    AnomalyFinding,
    ContradictionRecord,
    DevilsAdvocateChallenge,
    EvidenceFile,
    InvestigationHypothesis,
    RelationshipEdge,
)
from .graph_engine import _confidence_metadata


def generate_devils_advocate_challenges(db: Session, case_id: str) -> list[DevilsAdvocateChallenge]:
    existing = db.query(DevilsAdvocateChallenge).filter(DevilsAdvocateChallenge.case_id == case_id).all()
    prior_reviews = {
        (c.challenge_category, c.target_id): {
            "challenge_id": c.challenge_id,
            "status": c.status,
            "resolution_notes": c.resolution_notes,
            "reviewed_by": c.reviewed_by,
            "reviewed_at": c.reviewed_at,
        }
        for c in existing
        if c.status != "open" or c.resolution_notes
    }
    db.query(DevilsAdvocateChallenge).filter(DevilsAdvocateChallenge.case_id == case_id).delete()

    findings = db.query(AnomalyFinding).filter(AnomalyFinding.case_id == case_id).all()
    hypotheses = db.query(InvestigationHypothesis).filter(InvestigationHypothesis.case_id == case_id).all()
    edges = db.query(RelationshipEdge).filter(RelationshipEdge.case_id == case_id).all()
    contradictions = db.query(ContradictionRecord).filter(ContradictionRecord.case_id == case_id).all()
    evidence_files = db.query(EvidenceFile).filter(EvidenceFile.case_id == case_id).all()

    ev_by_id = {ef.evidence_id: ef for ef in evidence_files}
    buf: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()

    def add_challenge(
        *,
        target_type: str,
        target_id: str,
        category: str,
        severity: str,
        title: str,
        statement: str,
        alternative: str,
        ev_refs: list[dict[str, Any]],
        finding_ids: list[str],
        questions: list[str],
    ) -> None:
        key = (category, target_id)
        if key in seen:
            return
        seen.add(key)
        buf.append({
            "target_type": target_type,
            "target_id": target_id,
            "challenge_category": category,
            "severity": severity,
            "title": title[:255],
            "challenge_statement": statement,
            "alternative_explanation": alternative,
            "affected_evidence_references": ev_refs[:10],
            "affected_finding_ids": finding_ids[:10],
            "verification_questions": questions,
        })

    # 1. Challenge unsupported assumptions & disconfirming evidence on Hypotheses
    for h in hypotheses:
        assumptions = json.loads(h.assumptions_json or "[]")
        supp = json.loads(h.supporting_evidence_json or "[]")
        contra = json.loads(h.contradicting_evidence_json or "[]")
        fallback_refs = supp[:3] or contra[:3]
        if assumptions and fallback_refs:
            add_challenge(
                target_type="hypothesis",
                target_id=h.hypothesis_id,
                category="unsupported_assumption",
                severity="Medium priority",
                title=f"Unverified assumption underlying hypothesis: {h.title[:140]}",
                statement=f"Hypothesis {h.hypothesis_id} assumes: '{assumptions[0]}' without direct documentary proof.",
                alternative="If that assumption fails (e.g., clock skew or device swap), the hypothesis confidence drops substantially.",
                ev_refs=fallback_refs,
                finding_ids=[],
                questions=json.loads(h.unresolved_questions_json or "[]") or ["What independent log proves this assumption?"],
            )
        if contra:
            add_challenge(
                target_type="hypothesis",
                target_id=h.hypothesis_id,
                category="disconfirming_evidence",
                severity="High priority",
                title=f"Disconfirming evidence conflicts with '{h.title[:140]}'",
                statement=f"Hypothesis {h.hypothesis_id} has {len(contra)} contradicting evidence item(s) that must be explained before acceptance.",
                alternative="Alternative hypotheses or contradictory telemetry may refute this narrative.",
                ev_refs=contra[:4],
                finding_ids=[],
                questions=["Why do contradicting evidence records conflict with this hypothesis?"],
            )

    # 2. Single-source dependency & alternative explanations on High/Medium priority findings
    for f in findings:
        ev_ids = [eid for eid in json.loads(f.supporting_evidence_ids_json or "[]") if eid in ev_by_id]
        refs = [{"evidence_id": eid, "source_location": f.finding_id} for eid in ev_ids]
        if f.severity in {"High priority", "Medium priority"} and len(ev_ids) == 1:
            add_challenge(
                target_type="finding",
                target_id=f.finding_id,
                category="single_source_dependency",
                severity=f.severity,
                title=f"Single-source fragility on finding '{f.title[:140]}'",
                statement=f"Finding {f.finding_id} depends solely on {ev_ids[0]} ({ev_by_id[ev_ids[0]].original_filename}). Removing or discrediting {ev_ids[0]} eliminates this finding.",
                alternative="Artifact corruption, clock drift, or test fixture formatting in a single source could produce this alert.",
                ev_refs=refs,
                finding_ids=[f.finding_id],
                questions=[f"Which independent source corroborates {ev_ids[0]}?"],
            )
        elif f.category == "Location & Time Conflict" and len(ev_ids) >= 2:
            add_challenge(
                target_type="finding",
                target_id=f.finding_id,
                category="alternative_explanation",
                severity="Medium priority",
                title=f"Alternative non-malicious causes for '{f.title[:140]}'",
                statement=f"Geotemporal/location discrepancy in {f.finding_id} compares timestamps across {', '.join(ev_ids[:3])}, where clock offset or proxy forwarding can mimic rapid travel.",
                alternative="Timezone misconfiguration, SIM cloning, carrier tower load-balancing, or shared courier account.",
                ev_refs=refs,
                finding_ids=[f.finding_id],
                questions=[
                    "Were all involved device clocks calibrated against UTC/NTP?",
                    "Was the SIM or badge shared across two personnel or vehicles?",
                ],
            )

    # 3. Challenge weak inferred graph relationships
    weak_edges = [
        e for e in edges
        if e.relationship_origin == "inferred" and float(getattr(e, "confidence", 0.6) or 0.6) <= 0.70
    ]
    for ed in weak_edges[:8]:
        ev_ids = [eid for eid in json.loads(ed.supporting_evidence_ids_json or "[]") if eid in ev_by_id]
        if not ev_ids:
            continue
        conf_val, conf_basis = _confidence_metadata(ed.relationship_type, ed.relationship_origin, getattr(ed, "confidence", None))
        basis_txt = (
            f"similarity {conf_val:.0%}"
            if conf_basis == "calibrated_similarity" and conf_val is not None
            else "unverified co-occurrence, no verified link confidence"
        )
        add_challenge(
            target_type="entity_relationship",
            target_id=ed.edge_id,
            category="weak_relationship",
            severity="Requires verification",
            title=f"Weak inferred link: {ed.source_label[:50]} <-> {ed.target_label[:50]}",
            statement=f"Edge {ed.edge_id} ({ed.relationship_type}, {basis_txt}) is purely co-occurrence inferred in {ev_ids[0]} rather than an explicit structural record.",
            alternative="Co-occurrence inside a single log or group thread often links bystanders, shift supervisors, or unrelated recipients.",
            ev_refs=[{"evidence_id": eid, "source_location": ed.edge_id} for eid in ev_ids],
            finding_ids=[],
            questions=[f"Do call, email, or ownership records confirm a real link between '{ed.source_label}' and '{ed.target_label}'?"],
        )

    # 4. Missing corroboration on unresolved non-trivial contradictions
    for ctr in contradictions:
        if ctr.resolution_status == "unresolved" and not ctr.is_formatting_or_tz_only:
            sa = json.loads(ctr.side_a_references_json or "[]")
            sb = json.loads(ctr.side_b_references_json or "[]")
            refs = [r for r in sa + sb if r.get("evidence_id") in ev_by_id]
            if not refs:
                continue
            add_challenge(
                target_type="contradiction",
                target_id=ctr.contradiction_id,
                category="missing_corroboration",
                severity="High priority",
                title=f"Unresolved contradiction requires third-source tie-breaker: {ctr.title[:120]}",
                statement=f"Neither Side A ({ctr.side_a_summary[:90]}) nor Side B ({ctr.side_b_summary[:90]}) has an independent tie-breaking log.",
                alternative="Without third-source corroboration, preferring either Side A or Side B risks bias.",
                ev_refs=refs,
                finding_ids=[],
                questions=["Which third system log or physical access record settles Side A vs Side B?"],
            )

    persisted: list[DevilsAdvocateChallenge] = []
    for item in buf:
        prev = prior_reviews.get((item["challenge_category"], item["target_id"]))
        row = DevilsAdvocateChallenge(
            challenge_id=prev["challenge_id"] if prev else f"CHL-{uuid.uuid4().hex[:8].upper()}",
            case_id=case_id,
            target_type=item["target_type"],
            target_id=item["target_id"],
            challenge_category=item["challenge_category"],
            severity=item["severity"],
            title=item["title"],
            challenge_statement=item["challenge_statement"],
            alternative_explanation=item["alternative_explanation"],
            affected_evidence_references_json=json.dumps(item["affected_evidence_references"]),
            affected_finding_ids_json=json.dumps(item["affected_finding_ids"]),
            verification_questions_json=json.dumps(item["verification_questions"]),
            status=prev["status"] if prev else "open",
            reviewed_by=prev["reviewed_by"] if prev else None,
            reviewed_at=prev["reviewed_at"] if prev else None,
            resolution_notes=prev["resolution_notes"] if prev else "",
            is_machine_generated=True,
        )
        db.add(row)
        persisted.append(row)
    db.flush()
    return persisted


def serialize_challenge(c: DevilsAdvocateChallenge) -> dict[str, Any]:
    return {
        "challenge_id": c.challenge_id,
        "case_id": c.case_id,
        "target_type": c.target_type,
        "target_id": c.target_id,
        "challenge_category": c.challenge_category,
        "severity": c.severity,
        "title": c.title,
        "challenge_statement": c.challenge_statement,
        "alternative_explanation": c.alternative_explanation,
        "affected_evidence_references": json.loads(c.affected_evidence_references_json or "[]"),
        "affected_finding_ids": json.loads(c.affected_finding_ids_json or "[]"),
        "verification_questions": json.loads(c.verification_questions_json or "[]"),
        "status": c.status,
        "reviewed_by": c.reviewed_by,
        "reviewed_at": c.reviewed_at.isoformat() if c.reviewed_at else None,
        "resolution_notes": c.resolution_notes,
        "is_machine_generated": bool(c.is_machine_generated),
        "created_at": c.created_at.isoformat() if c.created_at else None,
    }
