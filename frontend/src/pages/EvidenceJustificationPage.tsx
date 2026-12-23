import React, { useEffect, useState } from "react";
import {
  AlertTriangle,
  ArrowRight,
  GitBranch,
  GitCompare,
  MessageSquareText,
  Play,
  Scale,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
} from "lucide-react";
import { api } from "../api";
import {
  EpistemicBadge,
  EvidenceChipList,
  LoadingCard,
  WorkspaceBanners,
  WorkspaceHeader,
} from "../components/InnovationPrimitives";
import { ForensicBarChart } from "../components/SvgCharts";
import type {
  CaseRecord,
  EvidenceSelectionDecision,
  SectionId,
} from "../types";

interface Props {
  activeCase: CaseRecord;
  onOpenEvidence: (eid: string, sourceLoc?: string) => void;
  onNavigate: (sec: SectionId) => void;
}

const STANCE_STYLES: Record<string, string> = {
  sufficient_support: "bg-teal-500/15 text-teal-200 border-teal-500/40",
  partial_support: "bg-blue-500/15 text-blue-200 border-blue-500/40",
  conflicting_evidence: "bg-amber-500/15 text-amber-200 border-amber-500/40",
  insufficient_evidence: "bg-rose-500/15 text-rose-200 border-rose-500/40",
  further_investigation_required: "bg-slate-700/40 text-slate-200 border-slate-500/40",
};

const DEFAULT_INQUIRIES = [
  "Select key corroborating evidence and timeline conflicts for this investigation",
  "Examine suspicious device access and cross-evidence identifier links",
  "Check missing records and partial files affecting investigation reliability",
];

