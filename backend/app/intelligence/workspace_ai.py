"""Read-only grounded AI interpretation helpers for all six Approach 2 innovation workspaces."""

from __future__ import annotations

import json
import time
from typing import Any

from sqlalchemy.orm import Session

from ..ai.providers import get_ai_provider
from ..config import RuntimeSettings
from ..core.errors import NotFoundError, ValidationError
from ..models import (
    AnomalyFinding,
    Case,
    ContradictionRecord,
    DevilsAdvocateChallenge,
    EvidenceFile,
    EvidenceGap,
    InvestigationEvent,
    InvestigationHypothesis,
    SimulationRun,
)
from .assistant import _sanitize_invalid_refs, validate_citations_and_claims


VALID_WORKSPACES = (
    "hypothesis_arena",
    "devils_advocate",
    "contradictions",
    "evidence_shadow",
    "crash_test",
    "robustness",
)

WORKSPACE_SYSTEM_PROMPTS = {
    "hypothesis_arena": (
        "You are assisting with CASEWEAVE Hypothesis Arena. Compare competing hypotheses neutrally. "
        "NEVER declare one hypothesis proven true or pick a single winner. Highlight shared/conflicting evidence, "
        "unsupported assumptions, and what missing record would distinguish the hypotheses. Copy all [EVD-...]/[HYP-...] IDs verbatim."
    ),
    "devils_advocate": (
        "You are acting as CASEWEAVE Devil's Advocate. Challenge the strongest claims and single-source dependencies, "
        "identifying plausible benign or alternative explanations (clock skew, timezone offset, shared devices, routine activity). "
        "Copy all [EVD-...]/[CHL-...]/[FND-...] IDs verbatim."
    ),
    "contradictions": (
        "You are assisting with CASEWEAVE Contradiction Explorer. Explain both Side A and Side B objectively, "
        "and clearly separate substantive conflicts (impossible travel, conflicting amounts/statements) from pure timezone/formatting noise. "
        "Copy all [EVD-...]/[CTR-...] IDs verbatim."
    ),
    "evidence_shadow": (
        "You are assisting with CASEWEAVE Evidence Shadow. Explain the highest-priority missing or incomplete evidence records "
        "and why each gap matters for investigative confidence. Missing evidence is NOT proof of concealment or guilt. "
        "Copy all [EVD-...]/[GAP-...] IDs verbatim."
    ),
    "crash_test": (
        "You are interpreting a NON-EVIDENTIARY Crash Test simulation run computed on an isolated disposable snapshot. "
        "Explicitly state that simulated outputs are NOT forensic evidence and never modify original findings. "
        "Explain which findings disappeared/survived and what fragility that reveals. Copy all [SIM-...]/[EVD-...]/[HYP-...] IDs verbatim."
    ),
    "robustness": (
        "You are interpreting a CASEWEAVE Robustness Report. Do NOT invent or imply a single universal truth score. "
        "Explain which findings rely on single sources vs independent corroboration, zero-source case-level checks, "
        "and the most fragile source-removal dependencies. Copy all [EVD-...]/[FND-...] IDs verbatim."
    ),
}


