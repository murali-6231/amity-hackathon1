"""Isolated Investigation Crash Test Simulation Engine & Robustness Evaluator.

All simulations execute against an ephemeral in-memory SQLite snapshot that is disposed
after completion. Original evidence files, database records, and investigation findings
are never altered or represented as verified forensic facts.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from ..core.errors import ValidationError
from ..database import Base
from ..models import (
    AnomalyFinding,
    Case,
    ContradictionRecord,
    DevilsAdvocateChallenge,
    Entity,
    EntityResolutionProposal,
    EvidenceFile,
    EvidenceGap,
    InvestigationEvent,
    InvestigationHypothesis,
    RelationshipEdge,
    SimulationRun,
)
from .anomaly_engine import detect_case_anomalies
from .contradiction_engine import detect_case_contradictions
from .graph_engine import rebuild_case_graph
from .hypothesis_engine import compute_hypothesis_assessment


VALID_SIMULATION_TYPES = {
    "source_removal",
    "timestamp_uncertainty",
    "identity_uncertainty",
    "hypothesis_comparison",
}


NON_EVIDENTIARY_DISCLAIMER = (
    "SIMULATION OUTPUT ONLY: Generated inside an isolated disposable analysis snapshot to measure "
    "sensitivity and single-source fragility. Simulation outputs do NOT constitute verified forensic facts "
    "and leave original evidence and case findings untouched."
)


def _create_isolated_snapshot_session(
    db: Session,
    case_id: str,
    *,
    drop_evidence_ids: set[str] | None = None,
    jitter_minutes: int = 0,
    event_adjustments: list[dict[str, Any]] | None = None,
    drop_entity_ids: set[str] | None = None,
):
    """Clone case analytical rows into a disposable in-memory SQLite database."""
    drop_evidence_ids = drop_evidence_ids or set()
    drop_entity_ids = drop_entity_ids or set()
    adj_map = {str(a["event_id"]): a for a in (event_adjustments or []) if isinstance(a, dict) and a.get("event_id")}

    mem_engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(bind=mem_engine)
    SimSession = sessionmaker(bind=mem_engine, future=True)
    sdb = SimSession()

    src_case = db.query(Case).filter(Case.case_id == case_id).first()
    if not src_case:
        return mem_engine, sdb

    sdb.add(
        Case(
            case_id=src_case.case_id,
            title=src_case.title,
            case_reference=src_case.case_reference,
            description=src_case.description,
            lead_investigator=src_case.lead_investigator,
            status=src_case.status,
            is_demo=src_case.is_demo,
        )
    )

    kept_ev_ids: set[str] = set()
    direct_links: list[dict[str, Any]] = []
    for ef in db.query(EvidenceFile).filter(EvidenceFile.case_id == case_id).all():
        if ef.evidence_id in drop_evidence_ids:
            continue
        kept_ev_ids.add(ef.evidence_id)
        meta = json.loads(ef.metadata_json or "{}")
        for dl in meta.get("_direct_links", []):
            direct_links.append(dl)
        sdb.add(
            EvidenceFile(
                evidence_id=ef.evidence_id,
                case_id=ef.case_id,
                original_filename=ef.original_filename,
                original_relative_path=ef.original_relative_path,
                safe_filename=ef.safe_filename,
                stored_vault_path=ef.stored_vault_path,
                working_copy_path=ef.working_copy_path,
                file_size=ef.file_size,
                sha256_hash=ef.sha256_hash,
                declared_extension=ef.declared_extension,
                detected_mime=ef.detected_mime,
                detected_format=ef.detected_format,
                magic_signature=ef.magic_signature,
                extension_mismatch=ef.extension_mismatch,
                status=ef.status,
                extraction_method=ef.extraction_method,
                extraction_confidence=ef.extraction_confidence,
                extraction_summary=ef.extraction_summary,
                plain_summary=ef.plain_summary,
                extracted_text="",
                metadata_json="{}",
                warnings_json=ef.warnings_json,
                limitations_json=ef.limitations_json,
                error_message=ef.error_message,
                uploaded_by=ef.uploaded_by,
                uploaded_at=ef.uploaded_at,
                analyzed_at=ef.analyzed_at,
                is_duplicate_of=ef.is_duplicate_of if ef.is_duplicate_of not in drop_evidence_ids else None,
                is_synthetic=ef.is_synthetic,
                processing_progress=100,
                processing_stage="Simulated Snapshot",
            )
        )

    for ent in db.query(Entity).filter(Entity.case_id == case_id).all():
        if ent.entity_id in drop_entity_ids:
            continue
        remaining_srcs = [sid for sid in json.loads(ent.source_evidence_ids_json or "[]") if sid in kept_ev_ids]
        if not remaining_srcs:
            continue
        sdb.add(
            Entity(
                entity_id=ent.entity_id,
                case_id=ent.case_id,
                entity_type=ent.entity_type,
                value=ent.value,
                normalized_value=ent.normalized_value,
                display_label=ent.display_label,
                mention_count=max(1, ent.mention_count),
                first_seen=ent.first_seen,
                last_seen=ent.last_seen,
                source_evidence_ids_json=json.dumps(remaining_srcs),
                metadata_json=ent.metadata_json,
                is_synthetic=ent.is_synthetic,
            )
        )

    for idx, ev in enumerate(db.query(InvestigationEvent).filter(InvestigationEvent.case_id == case_id).all()):
        if ev.source_evidence_id not in kept_ev_ids:
            continue
        ev_ents = [eid for eid in json.loads(ev.entities_json or "[]") if eid not in drop_entity_ids]
        norm_ts = ev.timestamp_normalized
        sort_key = ev.sort_key
        tz_info = ev.timezone_info
        adj = adj_map.get(ev.event_id)
        shift: int | None = None
        if adj is not None:
            shift = int(adj.get("delta_minutes", 0) or 0)
        elif jitter_minutes and not ev.is_missing_timestamp and sort_key and not sort_key.startswith("9999"):
            # Perturb ambiguous/UNKNOWN timezone records by +jitter_minutes and even-indexed explicit events by +/- offset
            shift = jitter_minutes if (tz_info == "UNKNOWN" or idx % 2 == 0) else -jitter_minutes
        if shift and not ev.is_missing_timestamp and sort_key and not sort_key.startswith("9999"):
            try:
                dt_sk = datetime.fromisoformat(sort_key[:19]) + timedelta(minutes=shift)
                sort_key = dt_sk.strftime("%Y-%m-%dT%H:%M:%S")
                if norm_ts:
                    dt_nm = datetime.fromisoformat(norm_ts.replace("Z", "+00:00")) + timedelta(minutes=shift)
                    norm_ts = dt_nm.isoformat() if dt_nm.tzinfo is not None else dt_nm.strftime("%Y-%m-%dT%H:%M:%S")
            except Exception:
                pass
        sdb.add(
            InvestigationEvent(
                event_id=ev.event_id,
                case_id=ev.case_id,
                source_evidence_id=ev.source_evidence_id,
                timestamp_original=ev.timestamp_original,
                timestamp_normalized=norm_ts,
                timezone_info=tz_info,
                timestamp_precision=ev.timestamp_precision,
                event_type=ev.event_type,
                description=ev.description,
                entities_json=json.dumps(ev_ents),
                location=ev.location,
                latitude=ev.latitude,
                longitude=ev.longitude,
                source_location=ev.source_location,
                confidence=ev.confidence,
                extraction_method=ev.extraction_method,
                warnings_json=ev.warnings_json,
                is_missing_timestamp=ev.is_missing_timestamp,
                is_synthetic=ev.is_synthetic,
                sort_key=sort_key,
            )
        )

    if not drop_entity_ids:
        for prop in db.query(EntityResolutionProposal).filter(EntityResolutionProposal.case_id == case_id).all():
            sdb.add(
                EntityResolutionProposal(
                    proposal_id=prop.proposal_id,
                    case_id=prop.case_id,
                    entity_a_id=prop.entity_a_id,
                    entity_b_id=prop.entity_b_id,
                    entity_a_label=prop.entity_a_label,
                    entity_b_label=prop.entity_b_label,
                    entity_type=prop.entity_type,
                    similarity_score=prop.similarity_score,
                    reason=prop.reason,
                    status=prop.status,
                    reviewed_by=prop.reviewed_by,
                    notes=prop.notes,
                )
            )

    sdb.flush()
    rebuild_case_graph(sdb, case_id, direct_links_by_event=direct_links)
    detect_case_anomalies(sdb, case_id)
    detect_case_contradictions(sdb, case_id)
    sdb.commit()
    return mem_engine, sdb


def _score_hypotheses_after_perturbation(
    hypotheses: list[InvestigationHypothesis],
    *,
    kept_ev_ids: set[str],
    sim_contradictions: list[ContradictionRecord],
    sim_type: str,
) -> list[dict[str, Any]]:
    impacts: list[dict[str, Any]] = []
    sim_contra_refs_by_ev: dict[str, dict[str, Any]] = {}
    for c in sim_contradictions:
        if c.is_formatting_or_tz_only:
            continue
        for r in json.loads(c.side_a_references_json or "[]") + json.loads(c.side_b_references_json or "[]"):
            if isinstance(r, dict) and r.get("evidence_id"):
                eid = str(r["evidence_id"])
                sim_contra_refs_by_ev.setdefault(eid, r)
    for h in hypotheses:
        supp = [r for r in json.loads(h.supporting_evidence_json or "[]") if str(r.get("evidence_id")) in kept_ev_ids]
        contra = [r for r in json.loads(h.contradicting_evidence_json or "[]") if str(r.get("evidence_id")) in kept_ev_ids]
        miss = list(json.loads(h.missing_evidence_json or "[]"))
        assump = list(json.loads(h.assumptions_json or "[]"))

        if sim_type == "timestamp_uncertainty" and "Clock" not in h.title:
            miss.append("Simulated timestamp jitter ambiguity")
        elif sim_type == "identity_uncertainty":
            assump.append("Simulated unmerged/split identity assumption")
        elif sim_type == "hypothesis_comparison" and len(supp) > 1:
            # Marginal robustness: drop strongest/first support item to see marginal reliance
            supp = supp[1:]

        if sim_contra_refs_by_ev and "Incidental" not in h.title:
            existing_contra_eids = {str(r.get("evidence_id")) for r in contra if isinstance(r, dict) and r.get("evidence_id")}
            supp_eids = {str(r.get("evidence_id")) for r in supp if isinstance(r, dict) and r.get("evidence_id")}
            added = 0
            for eid in sorted(supp_eids):
                if eid in sim_contra_refs_by_ev and eid not in existing_contra_eids:
                    contra.append(sim_contra_refs_by_ev[eid])
                    existing_contra_eids.add(eid)
                    added += 1
                    if added >= 2:
                        break

        sim_conf, sim_level, _ = compute_hypothesis_assessment(
            supporting_refs=supp,
            contradicting_refs=contra,
            missing_items=miss,
            assumptions=assump,
        )
        base_conf = round(float(h.confidence), 2)
        delta = round(sim_conf - base_conf, 2)
        impact_label = "weakened" if delta < -0.02 else ("strengthened" if delta > 0.02 else f"unchanged ({sim_level})")
        impacts.append({
            "hypothesis_id": h.hypothesis_id,
            "title": h.title,
            "baseline_confidence": base_conf,
            "simulated_confidence": sim_conf,
            "delta": delta,
            "impact_label": impact_label,
        })
    return impacts


def _build_timeline_comparison(
    baseline_events: list[InvestigationEvent],
    sim_events: list[InvestigationEvent],
    event_adjustments: list[dict[str, Any]],
    jitter_minutes: int,
) -> dict[str, Any]:
    """Compare original vs simulated event order without modifying persistent rows."""
    orig_sorted = sorted(baseline_events, key=lambda e: (e.sort_key or "9999-99-99T99:99:99", e.event_id))
    sim_sorted = sorted(sim_events, key=lambda e: (e.sort_key or "9999-99-99T99:99:99", e.event_id))
    orig_rank = {e.event_id: idx + 1 for idx, e in enumerate(orig_sorted)}
    orig_ts = {e.event_id: (e.timestamp_normalized or e.timestamp_original) for e in orig_sorted}
    adj_map = {str(a["event_id"]): a for a in event_adjustments if isinstance(a, dict) and a.get("event_id")}

    original_timeline = [
        {
            "eventId": e.event_id,
            "title": e.description[:120],
            "timestamp": e.timestamp_normalized or e.timestamp_original,
            "rank": idx + 1,
        }
        for idx, e in enumerate(orig_sorted)
    ]
    simulated_timeline = []
    for idx, e in enumerate(sim_sorted):
        adj = adj_map.get(e.event_id)
        delta_val = int(adj.get("delta_minutes", 0) or 0) if adj else (jitter_minutes if jitter_minutes else 0)
        simulated_timeline.append({
            "eventId": e.event_id,
            "title": e.description[:120],
            "originalTimestamp": orig_ts.get(e.event_id),
            "simulatedTimestamp": e.timestamp_normalized or e.timestamp_original,
            "deltaMinutes": delta_val,
            "boundNote": adj.get("bound_note") if adj else None,
            "originalRank": orig_rank.get(e.event_id),
            "simulatedRank": idx + 1,
        })
    reordered = [item for item in simulated_timeline if item["originalRank"] != item["simulatedRank"]]
    return {
        "originalTimeline": original_timeline[:60],
        "simulatedTimeline": simulated_timeline[:60],
        "reorderedEvents": reordered[:60],
    }


def run_crash_test_simulation(
    db: Session,
    case_id: str,
    *,
    simulation_type: str,
    configuration: dict[str, Any],
    actor: str,
) -> SimulationRun:
    if simulation_type not in VALID_SIMULATION_TYPES:
        raise ValidationError(f"Unsupported simulation_type: {simulation_type}")

    evidence_files = db.query(EvidenceFile).filter(EvidenceFile.case_id == case_id).all()
    baseline_findings = db.query(AnomalyFinding).filter(AnomalyFinding.case_id == case_id).all()
    baseline_events = db.query(InvestigationEvent).filter(InvestigationEvent.case_id == case_id).all()
    baseline_contradictions = db.query(ContradictionRecord).filter(ContradictionRecord.case_id == case_id).all()
    baseline_hypotheses = db.query(InvestigationHypothesis).filter(InvestigationHypothesis.case_id == case_id).all()

    all_ev_ids = {ef.evidence_id for ef in evidence_files}
    drop_ev_ids = {eid for eid in configuration.get("removed_evidence_ids", []) if eid in all_ev_ids}
    raw_adjustments = list(configuration.get("event_adjustments") or [])
    event_adjustments = [
        {
            "event_id": str(a.get("event_id") or a.get("eventId") or ""),
            "delta_minutes": int(a.get("delta_minutes") if a.get("delta_minutes") is not None else (a.get("deltaMinutes") or 0)),
            "bound_note": a.get("bound_note") or a.get("boundNote"),
        }
        for a in raw_adjustments
        if isinstance(a, dict) and (a.get("event_id") or a.get("eventId"))
    ]
    jitter_min = int(configuration.get("jitter_minutes") or 0) if (simulation_type == "timestamp_uncertainty" and not event_adjustments) else 0
    drop_ent_ids = set(configuration.get("drop_or_split_entity_ids", []))
    if simulation_type == "identity_uncertainty" and not drop_ent_ids:
        # Drop any entities referenced in pending resolution proposals to simulate unmerged split identities
        for p in db.query(EntityResolutionProposal).filter(EntityResolutionProposal.case_id == case_id).all():
            drop_ent_ids.add(p.entity_b_id)

    target_hyps = baseline_hypotheses
    if simulation_type == "hypothesis_comparison" and configuration.get("hypothesis_ids"):
        sel = set(configuration["hypothesis_ids"])
        target_hyps = [h for h in baseline_hypotheses if h.hypothesis_id in sel] or baseline_hypotheses

    mem_engine = None
    sdb = None
    try:
        mem_engine, sdb = _create_isolated_snapshot_session(
            db,
            case_id,
            drop_evidence_ids=drop_ev_ids if simulation_type == "source_removal" else set(),
            jitter_minutes=jitter_min,
            event_adjustments=event_adjustments if simulation_type == "timestamp_uncertainty" else [],
            drop_entity_ids=drop_ent_ids if simulation_type == "identity_uncertainty" else set(),
        )
        sim_findings = sdb.query(AnomalyFinding).filter(AnomalyFinding.case_id == case_id).all()
        sim_events = sdb.query(InvestigationEvent).filter(InvestigationEvent.case_id == case_id).all()
        sim_entities = sdb.query(Entity).filter(Entity.case_id == case_id).all()
        sim_contradictions = sdb.query(ContradictionRecord).filter(ContradictionRecord.case_id == case_id).all()
        kept_ev_ids = all_ev_ids - (drop_ev_ids if simulation_type == "source_removal" else set())

        base_keys = {(f.category, f.title): f for f in baseline_findings}
        sim_keys = {(f.category, f.title): f for f in sim_findings}

        disappeared = [base_keys[k].title for k in sorted(set(base_keys) - set(sim_keys))]
        persisted = [base_keys[k].title for k in sorted(set(base_keys) & set(sim_keys))]
        newly_triggered = [sim_keys[k].title for k in sorted(set(sim_keys) - set(base_keys))]

        hyp_impacts = _score_hypotheses_after_perturbation(
            target_hyps,
            kept_ev_ids=kept_ev_ids,
            sim_contradictions=sim_contradictions,
            sim_type=simulation_type,
        )

        timeline_cmp = (
            _build_timeline_comparison(baseline_events, sim_events, event_adjustments, jitter_min)
            if simulation_type == "timestamp_uncertainty"
            else None
        )

        # Robustness metrics (no misleading single "universal truth score")
        independent_corr = sum(
            1 for f in baseline_findings if len(json.loads(f.supporting_evidence_ids_json or "[]")) >= 2
        )
        single_source_deps = sum(
            1 for f in baseline_findings if len(json.loads(f.supporting_evidence_ids_json or "[]")) == 1
        )
        affected_count = len(disappeared) + len(newly_triggered)
        weakened_hyps = sum(1 for h in hyp_impacts if h["delta"] < -0.02)
        base_n = max(1, len(baseline_findings))
        change_rate = round(min(1.0, len(disappeared) / float(base_n)), 4)

        baseline_counts = {
            "evidence_files": len(evidence_files),
            "events": len(baseline_events),
            "findings": len(baseline_findings),
            "contradictions": len(baseline_contradictions),
            "hypotheses": len(baseline_hypotheses),
        }
        simulated_counts = {
            "evidence_files": len(kept_ev_ids),
            "events": len(sim_events),
            "entities": len(sim_entities),
            "findings": len(sim_findings),
            "contradictions": len(sim_contradictions),
        }
        affected_payload: dict[str, Any] = {
            "disappeared": disappeared[:40],
            "persisted": persisted[:40],
            "newly_triggered": newly_triggered[:40],
        }
        if timeline_cmp is not None:
            affected_payload["timeline_comparison"] = timeline_cmp
        robustness = {
            "affected_findings_count": affected_count,
            "independently_corroborated_findings_count": independent_corr,
            "single_source_dependencies_count": single_source_deps,
            "hypotheses_weakened_count": weakened_hyps,
            "findings_surviving_uncertainty_count": len(persisted),
            "source_removal_change_rate": change_rate,
        }
        seed_input = json.dumps(
            {
                "case_id": case_id,
                "simulation_type": simulation_type,
                "configuration": configuration,
                "evidence_hashes": sorted(ef.sha256_hash for ef in evidence_files),
            },
            sort_keys=True,
        )
        seed_hash = hashlib.sha256(seed_input.encode("utf-8")).hexdigest()[:32]
    finally:
        if sdb is not None:
            sdb.close()
        if mem_engine is not None:
            mem_engine.dispose()

    sim_row = SimulationRun(
        simulation_id=f"SIM-{uuid.uuid4().hex[:8].upper()}",
        case_id=case_id,
        simulation_type=simulation_type,
        configuration_json=json.dumps(configuration, sort_keys=True),
        is_isolated=True,
        original_state_modified=False,
        temporary_snapshot_discarded=True,
        non_evidentiary_disclaimer=NON_EVIDENTIARY_DISCLAIMER,
        baseline_counts_json=json.dumps(baseline_counts),
        simulated_counts_json=json.dumps(simulated_counts),
        affected_findings_json=json.dumps(affected_payload),
        hypothesis_impacts_json=json.dumps(hyp_impacts),
        robustness_metrics_json=json.dumps(robustness),
        reproducible_seed_hash=seed_hash,
        created_by=actor,
    )
    db.add(sim_row)
    db.flush()
    return sim_row


def serialize_simulation(s: SimulationRun) -> dict[str, Any]:
    return {
        "simulation_id": s.simulation_id,
        "case_id": s.case_id,
        "simulation_type": s.simulation_type,
        "configuration": json.loads(s.configuration_json or "{}"),
        "is_isolated": bool(s.is_isolated),
        "original_state_modified": bool(s.original_state_modified),
        "temporary_snapshot_discarded": bool(s.temporary_snapshot_discarded),
        "non_evidentiary_disclaimer": s.non_evidentiary_disclaimer,
        "baseline_counts": json.loads(s.baseline_counts_json or "{}"),
        "simulated_counts": json.loads(s.simulated_counts_json or "{}"),
        "affected_findings": json.loads(s.affected_findings_json or "{}"),
        "hypothesis_impacts": json.loads(s.hypothesis_impacts_json or "[]"),
        "robustness_metrics": json.loads(s.robustness_metrics_json or "{}"),
        "reproducible_seed_hash": s.reproducible_seed_hash,
        "created_by": s.created_by,
        "created_at": s.created_at.isoformat() if s.created_at else None,
    }


def generate_simulation_scenarios(db: Session, case_id: str) -> list[dict[str, Any]]:
    """Build dynamic non-destructive Crash Test scenario presets from actual case records."""
    case_obj = db.query(Case).filter(Case.case_id == case_id).first()
    if not case_obj:
        return []
    is_synth = bool(case_obj.is_demo)
    evidence_files = db.query(EvidenceFile).filter(EvidenceFile.case_id == case_id).order_by(EvidenceFile.uploaded_at.asc()).all()
    events = db.query(InvestigationEvent).filter(InvestigationEvent.case_id == case_id).order_by(InvestigationEvent.sort_key.asc()).all()
    entities = db.query(Entity).filter(Entity.case_id == case_id).order_by(Entity.mention_count.desc()).all()
    proposals = db.query(EntityResolutionProposal).filter(EntityResolutionProposal.case_id == case_id).all()
    hypotheses = db.query(InvestigationHypothesis).filter(InvestigationHypothesis.case_id == case_id).all()

    scenarios: list[dict[str, Any]] = []
    if evidence_files:
        # Pick evidence most cited in findings or first analysed evidence
        findings = db.query(AnomalyFinding).filter(AnomalyFinding.case_id == case_id).all()
        single_ev_id = next(
            (json.loads(f.supporting_evidence_ids_json or "[]")[0] for f in findings if len(json.loads(f.supporting_evidence_ids_json or "[]")) == 1),
            evidence_files[0].evidence_id,
        )
        target_ef = next((e for e in evidence_files if e.evidence_id == single_ev_id), evidence_files[0])
        scenarios.append({
            "scenarioId": f"SIM-SCEN-{case_id}-01",
            "caseId": case_id,
            "simulationType": "SOURCE_REMOVAL",
            "title": f"Remove Single/Primary Source ({target_ef.original_filename})",
            "description": f"Tests which findings and hypotheses rely exclusively on {target_ef.evidence_id}.",
            "config": {"removedEvidenceIds": [target_ef.evidence_id]},
            "isSynthetic": is_synth,
        })

    timed_ev = next((e for e in events if not e.is_missing_timestamp), None)
    if timed_ev is not None:
        scenarios.append({
            "scenarioId": f"SIM-SCEN-{case_id}-02",
            "caseId": case_id,
            "simulationType": "TIMESTAMP_UNCERTAINTY",
            "title": f"Bounded Clock Drift (+60m on {timed_ev.source_evidence_id})",
            "description": "Applies a bounded timestamp offset inside an isolated snapshot to detect ordering fragility.",
            "config": {
                "eventAdjustments": [
                    {
                        "eventId": timed_ev.event_id,
                        "deltaMinutes": 60,
                        "boundNote": "Bounded clock-drift / timezone offset sensitivity test",
                    }
                ]
            },
            "isSynthetic": is_synth,
        })

    target_ent_id = proposals[0].entity_b_id if proposals else (entities[0].entity_id if entities else None)
    if target_ent_id:
        ent_label = next((e.display_label for e in entities if e.entity_id == target_ent_id), target_ent_id)
        scenarios.append({
            "scenarioId": f"SIM-SCEN-{case_id}-03",
            "caseId": case_id,
            "simulationType": "IDENTITY_UNCERTAINTY",
            "title": f"Mark Identity Uncertain ({ent_label})",
            "description": "Splits/removes identity linkage in an isolated copy to evaluate graph & finding impact.",
            "config": {"unknownEntityIds": [target_ent_id]},
            "isSynthetic": is_synth,
        })

    if hypotheses:
        scenarios.append({
            "scenarioId": f"SIM-SCEN-{case_id}-04",
            "caseId": case_id,
            "simulationType": "ALTERNATIVE_HYPOTHESIS_COMPARISON",
            "title": f"Compare All Competing Hypotheses ({len(hypotheses)})",
            "description": "Evaluates marginal support reliance across all candidate hypotheses without selecting a single winner.",
            "config": {"hypothesisIds": [h.hypothesis_id for h in hypotheses]},
            "isSynthetic": is_synth,
        })
    return scenarios


def compute_robustness_report(db: Session, case_id: str) -> dict[str, Any]:
    """Compute transparent leave-one-out sensitivity & corroboration metrics with zero truth score."""
    case_obj = db.query(Case).filter(Case.case_id == case_id).first()
    if not case_obj:
        raise ValidationError(f"Case '{case_id}' not found.")

    evidence_files = db.query(EvidenceFile).filter(EvidenceFile.case_id == case_id).all()
    findings = db.query(AnomalyFinding).filter(AnomalyFinding.case_id == case_id).all()
    hypotheses = db.query(InvestigationHypothesis).filter(InvestigationHypothesis.case_id == case_id).all()
    challenges = db.query(DevilsAdvocateChallenge).filter(DevilsAdvocateChallenge.case_id == case_id).all()
    contradictions = db.query(ContradictionRecord).filter(ContradictionRecord.case_id == case_id).all()
    gaps = db.query(EvidenceGap).filter(EvidenceGap.case_id == case_id).all()
    sims = db.query(SimulationRun).filter(SimulationRun.case_id == case_id).order_by(SimulationRun.created_at.desc()).all()

    total_findings = len(findings)
    finding_sources = {f.finding_id: json.loads(f.supporting_evidence_ids_json or "[]") for f in findings}
    corroborated = [f for f in findings if len(finding_sources[f.finding_id]) >= 2]
    single_source = [f for f in findings if len(finding_sources[f.finding_id]) == 1]
    zero_source = [f for f in findings if len(finding_sources[f.finding_id]) == 0]

    source_sensitivity: list[dict[str, Any]] = []
    for ef in evidence_files:
        disappeared_ids: list[str] = []
        weakened_count = 0
        for f in findings:
            srcs = finding_sources[f.finding_id]
            if ef.evidence_id not in srcs:
                continue
            remaining = [sid for sid in srcs if sid != ef.evidence_id]
            if len(remaining) == 0:
                disappeared_ids.append(f.finding_id)
            else:
                weakened_count += 1
        if disappeared_ids or weakened_count:
            source_sensitivity.append({
                "evidenceId": ef.evidence_id,
                "title": ef.original_filename,
                "disappearedCount": len(disappeared_ids),
                "disappearedFindingIds": disappeared_ids,
                "weakenedCount": weakened_count,
                "survivingCount": max(0, total_findings - len(disappeared_ids)),
            })
    source_sensitivity.sort(key=lambda s: (-s["disappearedCount"], -s["weakenedCount"], s["evidenceId"]))

    open_challenges = [c for c in challenges if c.status in {"open", "requires_verification"}]
    unresolved_ctrs = [c for c in contradictions if not c.is_formatting_or_tz_only and c.resolution_status in {"unresolved", "under_review"}]

    hyps_by_ev: dict[str, list[str]] = {}
    for h in hypotheses:
        refs = json.loads(h.supporting_evidence_json or "[]") + json.loads(h.contradicting_evidence_json or "[]")
        for r in refs:
            if isinstance(r, dict) and r.get("evidence_id"):
                hyps_by_ev.setdefault(str(r["evidence_id"]), [])
                if h.hypothesis_id not in hyps_by_ev[str(r["evidence_id"])]:
                    hyps_by_ev[str(r["evidence_id"])].append(h.hypothesis_id)

    hypotheses_uncertainty = []
    for h in hypotheses:
        h_supp = {str(r.get("evidence_id")) for r in json.loads(h.supporting_evidence_json or "[]") if r.get("evidence_id")}
        h_ch = [c for c in open_challenges if c.target_id == h.hypothesis_id]
        h_gaps = [
            g
            for g in gaps
            if any(str(r.get("evidence_id")) in h_supp for r in json.loads(g.affected_references_json or "[]"))
        ]
        hypotheses_uncertainty.append({
            "hypothesisId": h.hypothesis_id,
            "title": h.title,
            "status": h.status.upper(),
            "openChallengesCount": len(h_ch),
            "evidenceGapsCount": len(h_gaps),
            "missingEvidenceCount": len(json.loads(h.missing_evidence_json or "[]")),
        })

    ratio = round(len(corroborated) / total_findings, 3) if total_findings > 0 else 0.0
    now_iso = datetime.now(timezone.utc).isoformat()
    return {
        "reportId": f"RPT-{case_id}-{int(datetime.now(timezone.utc).timestamp())}",
        "caseId": case_id,
        "generatedAt": now_iso,
        "isSynthetic": bool(case_obj.is_demo),
        "hasUniversalTruthScore": False,
        "universalTruthScoreNote": (
            "NO universal truth score is computed. Robustness reflects structural dependency on local evidence "
            "records and deterministic rule coverage, never factual guilt or legal proof."
        ),
        "summaryMetrics": {
            "totalFindings": total_findings,
            "independentlyCorroboratedFindingsCount": len(corroborated),
            "singleSourceFindingsCount": len(single_source),
            "zeroSourceFindingsCount": len(zero_source),
            "corroborationCoverageRatio": ratio,
            "unresolvedContradictionsCount": len(unresolved_ctrs),
            "openChallengesCount": len(open_challenges),
            "evidenceGapsCount": len(gaps),
            "recordedSimulationsCount": len(sims),
        },
        "metricMethodology": {
            "formula": "corroborationCoverageRatio = count(findings with supporting_evidence_ids >= 2) / totalFindings",
            "assumptions": [
                "Independent corroboration assumes listed source evidence IDs come from non-identical extraction sources.",
                "Leave-one-out sensitivity evaluates single-source dependency removal deterministically per evidence item.",
            ],
            "limitations": [
                "Does NOT measure source authenticity, external custody legality, or factual veracity.",
                "Corroboration metrics do NOT prove a hypothesis is true.",
            ],
        },
        "singleSourceDependencies": [
            {
                "findingId": f.finding_id,
                "statement": f.title,
                "soleEvidenceIds": finding_sources[f.finding_id],
            }
            for f in single_source
        ],
        "zeroSourceFindings": [
            {
                "findingId": f.finding_id,
                "statement": f.title,
                "category": f.category,
            }
            for f in zero_source
        ],
        "independentCorroboration": [
            {
                "findingId": f.finding_id,
                "statement": f.title,
                "corroborationCount": len(finding_sources[f.finding_id]),
                "sourceEvidenceIds": finding_sources[f.finding_id],
            }
            for f in corroborated
        ],
        "sourceSensitivity": source_sensitivity,
        "hypothesesAffectedByUncertainty": hypotheses_uncertainty,
        "contradictionsInfluencingConclusions": [
            {
                "contradictionId": c.contradiction_id,
                "category": c.contradiction_type,
                "title": c.title,
                "status": c.resolution_status,
            }
            for c in unresolved_ctrs
        ],
        "evidenceGapsAffectingReliability": [
            {
                "gapId": g.gap_id,
                "importance": g.impact_level.upper(),
                "title": g.title,
                "affectedHypothesisIds": sorted({
                    hid
                    for r in json.loads(g.affected_references_json or "[]")
                    if isinstance(r, dict) and r.get("evidence_id")
                    for hid in hyps_by_ev.get(str(r["evidence_id"]), [])
                }),
            }
            for g in gaps
        ],
        "recentSimulations": [
            {
                "simulationId": s.simulation_id,
                "simulationType": s.simulation_type.upper(),
                "title": f"{s.simulation_type} ({s.simulation_id})",
                "reproducibilityHash": s.reproducible_seed_hash,
                "createdAt": s.created_at.isoformat() if s.created_at else None,
            }
            for s in sims[:5]
        ],
    }


def render_robustness_markdown(report: dict[str, Any]) -> str:
    """Export a robustness report dict to a structured human-readable Markdown document."""
    m = report["summaryMetrics"]
    meth = report["metricMethodology"]
    lines = [
        f"# CASEWEAVE V2 — Robustness Report ({report['caseId']})",
        "",
        f"> **Notice:** {report['universalTruthScoreNote']}",
        f"> **Generated:** {report['generatedAt']} | **Synthetic:** {report['isSynthetic']}",
        "",
        "## Summary Metrics",
        f"- Total Findings: {m['totalFindings']}",
        f"- Independently Corroborated Findings (>=2 sources): {m['independentlyCorroboratedFindingsCount']}",
        f"- Single-Source Findings: {m['singleSourceFindingsCount']}",
        f"- Case-Level / Zero-Source Findings (e.g., pending entity proposals): {m.get('zeroSourceFindingsCount', 0)}",
        f"- Corroboration Coverage Ratio: {m['corroborationCoverageRatio']}",
        f"- Unresolved Contradictions: {m['unresolvedContradictionsCount']}",
        f"- Open Devil's Advocate Challenges: {m['openChallengesCount']}",
        f"- Evidence Gaps: {m['evidenceGapsCount']}",
        f"- Recorded Simulations: {m['recordedSimulationsCount']}",
        "",
        "## Metric Formula, Assumptions & Limitations",
        f"- **Formula:** `{meth['formula']}`",
        *[f"- **Assumption:** {a}" for a in meth["assumptions"]],
        *[f"- **Limitation:** {l}" for l in meth["limitations"]],
        "",
        "## Single-Source Dependencies",
    ]
    if report["singleSourceDependencies"]:
        lines.extend(
            f"- **{f['findingId']}**: {f['statement']} (Sole source: {', '.join(f['soleEvidenceIds'])})"
            for f in report["singleSourceDependencies"]
        )
    else:
        lines.append("- None identified.")

    lines.extend(["", "## Source-Removal Sensitivity (Leave-One-Out)"])
    if report["sourceSensitivity"]:
        lines.extend(
            f"- **{s['evidenceId']}** ({s['title']}): {s['disappearedCount']} disappeared, {s['weakenedCount']} weakened, {s['survivingCount']} surviving"
            for s in report["sourceSensitivity"]
        )
    else:
        lines.append("- No findings depend solely or partially on single evidence items.")
    return "\n".join(lines)
