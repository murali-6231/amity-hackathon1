import React, { useEffect, useState } from "react";
import { ArrowRight, Bot, Search, ShieldAlert, ShieldCheck, Sparkles } from "lucide-react";
import { api } from "../api";
import {
  AIInterpretationReviewBar,
  EpistemicBadge,
  EvidenceChipList,
  WorkspaceBanners,
  WorkspaceHeader,
} from "../components/InnovationPrimitives";
import { MetricCard } from "../components/MetricCard";
import { ForensicBarChart } from "../components/SvgCharts";
import type { AssistantQueryResponse, CaseRecord, SearchResponse, SectionId } from "../types";

interface Props {
  activeCase: CaseRecord;
  onOpenEvidence: (eid: string, sourceLoc?: string) => void;
  onNavigate: (sec: SectionId) => void;
}

const PRESET_QUESTIONS = [
  "What happened in this investigation based strictly on extracted records?",
  "Are there conflicting timestamps or contradictions across files?",
  "Which findings have weak evidence or open gaps?",
  "Which events are corroborated by multiple independent evidence files?",
  "Who or what devices appear across multiple sources?",
];

export const AIInvestigationPage: React.FC<Props> = ({ activeCase, onOpenEvidence, onNavigate }) => {
  const [question, setQuestion] = useState(PRESET_QUESTIONS[0]);
  const [persistDecision, setPersistDecision] = useState(false);
  const [answer, setAnswer] = useState<AssistantQueryResponse | null>(null);
  const [searchMatches, setSearchMatches] = useState<SearchResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  useEffect(() => {
    setAnswer(null);
    setSearchMatches(null);
    setError(null);
    setSuccess(null);
  }, [activeCase.case_id]);

  const handleSubmit = async (e?: React.FormEvent, overrideQ?: string) => {
    if (e) e.preventDefault();
    const q = (overrideQ ?? question).trim();
    if (!q) return;
    setLoading(true);
    setError(null);
    setSuccess(null);
    try {
      const [qa, sr] = await Promise.all([
        api.queryAssistant(activeCase.case_id, q, persistDecision),
        api.searchCase(activeCase.case_id, q),
      ]);
      setAnswer(qa);
      setSearchMatches(sr);
      if (qa.approach3_justification?.persisted && qa.approach3_justification.decision_id) {
        setSuccess(`Persisted Investigation Tools Evidence Selection Decision ${qa.approach3_justification.decision_id}.`);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Local AI investigation query failed.");
    } finally {
      setLoading(false);
    }
  };

  const conf = answer?.confidence_assessment;
  const a3 = answer?.approach3_justification;
  const validCitations = answer?.citations || [];

  return (
    <div className="space-y-5">
      <WorkspaceHeader
        activeCase={activeCase}
        title="AI Investigation"
        subtitle="Evidence-grounded offline reasoning with citation verification, 4-tier epistemic separation, confidence calibration, and honest abstention. Unverified feedback never influences AI outputs."
        rightSlot={
          <button
            type="button"
            onClick={() => onNavigate("justification")}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg text-xs font-semibold bg-cyan-600 hover:bg-cyan-500 text-white"
          >
            Evidence Justification
            <ArrowRight className="w-3.5 h-3.5" />
          </button>
        }
      />

      <WorkspaceBanners error={error} success={success} onDismissError={() => setError(null)} onDismissSuccess={() => setSuccess(null)} />

      <form onSubmit={(e) => void handleSubmit(e)} className="cw-panel p-4 space-y-3">
        <div className="flex flex-wrap gap-2.5">
          <div className="relative flex-1 min-w-[260px]">
            <Search className="w-4 h-4 text-slate-500 absolute left-3 top-2.5" />
            <input
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
              placeholder="Ask a grounded forensic question about evidence in this case..."
              className="w-full pl-9 pr-3 py-2 text-xs cw-input-dark"
            />
          </div>
          <button
            type="submit"
            disabled={loading || !question.trim()}
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg text-xs font-semibold bg-cyan-600 hover:bg-cyan-500 text-white disabled:opacity-50"
          >
            <Bot className="w-3.5 h-3.5" />
            {loading ? "Analysing locally..." : "Investigate"}
          </button>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2 text-[11px]">
          <div className="flex flex-wrap gap-1.5">
            {PRESET_QUESTIONS.map((pq) => (
              <button
                key={pq}
                type="button"
                onClick={() => {
                  setQuestion(pq);
                  void handleSubmit(undefined, pq);
                }}
                className="px-2.5 py-1 rounded-full bg-[#0c1320] border border-[#1f2f47] hover:border-cyan-500/40 text-slate-300 hover:text-cyan-200 transition"
              >
                {pq}
              </button>
            ))}
          </div>
          <label className="inline-flex items-center gap-2 text-slate-300 cursor-pointer shrink-0">
            <input type="checkbox" checked={persistDecision} onChange={(e) => setPersistDecision(e.target.checked)} />
            Persist linked Justification Decision
          </label>
        </div>
      </form>

      {!answer && !loading && (
        <div className="cw-panel border-dashed border-[#2d415f] p-10 text-center space-y-2">
          <Sparkles className="w-7 h-7 text-cyan-400 mx-auto" />
          <div className="text-sm font-semibold text-slate-100">Ready for Evidence-Grounded Investigation</div>
          <p className="text-xs text-slate-400 max-w-xl mx-auto">
            Submit a structured inquiry above to inspect cited facts, deterministic findings, AI synthesis, calibrated confidence factors, and abstention status strictly within <b>{activeCase.case_id}</b>.
          </p>
        </div>
      )}

      {answer && (
        <>
          {/* Summary KPIs */}
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
            <MetricCard
              label="Calibrated Confidence"
              value={conf ? `${(conf.confidence_score * 100).toFixed(1)}%` : null}
              emptyLabel="Unavailable"
              subtitle={conf?.stance_label || (answer.abstained ? "Abstained" : "Assessed")}
              accent={answer.abstained || conf?.abstained ? "rose" : (conf?.confidence_score ?? 0) >= 0.68 ? "teal" : "amber"}
            />
            <MetricCard
              label="Citation Validity"
              value={answer.citation_validation ? (answer.citation_validation.cited_ids_valid ? "VALID" : "SANITIZED") : null}
              emptyLabel="Unavailable"
              subtitle={answer.citation_validation ? `Grounded ratio ${(answer.citation_validation.grounded_claim_ratio * 100).toFixed(0)}%` : "Not assessed"}
              accent={answer.citation_validation?.cited_ids_valid ? "teal" : answer.citation_validation ? "rose" : "neutral"}
              icon={answer.citation_validation?.cited_ids_valid ? ShieldCheck : ShieldAlert}
            />
            <MetricCard
              label="Selected / Rejected (A3)"
              value={a3 ? `${a3.selected_evidence_ids?.length ?? 0} / ${a3.total_rejected_count ?? 0}` : null}
              emptyLabel="Unavailable"
              subtitle={a3?.policy_version || "Deterministic"}
              accent="cyan"
            />
            <MetricCard
              label="Abstention Status"
              value={answer.abstained || conf?.abstained ? "ABSTAINED" : "ANSWERED"}
              subtitle={answer.mode}
              accent={answer.abstained || conf?.abstained ? "amber" : "blue"}
            />
          </div>

          {(answer.abstained || conf?.abstained) && (
            <div className="p-4 rounded-xl bg-amber-500/10 border border-amber-500/35 text-xs text-amber-100 flex items-start gap-2.5">
              <ShieldAlert className="w-4 h-4 text-amber-300 shrink-0 mt-0.5" />
              <div className="space-y-1">
                <div className="font-semibold">Evidence-Based Abstention Active</div>
                <p className="text-amber-200/90">
                  {answer.abstention_reason || conf?.stance_label || "Insufficient evidence supports a reliable conclusion."}
                </p>
              </div>
            </div>
          )}

          {/* Main AI Interpretation + Confidence Factors */}
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
            <div className="lg:col-span-2 cw-panel p-5 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <EpistemicBadge value="AI_INTERPRETATION" />
                  <span className="text-[11px] font-mono text-slate-400">{answer.mode}</span>
                </div>
                {a3?.decision_id && (
                  <span className="font-mono text-[11px] px-2 py-0.5 rounded bg-cyan-500/15 border border-cyan-500/35 text-cyan-200">
                    Decision: {a3.decision_id}
                  </span>
                )}
              </div>
              <div className="p-4 rounded-xl bg-[#090f1a] border border-[#1f2f47] text-xs text-slate-200 whitespace-pre-wrap leading-relaxed">
                {answer.ai_interpretation}
              </div>
              {validCitations.length > 0 && (
                <div className="flex flex-wrap items-center gap-2 text-xs">
                  <span className="text-slate-400">Verified Sources:</span>
                  <EvidenceChipList
                    ids={Array.from(new Set(validCitations.map((c) => c.evidence_id)))}
                    onOpenEvidence={(eid) => onOpenEvidence(eid)}
                  />
                </div>
              )}
              {a3?.epistemic_note && (
                <div className="text-[11px] text-slate-400 border-t border-[#1f2f47] pt-2">{a3.epistemic_note}</div>
              )}
              <AIInterpretationReviewBar caseId={activeCase.case_id} targetId={`assistant:${question.slice(0, 48)}`} />
            </div>

            <div className="cw-panel p-4 space-y-3">
              <div className="text-xs font-semibold text-slate-100">Confidence Factor Breakdown</div>
              <ForensicBarChart
                data={Object.entries(conf?.factors || {}).map(([k, v]) => ({
                  label: k.replace(/_/g, " "),
                  value: Math.round(v * 100),
                  color: k.includes("penalty") ? "#fb7185" : "#22d3ee",
                }))}
                unit="%"
                emptyMessage="No confidence factor breakdown available."
              />
              {conf?.uncertainty_reasons && conf.uncertainty_reasons.length > 0 && (
                <div className="p-3 rounded-lg bg-[#090f1a] border border-amber-500/30 text-[11px] text-amber-200 space-y-1">
                  <div className="font-semibold">Uncertainty Notes</div>
                  <ul className="list-disc pl-4 space-y-0.5">
                    {conf.uncertainty_reasons.map((r, i) => (
                      <li key={i}>{r}</li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
          </div>

          {/* 4-Tier Epistemic Separation */}
          <div className="grid grid-cols-1 md:grid-cols-3 gap-3 text-xs">
            <div className="cw-panel p-4 space-y-2">
              <EpistemicBadge value="EXTRACTED_FACT" />
              <ul className="space-y-1.5 text-[11px] text-slate-300 max-h-56 overflow-y-auto">
                {(answer.directly_extracted_facts || []).slice(0, 8).map((f, i) => (
                  <li key={i} className="p-2 rounded bg-[#090f1a] border border-[#1f2f47]">{f}</li>
                ))}
                {!(answer.directly_extracted_facts || []).length && <li className="text-slate-500">None directly matched.</li>}
              </ul>
            </div>

            <div className="cw-panel p-4 space-y-2">
              <EpistemicBadge value="DETERMINISTIC_FINDING" />
              <ul className="space-y-1.5 text-[11px] text-slate-300 max-h-56 overflow-y-auto">
                {(answer.deterministic_analytical_findings || []).slice(0, 8).map((f, i) => (
                  <li key={i} className="p-2 rounded bg-[#090f1a] border border-[#1f2f47]">{f}</li>
                ))}
                {!(answer.deterministic_analytical_findings || []).length && <li className="text-slate-500">No linked anomalies.</li>}
              </ul>
            </div>

            <div className="cw-panel p-4 space-y-2">
              <EpistemicBadge value="UNVERIFIED_HYPOTHESIS" />
              <ul className="space-y-1.5 text-[11px] text-slate-300 max-h-56 overflow-y-auto">
                {(answer.unverified_hypotheses || []).slice(0, 8).map((h, i) => (
                  <li key={i} className="p-2 rounded bg-[#090f1a] border border-[#1f2f47]">{h}</li>
                ))}
                {!(answer.unverified_hypotheses || []).length && <li className="text-slate-500">None linked.</li>}
              </ul>
            </div>
          </div>

          {searchMatches && searchMatches.file_hits.length > 0 && (
            <div className="cw-panel p-4 space-y-2.5 text-xs">
              <div className="font-semibold text-slate-200">Keyword Evidence Hits ({searchMatches.file_hits.length})</div>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
                {searchMatches.file_hits.slice(0, 6).map((m) => (
                  <button
                    key={m.evidence_id}
                    type="button"
                    onClick={() => onOpenEvidence(m.evidence_id, m.matches[0] ? `line ${m.matches[0].line}` : undefined)}
                    className="p-3 rounded-xl bg-[#0c1320] border border-[#1f2f47] hover:border-cyan-500/40 text-left space-y-1"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-mono text-cyan-300">{m.evidence_id}</span>
                      <span className="text-[11px] text-slate-400">{m.filename}</span>
                    </div>
                    <p className="text-[11px] text-slate-300 line-clamp-2">{m.matches[0]?.snippet || m.summary}</p>
                  </button>
                ))}
              </div>
            </div>
          )}
        </>
      )}
    </div>
  );
};