def interpret_workspace(
    db: Session,
    case_id: str,
    workspace: str,
    settings: RuntimeSettings,
    *,
    simulation_id: str | None = None,
    focus_question: str | None = None,
) -> dict[str, Any]:
    """Generate strictly read-only, citation-validated AI_INTERPRETATION for any Approach 2 workspace."""
    ws = workspace.strip().lower()
    if ws not in VALID_WORKSPACES:
        raise ValidationError(f"Unsupported workspace '{workspace}'. Expected one of: {', '.join(VALID_WORKSPACES)}.")
    case_obj = db.query(Case).filter(Case.case_id == case_id).first()
    if not case_obj:
        raise NotFoundError(f"Case '{case_id}' not found.")

    t0 = time.perf_counter()
    evidence_files = db.query(EvidenceFile).filter(EvidenceFile.case_id == case_id).all()
    events = db.query(InvestigationEvent).filter(InvestigationEvent.case_id == case_id).all()
    findings = db.query(AnomalyFinding).filter(AnomalyFinding.case_id == case_id).all()
    hyps = db.query(InvestigationHypothesis).filter(InvestigationHypothesis.case_id == case_id).all()
    challenges = db.query(DevilsAdvocateChallenge).filter(DevilsAdvocateChallenge.case_id == case_id).all()
    contradictions = db.query(ContradictionRecord).filter(ContradictionRecord.case_id == case_id).all()
    gaps = db.query(EvidenceGap).filter(EvidenceGap.case_id == case_id).order_by(EvidenceGap.priority_score.desc()).all()
    sims = db.query(SimulationRun).filter(SimulationRun.case_id == case_id).order_by(SimulationRun.created_at.desc()).all()

    valid_evidence_ids = {ef.evidence_id for ef in evidence_files}
    valid_finding_ids = {f.finding_id for f in findings}
    valid_contradiction_ids = {c.contradiction_id for c in contradictions}
    valid_hypothesis_ids = {h.hypothesis_id for h in hyps}
    valid_challenge_ids = {ch.challenge_id for ch in challenges}
    valid_gap_ids = {g.gap_id for g in gaps}
    valid_simulation_ids = {s.simulation_id for s in sims}
    valid_locs_by_evd: dict[str, set[str]] = {}
    for ev in events:
        if ev.source_location:
            valid_locs_by_evd.setdefault(ev.source_evidence_id, set()).add(ev.source_location)

    facts: list[str] = []
    det_points: list[str] = []
    hyp_points: list[str] = []
    citations: list[dict[str, str]] = []
    disclaimer = (
        "AI_INTERPRETATION ONLY — read-only synthesis generated locally. "
        "It does NOT modify case records and never becomes verified evidence automatically."
    )

    def add_cite(eid: str, loc: str) -> None:
        if eid in valid_evidence_ids and not any(c["evidence_id"] == eid and c["source_location"] == loc for c in citations):
            citations.append({"evidence_id": eid, "source_location": loc})

    if not evidence_files:
        return {
            "workspace": ws,
            "case_id": case_id,
            "epistemic_class": "AI_INTERPRETATION",
            "mode": "Deterministic Local Fallback",
            "used_fallback": True,
            "abstained": True,
            "latency_ms": round((time.perf_counter() - t0) * 1000, 1),
            "interpretation": f"Insufficient evidence in {case_id}: upload and analyse files before generating AI interpretation.",
            "structured_points": {},
            "citations": [],
            "citation_validation": {
                "cited_ids_valid": True,
                "source_locations_valid": True,
                "invalid_source_locations": [],
                "validated_evidence_ids": [],
                "rejected_references": [],
                "unsupported_claims": [],
                "grounded_claim_ratio": 1.0,
                "claim_evidence_map": [],
            },
            "non_evidentiary_disclaimer": disclaimer,
            "uncertainty_notes": ["No evidence files exist in this case."],
        }

    default_q = ""
    structured: dict[str, Any] = {}

    if ws == "hypothesis_arena":
        default_q = focus_question or "Compare competing hypotheses, key assumptions, conflicting evidence, and distinguishing records needed without picking a single winner."
        for h in hyps[:5]:
            supp = [str(r.get("evidence_id")) for r in json.loads(h.supporting_evidence_json or "[]") if str(r.get("evidence_id")) in valid_evidence_ids]
            contra = [str(r.get("evidence_id")) for r in json.loads(h.contradicting_evidence_json or "[]") if str(r.get("evidence_id")) in valid_evidence_ids]
            assumps = json.loads(h.assumptions_json or "[]")
            miss = json.loads(h.missing_evidence_json or "[]")
            hyp_points.append(
                f"[{h.hypothesis_id} | {h.assessment_level} ({h.confidence:.0%}) | {h.status}] {h.title}. Support: {', '.join(supp[:4]) or 'none'}. Contra: {', '.join(contra[:3]) or 'none'}. Assumption: {assumps[0] if assumps else 'None'}. Missing: {miss[0] if miss else 'None'}."
            )
            for eid in supp[:3] + contra[:2]:
                add_cite(eid, h.hypothesis_id)
        structured = {
            "competing_count": len(hyps),
            "forces_single_winner": False,
            "key_missing_distinguishers": [m for h in hyps for m in json.loads(h.missing_evidence_json or "[]")][:5],
        }
        det_summary = f"{len(hyps)} competing hypothesis(es) remain open; none is declared proven true."

    elif ws == "devils_advocate":
        default_q = focus_question or "Summarize the highest-risk assumptions, single-source dependencies, and plausible alternative explanations."
        for ch in challenges[:7]:
            refs = [str(r.get("evidence_id")) for r in json.loads(ch.affected_evidence_references_json or "[]") if str(r.get("evidence_id")) in valid_evidence_ids]
            det_points.append(f"[{ch.challenge_id} | {ch.challenge_category} | {ch.severity}] {ch.title}. Alt: {ch.alternative_explanation[:140]}")
            for eid in refs[:2]:
                add_cite(eid, ch.challenge_id)
        structured = {
            "open_challenges": sum(1 for c in challenges if c.status in {"open", "requires_verification"}),
            "alternative_explanations": [c.alternative_explanation for c in challenges[:4]],
        }
        det_summary = f"Flagged {len(challenges)} adversarial challenge(s); review single-source items and alternative explanations before concluding."

    elif ws == "contradictions":
        default_q = focus_question or "Explain the substantive contradictions on both sides and clearly distinguish them from timezone or formatting differences."
        sub = [c for c in contradictions if not c.is_formatting_or_tz_only]
        tz = [c for c in contradictions if c.is_formatting_or_tz_only]
        for c in sub[:5] + tz[:2]:
            label = "TZ/FORMAT-ONLY" if c.is_formatting_or_tz_only else "SUBSTANTIVE"
            det_points.append(f"[{c.contradiction_id} | {label} | {c.resolution_status}] {c.title}: Side A ({c.side_a_summary}) vs Side B ({c.side_b_summary}).")
            for ref in json.loads(c.side_a_references_json or "[]")[:2] + json.loads(c.side_b_references_json or "[]")[:2]:
                add_cite(str(ref.get("evidence_id") or ""), c.contradiction_id)
        structured = {"substantive_count": len(sub), "formatting_or_tz_only_count": len(tz)}
        det_summary = f"Detected {len(sub)} substantive conflict(s) and {len(tz)} timezone/formatting difference(s) (noise filtered by default)."

    elif ws == "evidence_shadow":
        default_q = focus_question or "Identify the most important missing or incomplete evidence records and explain why they matter."
        for g in gaps[:6]:
            refs = [str(r.get("evidence_id")) for r in json.loads(g.affected_references_json or "[]") if str(r.get("evidence_id")) in valid_evidence_ids]
            det_points.append(f"[{g.gap_id} | {g.impact_level.upper()} | score {g.priority_score:.0f}] {g.title}: {g.description[:140]}")
            for eid in refs[:2]:
                add_cite(eid, g.gap_id)
        for ef in [e for e in evidence_files if e.status != "Successfully analysed"][:4]:
            facts.append(f"[{ef.evidence_id} | file_status] {ef.original_filename}: {ef.status} — {ef.plain_summary}")
            add_cite(ef.evidence_id, "file_status")
        structured = {"total_gaps": len(gaps), "incomplete_files": sum(1 for e in evidence_files if e.status != "Successfully analysed")}
        det_summary = f"Identified {len(gaps)} prioritized evidence gap(s). Missing evidence reflects visibility limits, not proof of concealment."

    elif ws == "crash_test":
        disclaimer = (
            "NON-EVIDENTIARY SIMULATION INTERPRETATION (SIMULATED_OUTCOME / AI_INTERPRETATION): "
            "Computed strictly on disposable isolated snapshots. NOT forensic evidence and never modifies original case state."
        )
        sim = next((s for s in sims if s.simulation_id == simulation_id), sims[0] if sims else None)
        if not sim:
            return {
                "workspace": ws,
                "case_id": case_id,
                "epistemic_class": "AI_INTERPRETATION",
                "mode": "Deterministic Local Fallback",
                "used_fallback": True,
                "abstained": True,
                "latency_ms": round((time.perf_counter() - t0) * 1000, 1),
                "interpretation": "No Crash Test simulations have been executed yet. Run one of the four isolated simulation modes first.",
                "structured_points": {"simulations_count": 0},
                "citations": [],
                "citation_validation": {
                    "cited_ids_valid": True,
                    "source_locations_valid": True,
                    "invalid_source_locations": [],
                    "validated_evidence_ids": [],
                    "rejected_references": [],
                    "unsupported_claims": [],
                    "grounded_claim_ratio": 1.0,
                    "claim_evidence_map": [],
                },
                "non_evidentiary_disclaimer": disclaimer,
                "uncertainty_notes": ["No simulation run available to interpret."],
            }
        aff = json.loads(sim.affected_findings_json or "{}")
        rob = json.loads(sim.robustness_metrics_json or "{}")
        cfg = json.loads(sim.configuration_json or "{}")
        det_points.append(
            f"[{sim.simulation_id} | {sim.simulation_type}] isolated={sim.is_isolated}, original_state_modified={sim.original_state_modified}. "
            f"Disappeared: {len(aff.get('disappeared', []))}, Persisted: {len(aff.get('persisted', []))}, Weakened hypotheses: {rob.get('hypotheses_weakened_count', 0)}, Change rate: {rob.get('source_removal_change_rate', 0)}."
        )
        for eid in (cfg.get("removed_evidence_ids") or cfg.get("removedEvidenceIds") or [])[:4]:
            if eid in valid_evidence_ids:
                facts.append(f"[{eid} | file_metadata] Dropped inside isolated snapshot only.")
                add_cite(eid, "file_metadata")
        for hi in json.loads(sim.hypothesis_impacts_json or "[]")[:4]:
            hyp_points.append(f"[{hi['hypothesis_id']}] {hi['baseline_confidence']} -> {hi['simulated_confidence']} ({hi['impact_label']}).")
        default_q = focus_question or f"Interpret isolated Crash Test simulation {sim.simulation_id} ({sim.simulation_type}) and clarify it is non-evidentiary."
        structured = {"simulation_id": sim.simulation_id, "simulation_type": sim.simulation_type, "is_isolated": True, "original_state_modified": False}
        det_summary = f"Simulation {sim.simulation_id} ({sim.simulation_type}) ran in isolation (original_state_modified=false): {len(aff.get('disappeared', []))} finding(s) disappeared, {len(aff.get('persisted', []))} survived."

    else:  # robustness
        corr = sum(1 for f in findings if len(json.loads(f.supporting_evidence_ids_json or "[]")) >= 2)
        single = [f for f in findings if len(json.loads(f.supporting_evidence_ids_json or "[]")) == 1]
        zero = [f for f in findings if len(json.loads(f.supporting_evidence_ids_json or "[]")) == 0]
        for f in single[:6]:
            ev_ids = [eid for eid in json.loads(f.supporting_evidence_ids_json or "[]") if eid in valid_evidence_ids]
            det_points.append(f"[{f.finding_id} | SINGLE-SOURCE | {', '.join(ev_ids)}] {f.title}")
            for eid in ev_ids:
                add_cite(eid, f.finding_id)
        if zero:
            det_points.append(f"Case-level zero-source findings ({len(zero)}): e.g., {', '.join(f.finding_id for f in zero[:3])} (entity resolution checks).")
        default_q = focus_question or "Explain structural corroboration depth, single-source dependencies, and why no universal truth score is computed."
        structured = {
            "total_findings": len(findings),
            "corroborated": corr,
            "single_source": len(single),
            "zero_source": len(zero),
            "has_universal_truth_score": False,
        }
        det_summary = f"Out of {len(findings)} findings, {corr} have >=2 sources, {len(single)} are single-source dependent, and {len(zero)} are zero-source case-level checks. No universal truth score is computed."

    provider = get_ai_provider(settings)
    used_fallback = True
    mode = "Deterministic Local Fallback"
    text = det_summary
    uncertainty_notes: list[str] = []

    if provider.provider_id != "deterministic" and (facts or det_points or hyp_points):
        ai_res = provider.generate_grounded_summary(
            settings,
            question=default_q,
            facts=facts,
            findings=det_points,
            hypotheses=hyp_points,
            system_prompt=WORKSPACE_SYSTEM_PROMPTS[ws],
            max_tokens=360,
        )
        if ai_res.ok and ai_res.text:
            used_fallback = False
            mode = f"{provider.display_name} ({ai_res.model_used})"
            text = ai_res.text
        else:
            uncertainty_notes.append(ai_res.error or "Local AI unavailable; deterministic summary returned.")
            text = f"Deterministic fallback active: {det_summary}"

    cv = validate_citations_and_claims(
        text,
        valid_evidence_ids=valid_evidence_ids,
        valid_finding_ids=valid_finding_ids,
        valid_contradiction_ids=valid_contradiction_ids,
        valid_hypothesis_ids=valid_hypothesis_ids,
        valid_challenge_ids=valid_challenge_ids,
        valid_gap_ids=valid_gap_ids,
        valid_simulation_ids=valid_simulation_ids,
        valid_source_locations_by_evd=valid_locs_by_evd,
        grounded_facts=facts + det_points + hyp_points,
        citations=citations,
        abstained=False,
    )
    if cv["rejected_references"]:
        text = _sanitize_invalid_refs(text, cv["rejected_references"])
        msg = f"Citation Guard removed invalid/truncated reference(s): {', '.join(cv['rejected_references'])}"
        uncertainty_notes.append(msg)
        text = f"[Citation Guard Warning: {msg}]\n{text}"

    return {
        "workspace": ws,
        "case_id": case_id,
        "epistemic_class": "AI_INTERPRETATION",
        "mode": mode,
        "used_fallback": used_fallback,
        "abstained": False,
        "latency_ms": round((time.perf_counter() - t0) * 1000, 1),
        "interpretation": text,
        "structured_points": structured,
        "citations": citations[:20],
        "citation_validation": cv,
        "non_evidentiary_disclaimer": disclaimer,
        "uncertainty_notes": uncertainty_notes,
    }
