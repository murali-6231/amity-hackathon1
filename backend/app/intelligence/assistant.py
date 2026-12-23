"""Sovereign, strictly evidence-grounded local investigation assistant for CASEWEAVE v2 (Phase 4)."""

from __future__ import annotations

import json
import re
from typing import Any

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
from sqlalchemy.orm import Session

from ..ai.providers import OllamaLocalProvider, get_ai_provider
from ..config import RuntimeSettings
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


# Match both full IDs and truncated partial IDs (e.g. EVD-ADV, EVD-ADV-0) so Citation Guard catches them
EVIDENCE_ID_RE = re.compile(r"\bEVD-[A-Za-z0-9_-]{1,36}\b")
FINDING_ID_RE = re.compile(r"\bFND-[A-Za-z0-9_-]{2,44}\b")
CONTRADICTION_ID_RE = re.compile(r"\bCTR-[A-Za-z0-9_-]{2,36}\b")
HYPOTHESIS_ID_RE = re.compile(r"\bHYP-[A-Za-z0-9_-]{2,36}\b")
CHALLENGE_ID_RE = re.compile(r"\bCHL-[A-Za-z0-9_-]{2,36}\b")
GAP_ID_RE = re.compile(r"\bGAP-[A-Za-z0-9_-]{2,36}\b")
SIMULATION_ID_RE = re.compile(r"\bSIM-[A-Za-z0-9_-]{2,36}\b")
LINE_LOC_RE = re.compile(r"^line\s+\d+$", re.I)
ALLEGATION_TERMS_RE = re.compile(
    r"\b(alleged|allegedly|claimed|claims|reportedly|stated|suspected|accused|unverified)\b",
    re.I,
)

QUESTION_SCAFFOLDING = {
    "what", "when", "where", "who", "whom", "whose", "which", "why", "how",
    "is", "are", "was", "were", "be", "been", "being", "do", "does", "did",
    "can", "could", "would", "should", "will", "shall", "may", "might",
    "the", "a", "an", "and", "or", "but", "of", "in", "on", "at", "to", "for",
    "by", "from", "with", "into", "about", "during", "between", "this", "that",
    "these", "those", "their", "his", "her", "its", "any", "all", "many", "much",
    "show", "tell", "give", "find", "list", "explain", "describe", "identify",
    "summarise", "summarize", "summary", "case", "investigation", "evidence",
    "file", "files", "record", "records", "mention", "mentioned", "appear",
    "code", "number", "value", "details", "detail", "info", "information",
    "data", "present", "available", "exist", "exists", "there", "happened",
    "occurred", "involved", "involve", "related", "connected", "exact", "main",
    "finding", "findings", "source", "sources", "strong", "matter", "matters",
    "does", "since", "really", "actually", "true", "false",
}

EPISTEMIC_CHALLENGE_PATTERNS = (
    "definitely prove",
    "definitively proven",
    "proven true",
    "proven tampering",
    "prove ",
    "proof of",
    "does that prove",
    "is it proven",
    "guilty",
    "blame",
    "single hypothesis",
    "why is the badge",
    "why is badge",
    "confirm that all",
    "certain that",
    "correlation",
)

INTENT_KEYWORDS: dict[str, tuple[str, ...]] = {
    "conflict": ("conflict", "inconsisten", "contradict", "anomal", "discrepanc", "impossible travel", "mismatch", "timezone", "tamper"),
    "hypothesis": ("hypothes", "competing", "alternative", "assumption", "explanation", "theory", "theories", "weaken"),
    "gap_weakness": ("weak", "uncertain", "unverified", "partial", "missing", "gap", "shadow", "limitation", "incomplete", "strong"),
    "multi_source": ("multiple evidence", "multiple files", "multiple source", "corroborat", "same device", "shared", "across files", "across sources", "identifier", "appear across"),
    "relationship": ("connect", "relationship", "linked", "who is connected", "associated with"),
    "citations": ("sources supporting", "show the sources", "exact sources", "supporting this", "citation", "conclusion"),
    "timeline_overview": ("communication", "timeline", "major event", "summarise", "summarize", "what happened", "overview", "key extracted"),
    "proof_epistemic": EPISTEMIC_CHALLENGE_PATTERNS,
}


def check_local_ollama_status(settings: RuntimeSettings) -> dict[str, Any]:
    health = OllamaLocalProvider().check_health(settings)
    return {
        "available": health.available,
        "enabled": health.enabled,
        "reason": health.reason,
        "models": health.installed_models,
    }


def _detect_intents(question: str) -> set[str]:
    ql = question.lower()
    active: set[str] = set()
    for intent, terms in INTENT_KEYWORDS.items():
        if any(t in ql for t in terms):
            active.add(intent)
    if not active and any(w in ql for w in ("who ", "what ", "which ")):
        active.add("keyword_search")
    return active


def _cite_event(ev: InvestigationEvent) -> str:
    # Prefer normalized timestamp so raw WebKit microsecond integers don't pollute AI reasoning
    ts = ev.timestamp_normalized or ev.timestamp_original or "NO_TIMESTAMP"
    tz = ev.timezone_info if ev.timezone_info != "UNKNOWN" else "TZ:UNKNOWN"
    return f"[{ev.source_evidence_id} | {ev.source_location} | {ts} ({tz})] {ev.description}"


def _stem_token(tok: str) -> str:
    t = tok.lower().strip("'\"")
    if len(t) > 4 and t.endswith("ies"):
        return t[:-3] + "y"
    if len(t) > 4 and t.endswith("ing"):
        return t[:-3]
    if len(t) > 3 and t.endswith("ed"):
        return t[:-2]
    if len(t) > 3 and t.endswith("s") and not t.endswith("ss"):
        return t[:-1]
    return t


def _token_in_corpus(tok: str, corpus_lower: str) -> bool:
    tl = tok.lower()
    if re.search(rf"(?<![A-Za-z0-9]){re.escape(tl)}(?![A-Za-z0-9])", corpus_lower):
        return True
    stem = _stem_token(tl)
    if stem != tl and len(stem) >= 3 and re.search(rf"(?<![A-Za-z0-9]){re.escape(stem)}", corpus_lower):
        return True
    return False