export const EvidenceJustificationPage: React.FC<Props> = ({
  activeCase,
  onOpenEvidence,
  onNavigate,
}) => {
  const [queryInput, setQueryInput] = useState(DEFAULT_INQUIRIES[0]);
  const [decisions, setDecisions] = useState<EvidenceSelectionDecision[]>([]);
  const [activeDecision, setActiveDecision] = useState<EvidenceSelectionDecision | null>(null);
  const [loading, setLoading] = useState(true);
  const [runningSelect, setRunningSelect] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  const loadWorkspace = async () => {
    setLoading(true);
    setError(null);
    try {
      const decs = await api.listJustificationDecisions(activeCase.case_id);
      setDecisions(decs);
      if (decs.length > 0) {
        const defaultDec = decs.find((d) => d.task_type === "evidence_selection") || decs[0];
        const full = await api.getJustificationDecision(defaultDec.decision_id);
        setActiveDecision(full.decision);
      } else {
        setActiveDecision(null);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load evidence justification workspace.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    setSuccess(null);
    void loadWorkspace();
  }, [activeCase.case_id]);

  const handleRunSelection = async () => {
    if (!queryInput.trim()) return;
    setRunningSelect(true);
    setError(null);
    setSuccess(null);
    try {
      const res = await api.selectJustifiedEvidence(activeCase.case_id, {
        query_or_task: queryInput.trim(),
        task_type: "evidence_selection",
        top_k: 5,
        run_adaptive_correction: true,
      });
      setActiveDecision(res.decision);
      const updatedList = await api.listJustificationDecisions(activeCase.case_id);
      setDecisions(updatedList);
      setSuccess(`Generated evidence selection & justification decision ${res.decision.decision_id}.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to evaluate evidence selection.");
    } finally {
      setRunningSelect(false);
    }
  };

  const handleSelectExistingDecision = async (decisionId: string) => {
    setError(null);
    try {
      const full = await api.getJustificationDecision(decisionId);
      setActiveDecision(full.decision);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load decision details.");
    }
  };

  const selectedItems = activeDecision?.selected_evidence || [];
  const rejectedItems = activeDecision?.rejected_alternatives || [];
  const conf = activeDecision?.confidence_assessment;
  const totalRejected = activeDecision?.total_rejected_count ?? rejectedItems.length;
  const stanceCls = conf ? STANCE_STYLES[conf.stance] || "bg-slate-700/40 text-slate-200 border-slate-500/40" : "";
  const citationGuard = activeDecision?.ai_citation_validation;
  const factorBars = Object.entries(conf?.factors || {}).map(([k, v]) => ({
    label: k.replace(/_/g, " "),
    value: Math.round(v * 100),
    color: v >= 0.7 ? "#14b8a6" : v >= 0.45 ? "#22d3ee" : v >= 0.25 ? "#f59e0b" : "#fb7185",
  }));

  return (
    <div className="space-y-5">
      <WorkspaceHeader
        activeCase={activeCase}
        title="Evidence Justification"
        subtitle="Inspect why specific evidence was selected, why alternatives received lower priority, calibrated 8-factor confidence, abstention, and strict 4-tier epistemic separation."
        onRefresh={() => void loadWorkspace()}
        loading={loading}
        rightSlot={
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              onClick={() => onNavigate("feedback")}
              className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg text-xs font-medium border border-[#2d415f] bg-[#162236] hover:bg-[#1e2f4b] text-slate-200"
            >
              <MessageSquareText className="w-3.5 h-3.5 text-cyan-400" />
              Submit Feedback
            </button>
            <button
              type="button"
              onClick={() => onNavigate("adaptive-reasoning")}
              className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg text-xs font-semibold bg-cyan-600 hover:bg-cyan-500 text-white"
            >
              <GitCompare className="w-3.5 h-3.5" />
              Adaptive Reasoning
            </button>
          </div>
        }
      />

      <WorkspaceBanners
        error={error}
        success={success}
        onDismissError={() => setError(null)}
        onDismissSuccess={() => setSuccess(null)}
      />

      {/* Inquiry & Decision Control Bar */}
      <div className="bg-[#101929] rounded-2xl border border-[#1f2f47] p-4 space-y-3">
        <div className="flex flex-wrap gap-2">
          <input
            value={queryInput}
            onChange={(e) => setQueryInput(e.target.value)}
            placeholder="Describe the investigative focus or evidence selection task..."
            className="flex-1 min-w-[260px] px-3.5 py-2 text-xs cw-input-dark"
          />
          <button
            type="button"
            disabled={runningSelect || !queryInput.trim()}
            onClick={() => void handleRunSelection()}
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl text-xs font-semibold bg-cyan-600 hover:bg-cyan-500 text-white disabled:opacity-50"
          >
            <Play className="w-3.5 h-3.5" />
            {runningSelect ? "Examining Evidence..." : "Run Evidence Selection Examination"}
          </button>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2 text-[11px]">
          <div className="flex flex-wrap gap-1.5">
            {DEFAULT_INQUIRIES.map((preset) => (
              <button
                key={preset}
                type="button"
                onClick={() => setQueryInput(preset)}
                className="px-2.5 py-1 rounded-full bg-[#090f1a] border border-[#2d415f] hover:border-cyan-500/50 text-slate-300 hover:text-cyan-200 transition"
              >
                {preset}
              </button>
            ))}
          </div>

          {decisions.length > 0 && (
            <div className="flex items-center gap-2">
              <span className="text-slate-400">Decision History:</span>
              <select
                value={activeDecision?.decision_id || ""}
                onChange={(e) => void handleSelectExistingDecision(e.target.value)}
                className="px-2.5 py-1 text-xs cw-input-dark"
              >
                {decisions.map((d) => (
                  <option key={d.decision_id} value={d.decision_id}>
                    {d.decision_id} [{d.task_type === "report_generation" ? "Report" : "Select"}] ({d.reasoning_loops} loops) — {d.query_or_task.slice(0, 42)}
                  </option>
                ))}
              </select>
            </div>
          )}
        </div>
      </div>

      {loading ? (
        <LoadingCard message="Loading evidence justification decisions..." />
      ) : !activeDecision ? (
        <div className="bg-[#101929] rounded-2xl border border-dashed border-[#2d415f] p-10 text-center space-y-2">
          <Sparkles className="w-6 h-6 text-cyan-400 mx-auto" />
          <div className="text-sm font-semibold text-slate-100">No Evidence Selection Examination Yet</div>
          <p className="text-xs text-slate-400 max-w-md mx-auto">
            Click <b>Run Evidence Selection Examination</b> above to generate per-item justifications, alternative rejection reasons, and calibrated confidence.
          </p>
        </div>
      ) : (
        <>
          {/* Summary + Confidence + Citation Guard */}
          <section className="bg-[#101929] rounded-2xl border border-[#1f2f47] p-5 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#1f2f47] pb-3">
              <div>
                <h2 className="text-sm font-bold tracking-wide text-slate-100 uppercase">Which Evidence Is Selected?</h2>
                <p className="text-xs text-slate-400 mt-0.5">
                  Selected items, calibrated strength assessment, source provenance, and strict epistemic separation.
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-2 text-xs">
                {conf && (
                  <span className={`px-2.5 py-1 rounded-full border font-semibold ${stanceCls}`}>
                    {conf.stance_label} ({(conf.confidence_score * 100).toFixed(0)}%)
                  </span>
                )}
                <span className="px-2.5 py-1 rounded-full bg-[#090f1a] border border-[#2d415f] font-mono text-[11px] text-slate-300">
                  Policy: {activeDecision.policy_version} · Loops: {activeDecision.reasoning_loops}
                </span>
                {citationGuard && (
                  <span
                    className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-full border text-[10px] font-semibold ${
                      citationGuard.cited_ids_valid && !citationGuard.sanitized
                        ? "bg-teal-500/15 border-teal-500/40 text-teal-200"
                        : "bg-amber-500/15 border-amber-500/40 text-amber-200"
                    }`}
                  >
                    {citationGuard.cited_ids_valid ? <ShieldCheck className="w-3 h-3" /> : <ShieldAlert className="w-3 h-3" />}
                    {citationGuard.cited_ids_valid ? "Citations Guarded" : `Sanitized (${citationGuard.rejected_references.length})`}
                  </span>
                )}
              </div>
            </div>

            <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
              <div className="lg:col-span-2 p-4 rounded-xl bg-[#090f1a] border border-[#1f2f47] text-xs space-y-2">
                <div className="font-medium text-slate-100 leading-relaxed">{activeDecision.summary_explanation}</div>
                {conf && (
                  <div className="text-[11px] text-slate-400 space-y-1">
                    <div>{conf.content_truthfulness_note}</div>
                    {conf.uncertainty_reasons?.length > 0 && (
                      <div className="text-amber-300">
                        <b>Uncertainty:</b> {conf.uncertainty_reasons.join(" ")}
                      </div>
                    )}
                  </div>
                )}
                {activeDecision.has_been_revised && (
                  <div className="inline-flex items-center gap-1.5 text-[11px] text-teal-300 bg-teal-500/10 border border-teal-500/30 rounded-lg px-2.5 py-1">
                    Revised via Adaptive Reasoning — original snapshot preserved immutably.
                  </div>
                )}
              </div>

              <div className="p-4 rounded-xl bg-[#090f1a] border border-[#1f2f47] space-y-2">
                <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-300">
                  Calibrated Confidence Factors (%)
                </div>
                <ForensicBarChart
                  data={factorBars}
                  emptyMessage="No confidence factors available."
                />
              </div>
            </div>

            {selectedItems.length === 0 ? (
              <div className="p-4 rounded-xl bg-amber-500/10 border border-amber-500/35 text-xs text-amber-200 flex items-center gap-2">
                <ShieldAlert className="w-4 h-4 shrink-0 text-amber-300" />
                <span>
                  Engine abstained from selecting evidence ({activeDecision.abstention_reason || "Insufficient evidence in this case"}).
                </span>
              </div>
            ) : (
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                {selectedItems.map((item) => (
                  <div key={item.evidence_id} className="p-4 rounded-xl border border-cyan-500/30 bg-[#0c1320] space-y-2 text-xs">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-2">
                        <button
                          type="button"
                          onClick={() => onOpenEvidence(item.evidence_id)}
                          className="font-mono font-bold px-2 py-0.5 rounded bg-cyan-600 text-white hover:bg-cyan-500"
                        >
                          {item.evidence_id}
                        </button>
                        <span className="font-semibold text-slate-100">{item.original_filename}</span>
                      </div>
                      <EpistemicBadge value={item.epistemic_classification} />
                    </div>

                    <div className="grid grid-cols-2 gap-x-3 gap-y-1 text-[11px] text-slate-300">
                      <div>Type: <b className="text-slate-100">{item.evidence_type.toUpperCase()}</b></div>
                      <div>Case: <b className="font-mono text-cyan-200">{item.associated_case_id}</b></div>
                      <div>Device/Record: <b className="text-slate-100">{item.source_device_or_record}</b></div>
                      <div>Timestamp: <b className="text-slate-100">{item.relevant_timestamp}</b></div>
                      <div className="col-span-2">
                        Source Ref:{" "}
                        <code className="bg-[#090f1a] px-1.5 py-0.5 rounded border border-[#2d415f] text-cyan-200">
                          {item.exact_source_reference}
                        </code>
                      </div>
                      <div className="col-span-2 flex items-center gap-1.5 pt-0.5">
                        {item.pre_hash_verified && item.post_hash_verified ? (
                          <ShieldCheck className="w-3.5 h-3.5 text-teal-400 shrink-0" />
                        ) : (
                          <AlertTriangle className="w-3.5 h-3.5 text-amber-400 shrink-0" />
                        )}
                        <span>
                          {item.integrity_verification_status} · Relevance {(item.relevance_to_investigation * 100).toFixed(0)}%
                        </span>
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            )}

            {/* Strict 4-Tier Epistemic Separation */}
            {activeDecision.epistemic_separation && (
              <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-2.5 pt-1">
                <div className="p-3 rounded-xl border border-cyan-500/30 bg-cyan-950/20 text-[11px] space-y-1.5">
                  <EpistemicBadge value="EXTRACTED_FACT" />
                  <ul className="list-disc pl-4 space-y-0.5 text-slate-300">
                    {(activeDecision.epistemic_separation.directly_extracted_facts || []).slice(0, 3).map((x, i) => (
                      <li key={i}>{x}</li>
                    ))}
                    {!(activeDecision.epistemic_separation.directly_extracted_facts || []).length && <li>None recorded</li>}
                  </ul>
                </div>
                <div className="p-3 rounded-xl border border-blue-500/30 bg-blue-950/20 text-[11px] space-y-1.5">
                  <EpistemicBadge value="DETERMINISTIC_FINDING" />
                  <ul className="list-disc pl-4 space-y-0.5 text-slate-300">
                    {(activeDecision.epistemic_separation.deterministic_analytical_findings || []).slice(0, 3).map((x, i) => (
                      <li key={i}>{x}</li>
                    ))}
                    {!(activeDecision.epistemic_separation.deterministic_analytical_findings || []).length && <li>No flagged anomalies</li>}
                  </ul>
                </div>
                <div className="p-3 rounded-xl border border-violet-500/30 bg-violet-950/20 text-[11px] space-y-1.5">
                  <EpistemicBadge value="AI_INTERPRETATION" />
                  <p className="text-slate-300">
                    {(activeDecision.epistemic_separation.ai_interpretations || [])[0] || "Deterministic summary only"}
                  </p>
                </div>
                <div className="p-3 rounded-xl border border-amber-500/30 bg-amber-950/20 text-[11px] space-y-1.5">
                  <EpistemicBadge value="UNVERIFIED_HYPOTHESIS" />
                  <ul className="list-disc pl-4 space-y-0.5 text-slate-300">
                    {(activeDecision.epistemic_separation.unverified_hypotheses || []).slice(0, 3).map((x, i) => (
                      <li key={i}>{x}</li>
                    ))}
                    {!(activeDecision.epistemic_separation.unverified_hypotheses || []).length && <li>None open</li>}
                  </ul>
                </div>
              </div>
            )}
          </section>

          {/* Two Columns: Why Selected vs Why Alternatives Deprioritised */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            <section className="bg-[#101929] rounded-2xl border border-[#1f2f47] p-5 space-y-3">
              <div className="border-b border-[#1f2f47] pb-2.5">
                <h2 className="text-sm font-bold tracking-wide text-slate-100 uppercase">Why It Is Selected</h2>
                <p className="text-xs text-slate-400">Supporting records, entities, timestamps, findings, corroboration, and conflicts.</p>
              </div>
              {selectedItems.length === 0 ? (
                <p className="text-xs text-slate-500 py-4">No selected items in current examination.</p>
              ) : (
                <div className="space-y-3">
                  {selectedItems.map((item) => (
                    <div key={item.evidence_id} className="p-3.5 rounded-xl border border-[#1f2f47] bg-[#0c1320] space-y-2 text-xs">
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-mono font-semibold text-cyan-300">{item.evidence_id}</span>
                        <span className="text-[11px] text-slate-400">{item.original_filename}</span>
                      </div>
                      <p className="text-slate-200"><b className="text-slate-100">Selection Reason:</b> {item.reason_for_selection}</p>
                      <p className="text-slate-300"><b className="text-slate-100">Extracted Info:</b> {item.extracted_information}</p>
                      {item.related_entities.length > 0 && (
                        <div className="flex flex-wrap gap-1 items-center text-[11px]">
                          <span className="font-semibold text-slate-400">Entities:</span>
                          {item.related_entities.slice(0, 6).map((ent) => (
                            <span key={ent.entity_id} className="px-1.5 py-0.5 rounded bg-[#090f1a] border border-[#2d415f] text-slate-200">
                              {ent.entity_type}: {ent.label}
                            </span>
                          ))}
                        </div>
                      )}
                      {item.supporting_findings.length > 0 && (
                        <div className="text-[11px] text-slate-300">
                          <b>Supporting Findings:</b> {item.supporting_findings.map((f) => `${f.finding_id} (${f.severity})`).join(", ")}
                        </div>
                      )}
                      <div className="flex flex-wrap items-center gap-2 text-[11px]">
                        <span className="font-semibold text-slate-400">Corroborating:</span>
                        <EvidenceChipList ids={item.corroborating_evidence} onOpenEvidence={onOpenEvidence} emptyLabel="None detected" />
                      </div>
                      {item.contradictory_evidence.length > 0 && (
                        <div className="p-2 rounded-lg bg-amber-500/10 border border-amber-500/35 text-[11px] text-amber-200">
                          <b>Contradictions:</b> {item.contradictory_evidence.map((c) => `${c.contradiction_id}: ${c.title}`).join(" | ")}
                        </div>
                      )}
                      <div className="text-[11px] text-slate-400">
                        <b>Uncertainty:</b> {item.confidence_and_uncertainty}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </section>

            <section className="bg-[#101929] rounded-2xl border border-[#1f2f47] p-5 space-y-3">
              <div className="flex items-start justify-between gap-2 border-b border-[#1f2f47] pb-2.5">
                <div>
                  <h2 className="text-sm font-bold tracking-wide text-slate-100 uppercase">Why Alternatives Were Lower Priority</h2>
                  <p className="text-xs text-slate-400">Non-selection never implies evidence is false or irrelevant forever.</p>
                </div>
                <span className="text-[11px] font-mono text-slate-400 shrink-0">
                  {rejectedItems.length} of {totalRejected}
                </span>
              </div>

              {activeDecision.rejected_truncated && (
                <div className="p-2.5 rounded-lg bg-amber-500/10 border border-amber-500/35 text-[11px] text-amber-200">
                  Showing first {rejectedItems.length} of {totalRejected} unselected alternatives (truncated for display responsiveness).
                </div>
              )}

              {rejectedItems.length === 0 ? (
                <p className="text-xs text-slate-500 py-4">No alternative files were excluded in this decision.</p>
              ) : (
                <div className="space-y-3 max-h-[560px] overflow-y-auto pr-1">
                  {rejectedItems.map((alt) => (
                    <div key={alt.evidence_id} className="p-3.5 rounded-xl border border-[#1f2f47] bg-[#0c1320] space-y-1.5 text-xs">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex items-center gap-2">
                          <button
                            type="button"
                            onClick={() => onOpenEvidence(alt.evidence_id)}
                            className="font-mono text-[11px] px-2 py-0.5 rounded bg-[#162236] hover:bg-[#1e2f4b] border border-[#2d415f] text-slate-200"
                          >
                            {alt.evidence_id}
                          </button>
                          <span className="font-medium text-slate-100">{alt.original_filename}</span>
                        </div>
                        <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold uppercase bg-[#090f1a] border border-[#2d415f] text-slate-300">
                          {alt.rejection_category.replace(/_/g, " ")}
                        </span>
                      </div>
                      <p className="text-slate-300">{alt.reason_not_selected}</p>
                      {alt.conflicts_with_other_sources.length > 0 && (
                        <div className="text-[11px] text-amber-300">
                          Conflicts referenced: {alt.conflicts_with_other_sources.join(", ")}
                        </div>
                      )}
                      <div className="text-[11px] text-slate-400">
                        <b>What would make it relevant:</b> {alt.what_would_make_relevant}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </section>
          </div>

          {/* Workflow Deep-Link Bar */}
          <div className="bg-[#0c1320] border border-[#1f2f47] rounded-2xl p-4 flex flex-wrap items-center justify-between gap-3 text-xs">
            <span className="text-slate-300 font-medium">
              Continue Investigation Tools workflow for decision <span className="font-mono text-cyan-300">{activeDecision.decision_id}</span>:
            </span>
            <div className="flex flex-wrap gap-2">
              <button
                type="button"
                onClick={() => onNavigate("feedback")}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-[#162236] hover:bg-[#1e2f4b] border border-[#2d415f] text-slate-200"
              >
                <MessageSquareText className="w-3.5 h-3.5 text-cyan-400" />
                Investigator Feedback
                <ArrowRight className="w-3 h-3" />
              </button>
              <button
                type="button"
                onClick={() => onNavigate("feedback-validation")}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-[#162236] hover:bg-[#1e2f4b] border border-[#2d415f] text-slate-200"
              >
                <Scale className="w-3.5 h-3.5 text-teal-400" />
                Feedback Validation
                <ArrowRight className="w-3 h-3" />
              </button>
              <button
                type="button"
                onClick={() => onNavigate("disambiguation")}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-[#162236] hover:bg-[#1e2f4b] border border-[#2d415f] text-slate-200"
              >
                <GitBranch className="w-3.5 h-3.5 text-amber-400" />
                Case Disambiguation
                <ArrowRight className="w-3 h-3" />
              </button>
              <button
                type="button"
                onClick={() => onNavigate("adaptive-reasoning")}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-teal-600 hover:bg-teal-500 text-white font-semibold"
              >
                <GitCompare className="w-3.5 h-3.5" />
                Adaptive Reasoning
                <ArrowRight className="w-3 h-3" />
              </button>
            </div>
          </div>
        </>
      )}
    </div>
  );
};
