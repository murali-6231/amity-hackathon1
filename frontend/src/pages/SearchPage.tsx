import React, { useEffect, useState } from "react";
import { AlertCircle, Bot, ExternalLink, Scale, Search, ShieldAlert, ShieldCheck } from "lucide-react";
import { api } from "../api";
import { AIInterpretationReviewBar } from "../components/InnovationPrimitives";
import { StatusPill } from "../components/StatusPill";
import type { AssistantQueryResponse, CaseRecord, SearchResponse } from "../types";

interface Props {
  activeCase: CaseRecord;
  onOpenEvidence: (eid: string, sourceLoc?: string) => void;
  onOpenJustification?: () => void;
}

const SAMPLE_QUESTIONS = [
  "What happened in this investigation?",
  "Which people or accounts are connected?",
  "Which events are supported by multiple evidence files?",
  "Are there conflicting timestamps?",
  "Which findings have weak evidence?",
];

export const SearchPage: React.FC<Props> = ({ activeCase, onOpenEvidence, onOpenJustification }) => {
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<SearchResponse | null>(null);
  const [qaAnswer, setQaAnswer] = useState<AssistantQueryResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setQuery("");
    setResults(null);
    setQaAnswer(null);
    setError(null);
  }, [activeCase.case_id]);

  const runSearch = async (textToSearch: string) => {
    const q = textToSearch.trim();
    if (!q) return;
    setLoading(true);
    setError(null);
    try {
      const [sr, qa] = await Promise.all([
        api.searchCase(activeCase.case_id, q),
        q.split(/\s+/).length >= 3 ? api.queryAssistant(activeCase.case_id, q) : Promise.resolve(null),
      ]);
      setResults(sr);
      setQaAnswer(qa);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Search or AI assistant query failed.");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-xl font-bold text-slate-100">Search Across Case Evidence</h1>
        <p className="text-xs text-slate-400">
          Search filenames, extracted document text, chat messages, phone numbers, vehicles, timeline events, and findings in <b className="text-slate-200">{activeCase.case_id}</b> — or ask a plain question.
        </p>
      </div>

      {error && (
        <div className="p-3.5 rounded-xl bg-rose-950/50 border border-rose-500/40 text-xs text-rose-200 flex items-start gap-2">
          <AlertCircle className="w-4 h-4 shrink-0 mt-0.5 text-rose-300" />
          <span>{error}</span>
        </div>
      )}

      <form onSubmit={(e) => { e.preventDefault(); runSearch(query); }} className="bg-[#101929] rounded-2xl border border-[#1f2f47] p-4 flex gap-2.5">
        <div className="relative flex-1">
          <Search className="w-4 h-4 text-slate-400 absolute left-3.5 top-3" />
          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search a phone number, name, vehicle plate, location, or ask 'Are there conflicting timestamps?'..."
            className="w-full pl-10 pr-3 py-2.5 text-sm cw-input-dark"
          />
        </div>
        <button type="submit" disabled={loading || !query.trim()} className="px-5 py-2.5 rounded-xl text-sm font-semibold bg-cyan-600 hover:bg-cyan-500 text-white disabled:opacity-50">
          {loading ? "Searching..." : "Search"}
        </button>
      </form>

      <div className="flex flex-wrap gap-1.5">
        {SAMPLE_QUESTIONS.map((sq) => (
          <button
            key={sq}
            type="button"
            onClick={() => { setQuery(sq); runSearch(sq); }}
            className="px-2.5 py-1 rounded-full bg-[#101929] border border-[#2d415f] hover:border-cyan-500/50 text-[11px] text-slate-300 hover:text-cyan-200"
          >
            {sq}
          </button>
        ))}
      </div>

      {qaAnswer && (
        <div className={`rounded-2xl border p-5 space-y-3 ${qaAnswer.abstained ? "bg-amber-950/25 border-amber-500/35" : "bg-[#101929] border-cyan-500/35"}`}>
          <div className="flex items-center justify-between flex-wrap gap-2">
            <div className="flex items-center gap-2 text-xs font-semibold text-cyan-200">
              <Bot className="w-4 h-4 text-cyan-400" />
              Evidence-Grounded Assistant ({qaAnswer.mode})
            </div>
            <div className="flex flex-wrap items-center gap-1.5">
              {qaAnswer.abstained && (
                <span className="inline-flex items-center gap-1 text-[10px] font-semibold text-amber-200 bg-amber-500/15 px-2.5 py-0.5 rounded-full border border-amber-500/40">
                  <ShieldAlert className="w-3.5 h-3.5" /> ABSTAINED — INSUFFICIENT EVIDENCE
                </span>
              )}
              {qaAnswer.citation_validation && (
                <span
                  className={`inline-flex items-center gap-1 text-[10px] px-2.5 py-0.5 rounded-full border ${
                    qaAnswer.citation_validation.cited_ids_valid && qaAnswer.citation_validation.unsupported_claims.length === 0
                      ? "bg-teal-500/15 text-teal-200 border-teal-500/35"
                      : "bg-rose-500/15 text-rose-200 border-rose-500/35"
                  }`}
                >
                  {qaAnswer.citation_validation.cited_ids_valid && qaAnswer.citation_validation.unsupported_claims.length === 0 ? (
                    <ShieldCheck className="w-3.5 h-3.5" />
                  ) : (
                    <ShieldAlert className="w-3.5 h-3.5" />
                  )}
                  Citations Valid: {String(qaAnswer.citation_validation.cited_ids_valid)} · Locs: {String(qaAnswer.citation_validation.source_locations_valid ?? true)} · Grounded: {(qaAnswer.citation_validation.grounded_claim_ratio * 100).toFixed(0)}%
                </span>
              )}
              {(qaAnswer.active_intents?.length ?? 0) > 0 && (
                <span className="text-[10px] text-violet-200 bg-violet-500/15 px-2 py-0.5 rounded-full border border-violet-500/35">
                  Intents: {qaAnswer.active_intents!.join(", ")}
                </span>
              )}
              <span className="text-[10px] text-cyan-200 bg-[#090f1a] px-2 py-0.5 rounded-full border border-[#2d415f]">
                Strict Local Grounding
              </span>
            </div>
          </div>

          {qaAnswer.abstained && qaAnswer.abstention_reason && (
            <div className="p-3 rounded-lg bg-[#090f1a] border border-amber-500/35 text-xs text-amber-200">
              <b>Abstention Reason:</b> {qaAnswer.abstention_reason}
            </div>
          )}

          <p className="text-sm text-slate-100 font-medium">{qaAnswer.ai_interpretation || qaAnswer.interpretation}</p>

          {qaAnswer.citation_validation && qaAnswer.citation_validation.rejected_references.length > 0 && (
            <div className="p-2.5 rounded-lg bg-rose-950/40 border border-rose-500/35 text-xs text-rose-200">
              <b>Rejected Invalid / Cross-Case References:</b> {qaAnswer.citation_validation.rejected_references.join(", ")}
            </div>
          )}

          {qaAnswer.citation_validation && qaAnswer.citation_validation.unsupported_claims.length > 0 && (
            <div className="p-2.5 rounded-lg bg-amber-950/30 border border-amber-500/35 text-xs text-amber-200 space-y-1">
              <b>Flagged Potentially Unsupported Claims ({qaAnswer.citation_validation.unsupported_claims.length}):</b>
              <ul className="list-disc pl-4 space-y-0.5 text-[11px]">
                {qaAnswer.citation_validation.unsupported_claims.slice(0, 4).map((uc, idx) => <li key={idx}>{uc}</li>)}
              </ul>
            </div>
          )}

          {(qaAnswer.directly_extracted_facts?.length ?? 0) > 0 && (
            <div className="space-y-1">
              <div className="text-[11px] font-semibold uppercase tracking-wider text-teal-300">1. Directly Extracted Facts</div>
              <ul className="space-y-1 text-xs">
                {qaAnswer.directly_extracted_facts!.slice(0, 8).map((f, i) => (
                  <li key={i} className="p-2 rounded-lg bg-[#090f1a] border border-teal-500/30 font-mono text-[11px] text-slate-200">{f}</li>
                ))}
              </ul>
            </div>
          )}

          {(qaAnswer.deterministic_analytical_findings?.length ?? 0) > 0 && (
            <div className="space-y-1">
              <div className="text-[11px] font-semibold uppercase tracking-wider text-blue-300">2. Deterministic Analytical Findings</div>
              <ul className="space-y-1 text-xs">
                {qaAnswer.deterministic_analytical_findings!.slice(0, 6).map((f, i) => (
                  <li key={i} className="p-2 rounded-lg bg-[#090f1a] border border-blue-500/30 font-mono text-[11px] text-slate-200">{f}</li>
                ))}
              </ul>
            </div>
          )}

          {(qaAnswer.unverified_hypotheses?.length ?? 0) > 0 && (
            <div className="space-y-1">
              <div className="text-[11px] font-semibold uppercase tracking-wider text-amber-300">4. Unverified Hypotheses (Review Needed)</div>
              <ul className="space-y-1 text-xs">
                {qaAnswer.unverified_hypotheses!.slice(0, 5).map((h, i) => (
                  <li key={i} className="p-2 rounded-lg bg-amber-950/25 border border-amber-500/30 font-mono text-[11px] text-amber-100">{h}</li>
                ))}
              </ul>
            </div>
          )}

          {(qaAnswer.allegations_vs_verified?.allegations?.length ?? 0) > 0 && (
            <div className="text-[11px] bg-[#090f1a] border border-[#2d415f] rounded-lg p-2.5 text-slate-300">
              <b className="text-slate-100">Unverified Statements / Allegations ({qaAnswer.allegations_vs_verified!.allegations.length}):</b>{" "}
              Separated from objective sensor/system logs — verify independently before drawing conclusions.
            </div>
          )}

          {!(qaAnswer.directly_extracted_facts?.length || qaAnswer.deterministic_analytical_findings?.length) && qaAnswer.facts.length > 0 && (
            <ul className="space-y-1.5 text-xs">
              {qaAnswer.facts.slice(0, 8).map((f, i) => (
                <li key={i} className="p-2.5 rounded-lg bg-[#090f1a] border border-[#1f2f47] font-mono text-[11px] text-slate-200">{f}</li>
              ))}
            </ul>
          )}

          {(qaAnswer.uncertainty_notes?.length ?? 0) > 0 && (
            <div className="text-[11px] text-amber-200 bg-amber-950/25 border border-amber-500/30 rounded-lg p-2.5">
              <b>Uncertainty Notes:</b> {qaAnswer.uncertainty_notes!.join(" · ")}
            </div>
          )}

          {(qaAnswer.limitations?.length ?? 0) > 0 && (
            <div className="text-[11px] text-slate-400">
              <b>Limitations:</b> {qaAnswer.limitations!.join(" ")}
            </div>
          )}

          {qaAnswer.citations.length > 0 && (
            <div className="flex flex-wrap gap-1.5 pt-1">
              {qaAnswer.citations.map((c, idx) => (
                <button
                  key={idx}
                  onClick={() => onOpenEvidence(c.evidence_id, c.source_location)}
                  className="font-mono text-[11px] px-2 py-0.5 rounded bg-cyan-500/15 border border-cyan-500/35 text-cyan-200 hover:bg-cyan-500/25"
                >
                  {c.evidence_id} ({c.source_location})
                </button>
              ))}
            </div>
          )}

          <AIInterpretationReviewBar
            caseId={activeCase.case_id}
            targetId={`assistant:${query.trim().toLowerCase().slice(0, 48).replace(/\s+/g, "_") || "query"}`}
            label="Human Verification of AI Assistant Answer"
          />
          {onOpenJustification && (
            <div className="pt-1 flex justify-end">
              <button
                type="button"
                onClick={onOpenJustification}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-[#162236] hover:bg-[#1e2f4b] border border-[#2d415f] text-cyan-200 text-xs font-semibold"
              >
                <Scale className="w-3.5 h-3.5" />
                Inspect Selection Justification &amp; Submit Feedback
              </button>
            </div>
          )}
        </div>
      )}

      {results && (
        <div className="space-y-4">
          <div className="text-xs font-semibold text-slate-400">
            Found {results.total_hits} keyword match(es) for "{results.query}"
          </div>

          {results.file_hits.length > 0 && (
            <div className="bg-[#101929] rounded-2xl border border-[#1f2f47] p-5 space-y-3">
              <h2 className="text-sm font-semibold text-slate-100">Matching Evidence Files ({results.file_hits.length})</h2>
              {results.file_hits.map((fh) => (
                <div key={fh.evidence_id} className="p-3.5 rounded-xl bg-[#0c1320] border border-[#1f2f47] space-y-2">
                  <div className="flex items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <span className="font-semibold text-sm text-slate-100">{fh.filename}</span>
                      <StatusPill status={fh.status} />
                    </div>
                    <button
                      onClick={() => onOpenEvidence(fh.evidence_id, fh.matches[0] ? `line ${fh.matches[0].line}` : undefined)}
                      className="inline-flex items-center gap-1 text-xs font-medium text-cyan-300 hover:underline"
                    >
                      Open File <ExternalLink className="w-3.5 h-3.5" />
                    </button>
                  </div>
                  {fh.matches.map((m, i) => (
                    <div key={i} className="text-xs font-mono bg-[#090f1a] p-2 rounded border border-[#1f2f47] text-slate-200">
                      <span className="text-cyan-400 mr-2">Line {m.line}:</span>{m.snippet}
                    </div>
                  ))}
                </div>
              ))}
            </div>
          )}

          {results.event_hits.length > 0 && (
            <div className="bg-[#101929] rounded-2xl border border-[#1f2f47] p-5 space-y-2.5">
              <h2 className="text-sm font-semibold text-slate-100">Matching Timeline Events ({results.event_hits.length})</h2>
              {results.event_hits.map((ev) => (
                <div key={ev.event_id} className="p-3 rounded-xl bg-[#0c1320] border border-[#1f2f47] flex items-start justify-between gap-3 text-xs">
                  <div>
                    <div className="font-mono text-cyan-300 font-semibold">{ev.timestamp}</div>
                    <div className="text-slate-200 mt-0.5">{ev.description}</div>
                  </div>
                  <button
                    onClick={() => onOpenEvidence(ev.evidence_id, ev.source_location)}
                    className="shrink-0 font-mono text-[11px] px-2 py-1 rounded bg-[#090f1a] border border-[#2d415f] text-cyan-200 hover:border-cyan-500/50"
                  >
                    {ev.filename} ({ev.source_location})
                  </button>
                </div>
              ))}
            </div>
          )}

          {results.total_hits === 0 && !qaAnswer?.facts.length && (
            <div className="bg-[#101929] rounded-2xl border border-[#1f2f47] p-8 text-center text-sm text-slate-400">
              No records in {activeCase.case_id} matched "{results.query}".
            </div>
          )}
        </div>
      )}
    </div>
  );
};