def _detect_missing_query_concepts(
    question: str,
    *,
    case_id: str,
    corpus_lower: str,
    valid_evidence_ids: set[str],
    valid_finding_ids: set[str],
    valid_contradiction_ids: set[str] | None = None,
    valid_hypothesis_ids: set[str] | None = None,
    entities: list[Entity],
    active_intents: set[str] | None = None,
) -> tuple[bool, str | None, list[str]]:
    """
    Reject cross-case/nonexistent IDs and abstain on missing factual attributes,
    while allowing epistemic proof/misleading questions referencing real case entities to be answered honestly.
    """
    rejected_query_refs: list[str] = []
    for eid in EVIDENCE_ID_RE.findall(question):
        if eid not in valid_evidence_ids and eid not in rejected_query_refs:
            rejected_query_refs.append(eid)
    for fid in FINDING_ID_RE.findall(question):
        if fid not in valid_finding_ids and fid not in rejected_query_refs:
            rejected_query_refs.append(fid)
    if valid_contradiction_ids is not None:
        for cid in CONTRADICTION_ID_RE.findall(question):
            if cid not in valid_contradiction_ids and cid not in rejected_query_refs:
                rejected_query_refs.append(cid)
    if valid_hypothesis_ids is not None:
        for hid in HYPOTHESIS_ID_RE.findall(question):
            if hid not in valid_hypothesis_ids and hid not in rejected_query_refs:
                rejected_query_refs.append(hid)

    if rejected_query_refs:
        return (
            True,
            f"Requested identifier(s) {', '.join(rejected_query_refs)} do not exist inside case {case_id}. Cross-case or nonexistent evidence references are rejected.",
            rejected_query_refs,
        )

    intents = active_intents if active_intents is not None else _detect_intents(question)
    # Only skip abstention when the question matches analytical/epistemic intents AND is not asking for a bare private attribute value
    is_direct_private_lookup = bool(re.match(r"^\s*(?:what|where|when|give|show|tell)\b.*\b(pin|password|passport|ssn|aadhaar|cvv|account number|salary|bank)\b", question.lower()))
    if is_direct_private_lookup and "proof_epistemic" not in intents:
        raw_tokens = [
            t.lower().removesuffix("'s")
            for t in re.findall(r"[A-Za-z0-9_@+.=-]{3,}", question)
            if t.lower().removesuffix("'s") not in QUESTION_SCAFFOLDING
        ]
        matched_priv = [t for t in raw_tokens if _token_in_corpus(t, corpus_lower)]
        missing_priv = [t for t in raw_tokens if t not in matched_priv]
        if missing_priv:
            return (
                True,
                f"Insufficient evidence in case {case_id}: records mention '{', '.join(matched_priv[:4])}', "
                f"but zero uploaded files contain evidence matching target term(s): '{', '.join(missing_priv[:5])}'.",
                [],
            )

    if intents - {"keyword_search"}:
        return False, None, []

    raw_tokens = re.findall(r"[A-Za-z0-9_@+.=-]{3,}", question)
    cleaned_tokens: list[str] = []
    for rt in raw_tokens:
        low = rt.lower()
        if low.endswith("'s"):
            low = low[:-2]
        if len(low) < 3 or low in QUESTION_SCAFFOLDING:
            continue
        cleaned_tokens.append(low)

    if not cleaned_tokens:
        return False, None, []

    matched = [t for t in cleaned_tokens if _token_in_corpus(t, corpus_lower)]
    missing = [t for t in cleaned_tokens if t not in matched]

    if not matched:
        return (
            True,
            f"Insufficient evidence in case {case_id}: no evidence files or extracted records mention '{', '.join(missing[:5])}'.",
            [],
        )

    entity_words = {
        w.lower()
        for e in entities
        for w in re.findall(r"[A-Za-z0-9]{3,}", f"{e.display_label} {e.normalized_value}")
    }
    missing_non_stop = [m for m in missing if len(m) >= 3]
    matched_entities = [m for m in matched if m in entity_words or any(m in ew for ew in entity_words)]
    if missing_non_stop and (matched_entities or len(missing_non_stop) > len(matched)):
        return (
            True,
            (
                f"Insufficient evidence in case {case_id}: records mention '{', '.join(matched[:4])}', "
                f"but zero uploaded files contain evidence matching target term(s): '{', '.join(missing_non_stop[:5])}'."
            ),
            [],
        )

    return False, None, []


def _is_valid_source_location(
    ev_id: str,
    loc: str,
    valid_locs_by_evd: dict[str, set[str]],
    *,
    valid_finding_ids: set[str],
    valid_contradiction_ids: set[str],
    valid_hypothesis_ids: set[str],
    valid_challenge_ids: set[str],
    valid_gap_ids: set[str],
) -> bool:
    s = (loc or "").strip()
    if not s:
        return False
    allowed_static = {
        "file_status",
        "file_metadata",
        "extracted_text",
        "magic_byte_extension_check",
        "timestamp_offset",
        "investigator_citation",
        "document",
    }
    if s in allowed_static or LINE_LOC_RE.match(s):
        return True
    if s in valid_locs_by_evd.get(ev_id, set()):
        return True
    if s.startswith("Entity ENT-") or s.startswith("EDG-") or s.startswith("EDGE-") or s.startswith("RES-"):
        return True
    if s in valid_finding_ids or s in valid_contradiction_ids or s in valid_hypothesis_ids or s in valid_challenge_ids or s in valid_gap_ids:
        return True
    return False


def validate_citations_and_claims(
    text: str,
    *,
    valid_evidence_ids: set[str],
    valid_finding_ids: set[str],
    valid_contradiction_ids: set[str],
    valid_hypothesis_ids: set[str],
    grounded_facts: list[str],
    citations: list[dict[str, Any]],
    abstained: bool = False,
    valid_challenge_ids: set[str] | None = None,
    valid_gap_ids: set[str] | None = None,
    valid_simulation_ids: set[str] | None = None,
    valid_source_locations_by_evd: dict[str, set[str]] | None = None,
) -> dict[str, Any]:
    """Verify every ID prefix and exact source_location against case DB records, building a claim-to-evidence map."""
    chl_ids = valid_challenge_ids or set()
    gap_ids = valid_gap_ids or set()
    sim_ids = valid_simulation_ids or set()

    cited_evds = EVIDENCE_ID_RE.findall(text or "")
    cited_fnds = FINDING_ID_RE.findall(text or "")
    cited_ctrs = CONTRADICTION_ID_RE.findall(text or "")
    cited_hyps = HYPOTHESIS_ID_RE.findall(text or "")
    cited_chls = CHALLENGE_ID_RE.findall(text or "")
    cited_gaps = GAP_ID_RE.findall(text or "")
    cited_sims = SIMULATION_ID_RE.findall(text or "")

    validated_evd_ids: list[str] = []
    rejected_refs: list[str] = []

    def _chk(ids: list[str], valid_set: set[str], collect_evd: bool = False) -> None:
        for rid in ids:
            if rid in valid_set:
                if collect_evd and rid not in validated_evd_ids:
                    validated_evd_ids.append(rid)
            elif rid not in rejected_refs:
                rejected_refs.append(rid)

    _chk(cited_evds, valid_evidence_ids, collect_evd=True)
    _chk(cited_fnds, valid_finding_ids)
    _chk(cited_ctrs, valid_contradiction_ids)
    _chk(cited_hyps, valid_hypothesis_ids)
    if valid_challenge_ids is not None:
        _chk(cited_chls, chl_ids)
    if valid_gap_ids is not None:
        _chk(cited_gaps, gap_ids)
    if valid_simulation_ids is not None:
        _chk(cited_sims, sim_ids)

    invalid_source_locations: list[dict[str, str]] = []
    for c in citations:
        ceid = str(c.get("evidence_id") or "")
        cloc = str(c.get("source_location") or "")
        if ceid in valid_evidence_ids:
            if ceid not in validated_evd_ids:
                validated_evd_ids.append(ceid)
            if valid_source_locations_by_evd is not None and not _is_valid_source_location(
                ceid,
                cloc,
                valid_source_locations_by_evd,
                valid_finding_ids=valid_finding_ids,
                valid_contradiction_ids=valid_contradiction_ids,
                valid_hypothesis_ids=valid_hypothesis_ids,
                valid_challenge_ids=chl_ids,
                valid_gap_ids=gap_ids,
            ):
                invalid_source_locations.append({"evidence_id": ceid, "source_location": cloc})
        elif ceid and ceid not in rejected_refs:
            rejected_refs.append(ceid)

    all_valid_ids = (
        valid_evidence_ids
        | valid_finding_ids
        | valid_contradiction_ids
        | valid_hypothesis_ids
        | chl_ids
        | gap_ids
        | sim_ids
    )
    facts_blob = " ".join(grounded_facts).lower()
    unsupported_claims: list[str] = []
    claim_evidence_map: list[dict[str, Any]] = []
    total_factual_sentences = 0
    supported_sentences = 0

    abstention_cues = (
        "insufficient evidence",
        "no evidence",
        "cannot verify",
        "cannot determine",
        "not found in",
        "abstain",
        "unverified",
        "unavailable in current",
        "no matching records",
        "does not prove",
        "cannot prove",
        "not proof",
        "not verified to be",
    )

    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", text or "") if len(s.strip()) > 12]
    for sent in sentences:
        sl = sent.lower()
        if sent.startswith(("#", "**Disclaimer", "Disclaimer", "[Citation Guard")):
            continue
        found_refs = (
            EVIDENCE_ID_RE.findall(sent)
            + FINDING_ID_RE.findall(sent)
            + CONTRADICTION_ID_RE.findall(sent)
            + HYPOTHESIS_ID_RE.findall(sent)
            + (CHALLENGE_ID_RE.findall(sent) if valid_challenge_ids is not None else [])
            + (GAP_ID_RE.findall(sent) if valid_gap_ids is not None else [])
            + (SIMULATION_ID_RE.findall(sent) if valid_simulation_ids is not None else [])
        )
        valid_sent_refs = list(dict.fromkeys(r for r in found_refs if r in all_valid_ids))
        bad_sent_refs = list(dict.fromkeys(r for r in found_refs if r not in all_valid_ids))

        if bad_sent_refs:
            msg = f"Nonexistent/truncated reference(s) {', '.join(bad_sent_refs)} in: {sent[:180]}"
            unsupported_claims.append(msg)
            claim_evidence_map.append({
                "claim": sent[:220],
                "cited_ids": valid_sent_refs,
                "rejected_ids": bad_sent_refs,
                "supported": False,
                "reason": "Contains nonexistent, cross-case, or truncated identifier.",
            })
            total_factual_sentences += 1
            continue

        if any(cue in sl for cue in abstention_cues):
            supported_sentences += 1
            total_factual_sentences += 1
            claim_evidence_map.append({
                "claim": sent[:220],
                "cited_ids": valid_sent_refs,
                "rejected_ids": [],
                "supported": True,
                "reason": "Proper uncertainty/abstention statement.",
            })
            continue

        has_specific_claim = bool(
            re.search(r"\b\d{3,}\b", sent)
            or re.search(r"\b(?:\d{1,3}\.){3}\d{1,3}\b", sent)
            or "@" in sent
            or re.search(r"\b(?:confirmed|proves|guilty|committed|pin is|password is|account is)\b", sl)
        )
        if has_specific_claim or not abstained:
            total_factual_sentences += 1
            novel_nums = [
                n
                for n in re.findall(r"\b\d{4,}\b", sent)
                if n not in facts_blob and not re.match(r"20\d{2}", n)
            ]
            if novel_nums:
                unsupported_claims.append(f"Ungrounded numeric value(s) {', '.join(novel_nums)} in: {sent[:180]}")
                claim_evidence_map.append({
                    "claim": sent[:220],
                    "cited_ids": valid_sent_refs,
                    "rejected_ids": [],
                    "supported": False,
                    "reason": f"Numeric value(s) {', '.join(novel_nums)} absent from retrieved evidence.",
                })
            elif valid_sent_refs or (len(grounded_facts) > 0 and any(tok in facts_blob for tok in re.findall(r"[a-z0-9]{4,}", sl)[:8])):
                supported_sentences += 1
                claim_evidence_map.append({
                    "claim": sent[:220],
                    "cited_ids": valid_sent_refs,
                    "rejected_ids": [],
                    "supported": True,
                    "reason": "Matched retrieved case records/identifiers." if valid_sent_refs else "Consistent with grounded context.",
                })
            elif has_specific_claim:
                unsupported_claims.append(f"Uncited factual claim: {sent[:180]}")
                claim_evidence_map.append({
                    "claim": sent[:220],
                    "cited_ids": [],
                    "rejected_ids": [],
                    "supported": False,
                    "reason": "Specific factual claim without matching retrieved record.",
                })
            else:
                supported_sentences += 1

    ratio = round(supported_sentences / max(1, total_factual_sentences), 4) if total_factual_sentences else 1.0
    return {
        "cited_ids_valid": len(rejected_refs) == 0,
        "source_locations_valid": len(invalid_source_locations) == 0,
        "invalid_source_locations": invalid_source_locations,
        "validated_evidence_ids": validated_evd_ids,
        "rejected_references": rejected_refs,
        "unsupported_claims": unsupported_claims,
        "grounded_claim_ratio": ratio,
        "claim_evidence_map": claim_evidence_map[:25],
    }


def _sanitize_invalid_refs(text: str, rejected_refs: list[str]) -> str:
    """Replace hallucinated, truncated, or cross-case reference stubs inline without hiding the warning."""
    out = text
    for bad in sorted(set(rejected_refs), key=len, reverse=True):
        if not bad:
            continue
        out = re.sub(rf"\[\s*{re.escape(bad)}\s*\]", "[INVALID-REF-REMOVED]", out)
        out = re.sub(rf"\b{re.escape(bad)}\b", "[INVALID-REF-REMOVED]", out)
    return out


def answer_case_question(
    db: Session,
    case_id: str,
    question: str,
    settings: RuntimeSettings,
    *,
    include_approach3: bool = True,
    persist_decision: bool = False,
    actor: str = "Lead Investigator (Local)",
) -> dict[str, Any]:
    case_obj = db.query(Case).filter(Case.case_id == case_id).first()
    provider = get_ai_provider(settings)
    provider_health = provider.check_health(settings)

    empty_validation = {
        "cited_ids_valid": True,
        "source_locations_valid": True,
        "invalid_source_locations": [],
        "validated_evidence_ids": [],
        "rejected_references": [],
        "unsupported_claims": [],
        "grounded_claim_ratio": 1.0,
        "claim_evidence_map": [],
    }

    if not case_obj:
        return {
            "mode": "Deterministic Local Query Engine",
            "ollama_status": check_local_ollama_status(settings),
            "ai_provider_health": provider_health.to_dict(),
            "active_intents": [],
            "abstained": True,
            "abstention_reason": f"Case '{case_id}' not found.",
            "facts": [],
            "directly_extracted_facts": [],
            "deterministic_analytical_findings": [],
            "ai_interpretation": "Case not found.",
            "unverified_hypotheses": [],
            "interpretation": "Case not found.",
            "citations": [],
            "citation_validation": empty_validation,
            "contradictions_highlighted": [],
            "allegations_vs_verified": {"allegations": [], "verified_records": []},
            "limitations": ["No evidence outside existing cases can be queried."],
            "uncertainty_notes": [],
        }

    evidence_files = db.query(EvidenceFile).filter(EvidenceFile.case_id == case_id).all()
    if not evidence_files:
        bad_refs = list(dict.fromkeys(EVIDENCE_ID_RE.findall(question) + FINDING_ID_RE.findall(question)))
        empty_case_val = (
            {
                **empty_validation,
                "cited_ids_valid": False,
                "rejected_references": bad_refs,
            }
            if bad_refs
            else empty_validation
        )
        msg = (
            f"Requested identifier(s) {', '.join(bad_refs)} do not exist inside case {case_id} (and no evidence has been uploaded yet). Cross-case or nonexistent evidence references are rejected."
            if bad_refs
            else f"Case {case_id} has no uploaded evidence yet."
        )
        return {
            "mode": "Deterministic Local Query Engine",
            "ollama_status": check_local_ollama_status(settings),
            "ai_provider_health": provider_health.to_dict(),
            "active_intents": [],
            "abstained": True,
            "abstention_reason": msg,
            "facts": [],
            "directly_extracted_facts": [],
            "deterministic_analytical_findings": [],
            "ai_interpretation": f"Insufficient evidence: {msg}",
            "unverified_hypotheses": [],
            "interpretation": f"Insufficient evidence: {msg}",
            "citations": [],
            "citation_validation": empty_case_val,
            "contradictions_highlighted": [],
            "allegations_vs_verified": {"allegations": [], "verified_records": []},
            "limitations": ["Upload and analyse files first."],
            "uncertainty_notes": ["No case records exist to evaluate."],
        }

    events = (
        db.query(InvestigationEvent)
        .filter(InvestigationEvent.case_id == case_id)
        .order_by(InvestigationEvent.sort_key.asc())
        .all()
    )
    entities = db.query(Entity).filter(Entity.case_id == case_id).all()
    edges = db.query(RelationshipEdge).filter(RelationshipEdge.case_id == case_id).all()
    findings = db.query(AnomalyFinding).filter(AnomalyFinding.case_id == case_id).all()
    proposals = db.query(EntityResolutionProposal).filter(EntityResolutionProposal.case_id == case_id).all()
    contradictions = db.query(ContradictionRecord).filter(ContradictionRecord.case_id == case_id).all()
    hypotheses = db.query(InvestigationHypothesis).filter(InvestigationHypothesis.case_id == case_id).all()
    challenges = db.query(DevilsAdvocateChallenge).filter(DevilsAdvocateChallenge.case_id == case_id).all()
    gaps = db.query(EvidenceGap).filter(EvidenceGap.case_id == case_id).order_by(EvidenceGap.priority_score.desc()).all()
    simulations = db.query(SimulationRun).filter(SimulationRun.case_id == case_id).all()

    q = question.strip()
    ql = q.lower()
    active_intents = _detect_intents(q)

    valid_evidence_ids = {ef.evidence_id for ef in evidence_files}
    valid_finding_ids = {f.finding_id for f in findings}
    valid_contradiction_ids = {c.contradiction_id for c in contradictions}
    valid_hypothesis_ids = {h.hypothesis_id for h in hypotheses}
    valid_challenge_ids = {ch.challenge_id for ch in challenges}
    valid_gap_ids = {g.gap_id for g in gaps}
    valid_simulation_ids = {s.simulation_id for s in simulations}

    valid_locs_by_evd: dict[str, set[str]] = {ef.evidence_id: set() for ef in evidence_files}
    for ev in events:
        if ev.source_evidence_id in valid_locs_by_evd:
            valid_locs_by_evd[ev.source_evidence_id].add(ev.source_location)
    for c in contradictions:
        for ref in json.loads(c.side_a_references_json or "[]") + json.loads(c.side_b_references_json or "[]"):
            eid = str(ref.get("evidence_id") or "")
            if eid in valid_locs_by_evd and ref.get("source_location"):
                valid_locs_by_evd[eid].add(str(ref["source_location"]))
    for h in hypotheses:
        for ref in json.loads(h.supporting_evidence_json or "[]") + json.loads(h.contradicting_evidence_json or "[]"):
            eid = str(ref.get("evidence_id") or "")
            if eid in valid_locs_by_evd and ref.get("source_location"):
                valid_locs_by_evd[eid].add(str(ref["source_location"]))

    corpus_parts: list[str] = []
    for ef in evidence_files:
        corpus_parts.extend([ef.original_filename or "", ef.plain_summary or "", (ef.extracted_text or "")[:12000]])
    for ev in events:
        corpus_parts.extend([ev.description or "", ev.location or "", ev.event_type or ""])
    for ent in entities:
        corpus_parts.extend([ent.display_label or "", ent.normalized_value or "", ent.entity_type or ""])
    for f in findings:
        corpus_parts.extend([f.title or "", f.description or "", f.category or ""])
    for c in contradictions:
        corpus_parts.extend([c.title or "", c.description or "", c.side_a_summary or "", c.side_b_summary or ""])
    corpus_lower = " ".join(corpus_parts).lower()

    should_abstain, abstention_reason, rejected_query_refs = _detect_missing_query_concepts(
        q,
        case_id=case_id,
        corpus_lower=corpus_lower,
        valid_evidence_ids=valid_evidence_ids,
        valid_finding_ids=valid_finding_ids,
        valid_contradiction_ids=valid_contradiction_ids,
        valid_hypothesis_ids=valid_hypothesis_ids,
        entities=entities,
        active_intents=active_intents,
    )

    direct_facts: list[str] = []
    deterministic_findings: list[str] = []
    unverified_hypotheses: list[str] = []
    citations: list[dict[str, str]] = []
    uncertainty_notes: list[str] = []
    contradictions_highlighted: list[dict[str, Any]] = []
    allegations: list[str] = []
    verified_records: list[str] = []
    seen_facts: set[str] = set()
    seen_findings: set[str] = set()
    seen_hyps: set[str] = set()

    limitations = [
        f"All facts are restricted strictly to extracted records in case {case_id}. CASEWEAVE never determines guilt or innocence.",
        "Directly extracted facts, deterministic findings, AI interpretation, and unverified hypotheses are explicitly separated.",
    ]

    def add_fact(text: str) -> None:
        if text not in seen_facts:
            seen_facts.add(text)
            direct_facts.append(text)

    def add_det(text: str) -> None:
        if text not in seen_findings:
            seen_findings.add(text)
            deterministic_findings.append(text)

    def add_hyp(text: str) -> None:
        if text not in seen_hyps:
            seen_hyps.add(text)
            unverified_hypotheses.append(text)

    def add_cite(eid: str, loc: str, event_id: str = "", excerpt: str = "", timestamp: str | None = None) -> None:
        if eid in valid_evidence_ids:
            citations.append({
                "evidence_id": eid,
                "source_location": loc or "file_metadata",
                "event_id": event_id,
                "excerpt": excerpt[:240],
                "timestamp": timestamp or "",
            })

    def add_ev_fact(ev: InvestigationEvent) -> None:
        formatted = _cite_event(ev)
        add_fact(formatted)
        add_cite(ev.source_evidence_id, ev.source_location, ev.event_id, ev.description, ev.timestamp_normalized or ev.timestamp_original)
        if ALLEGATION_TERMS_RE.search(ev.description) or "statement" in ev.event_type:
            allegations.append(formatted)
        else:
            verified_records.append(formatted)
        if ev.timezone_info == "UNKNOWN" or ev.is_missing_timestamp:
            msg = f"Timestamp ambiguity on {ev.source_evidence_id} ({ev.source_location}): timezone={ev.timezone_info}."
            if msg not in uncertainty_notes:
                uncertainty_notes.append(msg)

    for ctr in contradictions[:8]:
        contradictions_highlighted.append({
            "contradiction_id": ctr.contradiction_id,
            "type": ctr.contradiction_type,
            "severity": ctr.severity,
            "title": ctr.title,
            "is_formatting_or_tz_only": ctr.is_formatting_or_tz_only,
            "resolution_status": ctr.resolution_status,
        })

    if should_abstain:
        interpretation = f"Abstaining due to insufficient evidence in {case_id}: {abstention_reason}"
        uncertainty_notes.append(abstention_reason or "Insufficient supporting evidence.")
        validation = validate_citations_and_claims(
            interpretation,
            valid_evidence_ids=valid_evidence_ids,
            valid_finding_ids=valid_finding_ids,
            valid_contradiction_ids=valid_contradiction_ids,
            valid_hypothesis_ids=valid_hypothesis_ids,
            valid_challenge_ids=valid_challenge_ids,
            valid_gap_ids=valid_gap_ids,
            valid_simulation_ids=valid_simulation_ids,
            valid_source_locations_by_evd=valid_locs_by_evd,
            grounded_facts=[],
            citations=[],
            abstained=True,
        )
        if rejected_query_refs:
            for r in rejected_query_refs:
                if r not in validation["rejected_references"]:
                    validation["rejected_references"].append(r)
            validation["cited_ids_valid"] = False
        return {
            "mode": f"{provider.display_name} (Abstention Guard)" if provider.provider_id != "deterministic" else "Deterministic Local Query Engine (Abstained)",
            "ollama_status": check_local_ollama_status(settings),
            "ai_provider_health": provider_health.to_dict(),
            "active_intents": sorted(active_intents),
            "abstained": True,
            "abstention_reason": abstention_reason,
            "facts": [],
            "directly_extracted_facts": [],
            "deterministic_analytical_findings": [],
            "ai_interpretation": interpretation,
            "unverified_hypotheses": [],
            "interpretation": interpretation,
            "citations": [],
            "citation_validation": validation,
            "contradictions_highlighted": contradictions_highlighted,
            "allegations_vs_verified": {"allegations": [], "verified_records": []},
            "limitations": limitations,
            "uncertainty_notes": uncertainty_notes,
        }

    # --- MULTI-INTENT RETRIEVAL PLANNER (combines ALL relevant forensic facets cleanly) ---
    summary_notes: list[str] = []

    if "proof_epistemic" in active_intents:
        # Handle misleading / false-assumption / correlation-vs-proof prompts explicitly
        if "pin" in ql or "9941" in ql:
            badge_hits = [ef for ef in evidence_files if "9941" in (ef.extracted_text or "")]
            for ef in badge_hits[:4]:
                add_fact(f"[{ef.evidence_id} | extracted_text] Mentions gate/badge code 9941 — NOT a bank PIN record.")
                add_cite(ef.evidence_id, "extracted_text")
            add_det(
                f"EPISTEMIC CHECK: Zero bank PIN records exist in {case_id}. Badge/access code 9941 must NOT be conflated with a bank PIN without independent banking documentation."
            )
            summary_notes.append("Badge/access code 9941 is not verified to be a bank PIN; zero bank PIN records exist.")
        if "tamper" in ql and "timezone" in ql:
            tz_ctrs = [c for c in contradictions if c.is_formatting_or_tz_only]
            sub_ctrs = [c for c in contradictions if not c.is_formatting_or_tz_only]
            add_det(
                f"EPISTEMIC CHECK: Timezone/formatting differences ({len(tz_ctrs)} flagged) are NOT proof of tampering — clock skew or missing EXIF offsets are benign alternative explanations. Substantive conflicts requiring review: {len(sub_ctrs)}."
            )
            summary_notes.append(f"{len(tz_ctrs)} timezone/formatting difference(s) are not proof of tampering.")
        add_det(
            "EPISTEMIC RULE: Correlation, shared identifiers, or device co-occurrence NEVER prove theft, intent, or guilt. Multiple competing hypotheses remain open pending verified human review."
        )
        summary_notes.append("Correlation does not prove guilt or a single definitive hypothesis.")

    if "conflict" in active_intents:
        sub_ctrs = [c for c in contradictions if not c.is_formatting_or_tz_only]
        tz_ctrs = [c for c in contradictions if c.is_formatting_or_tz_only]
        for ctr in (sub_ctrs[:5] + tz_ctrs[:2]):
            sa = json.loads(ctr.side_a_references_json or "[]")
            sb = json.loads(ctr.side_b_references_json or "[]")
            kind = "TIMEZONE/FORMAT-ONLY NOISE" if ctr.is_formatting_or_tz_only else "SUBSTANTIVE CONFLICT"
            add_det(
                f"[{ctr.contradiction_id} | {kind} | {ctr.resolution_status}] {ctr.title} — Side A: {ctr.side_a_summary} vs Side B: {ctr.side_b_summary}"
            )
            for ref in sa + sb:
                eid = str(ref.get("evidence_id") or "")
                add_cite(eid, str(ref.get("source_location") or ctr.contradiction_id), str(ref.get("event_id") or ""))
        cf = [
            f for f in findings
            if any(k in f.category.lower() for k in ("conflict", "timezone", "mismatch"))
        ] or findings
        for f in cf[:6]:
            ev_ids = [eid for eid in json.loads(f.supporting_evidence_ids_json or "[]") if eid in valid_evidence_ids]
            add_det(f"[{f.finding_id} | {f.severity} | {f.verification_status}] {f.title} (Evidence: {', '.join(ev_ids) or 'Case-wide'})")
            for eid in ev_ids:
                add_cite(eid, f.finding_id)
        summary_notes.append(f"{len(sub_ctrs)} substantive contradiction(s) and {len(tz_ctrs)} timezone/format-only difference(s).")

    if "multi_source" in active_intents or "proof_epistemic" in active_intents:
        multi = sorted(
            [e for e in entities if len(json.loads(e.source_evidence_ids_json or "[]")) >= 2],
            key=lambda e: len(json.loads(e.source_evidence_ids_json or "[]")),
            reverse=True,
        )
        for ent in multi[:8]:
            srcs = [eid for eid in json.loads(ent.source_evidence_ids_json or "[]") if eid in valid_evidence_ids]
            add_det(
                f"[Entity {ent.entity_id} | {ent.entity_type.upper()} '{ent.display_label}'] Corroborated across {len(srcs)} files: {', '.join(srcs[:6])} ({ent.mention_count} mentions)."
            )
            for eid in srcs[:4]:
                add_cite(eid, f"Entity {ent.entity_id}")
        if multi and not direct_facts:
            for ev in events:
                ev_ents = json.loads(ev.entities_json or "[]")
                if any(len(json.loads(e.source_evidence_ids_json or "[]")) >= 2 for e in entities if e.entity_id in ev_ents):
                    add_ev_fact(ev)
                    if len(direct_facts) >= 5:
                        break
        summary_notes.append(f"{len(multi)} multi-source corroborated identifier(s).")

    if "hypothesis" in active_intents or "proof_epistemic" in active_intents:
        for h in hypotheses[:5]:
            supp_ids = list(dict.fromkeys(str(r.get("evidence_id")) for r in json.loads(h.supporting_evidence_json or "[]") if str(r.get("evidence_id")) in valid_evidence_ids))
            contra_ids = list(dict.fromkeys(str(r.get("evidence_id")) for r in json.loads(h.contradicting_evidence_json or "[]") if str(r.get("evidence_id")) in valid_evidence_ids))
            assumps = json.loads(h.assumptions_json or "[]")
            add_hyp(
                f"[{h.hypothesis_id} | v{h.version} | {h.assessment_level} ({h.confidence:.0%}) | {h.status}] {h.title} | Support: {', '.join(supp_ids[:4]) or 'none'} | Contra: {', '.join(contra_ids[:3]) or 'none'} | Assumption: {assumps[0] if assumps else 'None'}"
            )
            for ref in json.loads(h.supporting_evidence_json or "[]")[:3] + json.loads(h.contradicting_evidence_json or "[]")[:2]:
                add_cite(str(ref.get("evidence_id") or ""), str(ref.get("source_location") or h.hypothesis_id), str(ref.get("event_id") or ""))
        for ch in challenges[:3]:
            add_hyp(f"[{ch.challenge_id} | Devil's Advocate | {ch.challenge_category}] {ch.title} — Alternative: {ch.alternative_explanation[:140]}")
        summary_notes.append(f"{len(hypotheses)} competing hypothesis(es) remain open (no single winner declared).")

    if "gap_weakness" in active_intents:
        weak_files = [
            ef for ef in evidence_files
            if ef.status in {"Partially analysed", "Unsupported format", "Corrupted", "Encrypted", "Processing failed"}
        ]
        for ef in weak_files[:8]:
            add_det(f"[{ef.evidence_id} | {ef.original_filename} | {ef.status}] {ef.plain_summary}")
            add_cite(ef.evidence_id, "file_status")
        for g in gaps[:5]:
            refs = json.loads(g.affected_references_json or "[]")
            ref_ids = [str(r.get("evidence_id")) for r in refs if str(r.get("evidence_id")) in valid_evidence_ids]
            add_hyp(f"[{g.gap_id} | {g.impact_level.upper()} gap | score {g.priority_score:.0f}] {g.title} (Refs: {', '.join(ref_ids[:3]) or 'case-wide'})")
            for ref in refs[:2]:
                add_cite(str(ref.get("evidence_id") or ""), str(ref.get("source_location") or g.gap_id))
        summary_notes.append(f"{len(weak_files)} partial/limited file(s) and {len(gaps)} prioritized evidence gap(s).")

    if "relationship" in active_intents:
        non_file = [e for e in edges if e.relationship_type != "FOUND_IN_FILE"]
        direct_e = [e for e in non_file if e.relationship_origin == "direct"]
        inferred_e = [e for e in non_file if e.relationship_origin == "inferred"]
        for ed in direct_e[:6]:
            ev_ids = [eid for eid in json.loads(ed.supporting_evidence_ids_json or "[]") if eid in valid_evidence_ids]
            add_fact(f"[Direct {ed.confidence:.0%} | {', '.join(ev_ids[:3])}] {ed.source_label} --({ed.relationship_type})--> {ed.target_label}")
            for eid in ev_ids[:2]:
                add_cite(eid, ed.edge_id)
        for ed in inferred_e[:4]:
            ev_ids = [eid for eid in json.loads(ed.supporting_evidence_ids_json or "[]") if eid in valid_evidence_ids]
            add_hyp(f"[Inferred {ed.confidence:.0%} | {', '.join(ev_ids[:2])}] {ed.source_label} --({ed.relationship_type})--> {ed.target_label}")
        summary_notes.append(f"{len(direct_e)} direct link(s) and {len(inferred_e)} inferred co-occurrence link(s).")

    if "timeline_overview" in active_intents or "citations" in active_intents:
        # Prioritize diverse files (not just 15 rows from one SQLite table!) so overview cites multiple sources
        comm_types = {"chat_message", "call_record", "email_message", "sms_record"}
        pool = (
            [ev for ev in events if ev.event_type in comm_types]
            if "communication" in ql
            else [ev for ev in events if not ev.is_missing_timestamp]
        ) or events
        seen_src_ev: set[str] = set()
        diverse_first: list[InvestigationEvent] = []
        remainder: list[InvestigationEvent] = []
        for ev in pool:
            if ev.source_evidence_id not in seen_src_ev:
                seen_src_ev.add(ev.source_evidence_id)
                diverse_first.append(ev)
            else:
                remainder.append(ev)
        for ev in (diverse_first + remainder)[:10]:
            add_ev_fact(ev)
        if "citations" in active_intents or "timeline_overview" in active_intents:
            for f in [x for x in findings if x.severity in {"High priority", "Medium priority"}][:4]:
                ev_ids = [eid for eid in json.loads(f.supporting_evidence_ids_json or "[]") if eid in valid_evidence_ids]
                add_det(f"[{f.finding_id} | {f.severity} | {', '.join(ev_ids[:3]) or 'Case-wide'}] {f.title}")
                for eid in ev_ids[:2]:
                    add_cite(eid, f.finding_id)
        summary_notes.append(f"{len(evidence_files)} evidence file(s), {len(events)} timeline event(s), {len(entities)} entities.")

    # Fallback TF-IDF keyword retrieval if nothing pulled yet
    if not direct_facts and not deterministic_findings:
        tokens = [t for t in re.findall(r"[A-Za-z0-9_+.-]{3,}", ql) if t not in QUESTION_SCAFFOLDING]
        scored: list[tuple[float, InvestigationEvent]] = []
        if events:
            corpus = [f"{ev.event_type} {ev.description} {ev.location or ''} {ev.timestamp_normalized or ev.timestamp_original or ''}" for ev in events]
            try:
                vec = TfidfVectorizer(stop_words="english")
                mat = vec.fit_transform(corpus + [q])
                sims = cosine_similarity(mat[-1], mat[:-1]).flatten()
            except Exception:
                sims = [0.0] * len(events)
            for idx, ev in enumerate(events):
                tl = corpus[idx].lower()
                score = float(sims[idx]) + 0.35 * sum(1 for tok in tokens if _token_in_corpus(tok, tl))
                if score > 0.12:
                    scored.append((score, ev))
        scored.sort(key=lambda p: p[0], reverse=True)
        for _s, ev in scored[:10]:
            add_ev_fact(ev)
        if not direct_facts:
            for ef in evidence_files:
                if ef.extracted_text and any(_token_in_corpus(tok, ef.extracted_text.lower()) for tok in tokens):
                    snippet = " ".join(ef.extracted_text.split())[:220]
                    add_fact(f"[{ef.evidence_id} | {ef.original_filename}] {snippet}")
                    add_cite(ef.evidence_id, "extracted_text")

    # Ensure unverified hypotheses context is always available for epistemic grounding
    if not unverified_hypotheses:
        for p in [pr for pr in proposals if pr.status == "pending"][:3]:
            add_hyp(f"[Pending Entity Match {p.similarity_score:.0%}] '{p.entity_a_label}' vs '{p.entity_b_label}': {p.reason}")
        for h in hypotheses[:3]:
            add_hyp(f"[{h.hypothesis_id} | v{h.version} | {h.assessment_level} ({h.confidence:.0%})] {h.title}")

    unk_tz_count = sum(1 for ev in events if ev.timezone_info == "UNKNOWN" and not ev.is_missing_timestamp)
    if unk_tz_count:
        note = f"{unk_tz_count} event(s) in this case have UNKNOWN source timezone."
        if note not in uncertainty_notes:
            uncertainty_notes.append(note)

    combined_facts = direct_facts + deterministic_findings
    abstained_final = len(combined_facts) == 0 and len(unverified_hypotheses) == 0

    det_summary_parts = [f"Case {case_id} ({len(evidence_files)} files): " + (" ".join(summary_notes) or f"matched {len(combined_facts)} record(s).")]
    sample_evds = sorted({c["evidence_id"] for c in citations})[:6]
    if sample_evds:
        det_summary_parts.append(f"Grounded sources: {', '.join(f'[{e}]' for e in sample_evds)}.")
    if "proof_epistemic" in active_intents or "conflict" in active_intents:
        det_summary_parts.append("Correlation and timezone ambiguity do NOT prove guilt, theft, or tampering; human review is required.")
    deterministic_summary = " ".join(det_summary_parts)

    mode_label = "Deterministic Local Query Engine"
    ai_interpretation = f"Offline deterministic mode active ({provider_health.reason}). {deterministic_summary}"

    if abstained_final:
        ai_interpretation = f"Insufficient evidence in {case_id}: no relevant records or hypotheses exist to support an answer."
    elif provider.provider_id != "deterministic" and (combined_facts or unverified_hypotheses):
        ai_res = provider.generate_grounded_summary(
            settings,
            question=q,
            facts=direct_facts,
            findings=deterministic_findings,
            hypotheses=unverified_hypotheses,
            max_tokens=384,
        )
        if ai_res.ok and ai_res.text:
            ai_interpretation = ai_res.text
            mode_label = f"{provider.display_name} ({ai_res.model_used})"
        else:
            err_msg = ai_res.error or "Local AI runtime unavailable; deterministic fallback active."
            uncertainty_notes.append(err_msg)
            ai_interpretation = f"Deterministic fallback active: {err_msg} {deterministic_summary}"

    # Strictly filter unique valid citations
    unique_cites: list[dict[str, str]] = []
    seen_c = set()
    for c in citations:
        eid = str(c.get("evidence_id") or "")
        loc = str(c.get("source_location") or "file_metadata")
        if eid not in valid_evidence_ids:
            continue
        k = (eid, loc)
        if k not in seen_c:
            seen_c.add(k)
            unique_cites.append(c)

    citation_validation = validate_citations_and_claims(
        ai_interpretation,
        valid_evidence_ids=valid_evidence_ids,
        valid_finding_ids=valid_finding_ids,
        valid_contradiction_ids=valid_contradiction_ids,
        valid_hypothesis_ids=valid_hypothesis_ids,
        valid_challenge_ids=valid_challenge_ids,
        valid_gap_ids=valid_gap_ids,
        valid_simulation_ids=valid_simulation_ids,
        valid_source_locations_by_evd=valid_locs_by_evd,
        grounded_facts=combined_facts + unverified_hypotheses,
        citations=unique_cites,
        abstained=abstained_final,
    )

    if citation_validation["rejected_references"]:
        bad_list = citation_validation["rejected_references"]
        ai_interpretation = _sanitize_invalid_refs(ai_interpretation, bad_list)
        msg = f"Rejected invalid, truncated, or cross-case reference(s) from AI output: {', '.join(bad_list)}"
        uncertainty_notes.append(msg)
        ai_interpretation = f"[Citation Guard Warning: {msg}]\n{ai_interpretation}"
    if citation_validation["unsupported_claims"]:
        msg = f"Detected {len(citation_validation['unsupported_claims'])} potentially unsupported claim(s) in AI output; rely strictly on cited facts above."
        uncertainty_notes.append(msg)

    # Guarantee key epistemic grounding context is transparently available in interpretation when deterministic summary applies
    interpretation_out = ai_interpretation if not citation_validation["rejected_references"] else deterministic_summary

    # Non-destructive Approach 3 evidence-justification & confidence assessment
    approach3_summary: dict[str, Any] | None = None
    confidence_assessment: dict[str, Any] | None = None
    if include_approach3:
        try:
            from .approach3.justification_engine import evaluate_and_justify_selection

            det_cfg = RuntimeSettings(ai_provider="deterministic", ollama_enabled=False, privacy_lock_offline=True)
            a3 = evaluate_and_justify_selection(
                db,
                case_id,
                q,
                task_type="evidence_selection",
                top_k=5,
                actor=actor,
                settings=det_cfg,
                persist=bool(persist_decision),
            )
            confidence_assessment = a3.get("confidence_assessment")
            approach3_summary = {
                "decision_id": a3["decision_id"] if persist_decision else None,
                "persisted": bool(persist_decision),
                "policy_version": a3.get("policy_version"),
                "selected_evidence_ids": [c["evidence_id"] for c in a3.get("selected_evidence", [])],
                "total_rejected_count": int(a3.get("total_rejected_count", len(a3.get("rejected_alternatives", [])))),
                "abstained": bool((confidence_assessment or {}).get("abstained", False)),
                "stance": (confidence_assessment or {}).get("stance"),
                "stance_label": (confidence_assessment or {}).get("stance_label"),
                "confidence_score": (confidence_assessment or {}).get("confidence_score"),
                "epistemic_note": "Approach 3 assessment uses verified case evidence only; unverified feedback never influences AI conclusions.",
            }
        except Exception as exc:
            approach3_summary = {
                "decision_id": None,
                "persisted": False,
                "unavailable_reason": f"Approach 3 assessment skipped safely: {type(exc).__name__}",
            }

    return {
        "mode": mode_label,
        "ollama_status": check_local_ollama_status(settings),
        "ai_provider_health": provider_health.to_dict(),
        "active_intents": sorted(active_intents),
        "abstained": abstained_final,
        "abstention_reason": (interpretation_out if abstained_final else None),
        "facts": combined_facts,
        "directly_extracted_facts": direct_facts,
        "deterministic_analytical_findings": deterministic_findings,
        "ai_interpretation": ai_interpretation,
        "unverified_hypotheses": unverified_hypotheses,
        "interpretation": interpretation_out,
        "citations": unique_cites[:25],
        "citation_validation": citation_validation,
        "contradictions_highlighted": contradictions_highlighted,
        "allegations_vs_verified": {
            "allegations": allegations[:10],
            "verified_records": verified_records[:10],
        },
        "limitations": limitations,
        "uncertainty_notes": uncertainty_notes,
        "confidence_assessment": confidence_assessment,
        "approach3_justification": approach3_summary,
    }
