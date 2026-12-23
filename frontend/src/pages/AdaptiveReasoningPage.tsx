import React, { useEffect, useState } from "react";
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  GitCompare,
  GitFork,
  Play,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
} from "lucide-react";
import { api } from "../api";
import { DataTable } from "../components/DataTable";
import { EvidenceChipList, LoadingCard, WorkspaceBanners, WorkspaceHeader } from "../components/InnovationPrimitives";
import { MetricCard } from "../components/MetricCard";
import type {
  CaseRecord,
  CorrectionIterationRecord,
  EvidenceSelectionDecision,
  FeedbackEntryRecord,
  SectionId,
  V1ContradictionItem,
} from "../types";

interface Props {
  activeCase: CaseRecord;
  onOpenEvidence: (eid: string) => void;
  onNavigate: (sec: SectionId) => void;
}

const WORKFLOW_STAGES = [
  { key: "examine", label: "Examine" },
  { key: "select", label: "Select Evidence" },
  { key: "justify", label: "Justify" },
  { key: "validate", label: "Validate" },
  { key: "feedback", label: "Receive Feedback" },
  { key: "reexamine", label: "Re-examine" },
  { key: "revise", label: "Revise" },
  { key: "indep_validate", label: "Indep. Validate" },
];

export const AdaptiveReasoningPage: React.FC<Props> = ({ activeCase, onOpenEvidence, onNavigate }) => {
  const [decisions, setDecisions] = useState<EvidenceSelectionDecision[]>([]);
  const [selectedId, setSelectedId] = useState<string>("");
  const [activeDecision, setActiveDecision] = useState<EvidenceSelectionDecision | null>(null);
  const [iterations, setIterations] = useState<CorrectionIterationRecord[]>([]);
  const [feedbackList, setFeedbackList] = useState<FeedbackEntryRecord[]>([]);
  const [selectedFeedbackId, setSelectedFeedbackId] = useState<string>("");
  const [contradictions, setContradictions] = useState<V1ContradictionItem[]>([]);
  const [contradictionsError, setContradictionsError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  const loadWorkspace = async (preserveDecisionId?: string) => {
    setLoading(true);
    setError(null);
    setContradictionsError(null);
    try {
      const [decs, fb, ctrsRes] = await Promise.all([
        api.listJustificationDecisions(activeCase.case_id),
        api.listFeedbackEntries({ case_id: activeCase.case_id }),
        api.getV1Contradictions(activeCase.case_id, false).catch((err) => {
          setContradictionsError(err instanceof Error ? err.message : "Failed to load case contradictions.");
          return null;
        }),
      ]);
      setDecisions(decs);
      setFeedbackList(fb);
      setContradictions(ctrsRes?.contradictions || []);
      const firstEvSel = decs.find((d) => d.task_type === "evidence_selection");
      const targetId =
        (preserveDecisionId && decs.some((d) => d.decision_id === preserveDecisionId) && preserveDecisionId) ||
        (selectedId && decs.some((d) => d.decision_id === selectedId) && selectedId) ||
        firstEvSel?.decision_id ||
        decs[0]?.decision_id ||
        "";
      setSelectedId(targetId);
      if (targetId) {
        const full = await api.getJustificationDecision(targetId);
        setActiveDecision(full.decision);
        setIterations(full.iterations);
      } else {
        setActiveDecision(null);
        setIterations([]);
      }
      const accepted = fb.filter((f) => f.validation_outcome === "ACCEPTED");
      if (accepted.length > 0 && !selectedFeedbackId) {
        setSelectedFeedbackId(accepted[0].feedback_id);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load Adaptive Reasoning engine state.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    setSelectedId("");
    setSelectedFeedbackId("");
    void loadWorkspace();
  }, [activeCase.case_id]);

  const handleSelectDecision = async (decisionId: string) => {
    setSelectedId(decisionId);
    setError(null);
    try {
      const full = await api.getJustificationDecision(decisionId);
      setActiveDecision(full.decision);
      setIterations(full.iterations);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load decision iterations.");
    }
  };

  const handleRunSelfCorrection = async () => {
    if (!activeDecision) return;
    setRunning(true);
    setError(null);
    setSuccess(null);
    try {
      const res = await api.triggerSelfCorrection(activeDecision.decision_id, {
        feedback_id: selectedFeedbackId || undefined,
      });
      setActiveDecision(res.decision);
      setIterations(res.iterations);
      const updated = await api.listJustificationDecisions(activeCase.case_id);
      setDecisions(updated);
      setSuccess(
        res.learning_record_id
          ? `Self-correction ran ${res.correction_loops_executed_now} genuine loop(s) (${res.stopped_reason}) and stored verified learning record ${res.learning_record_id}.`
          : `Self-correction finished: ${res.correction_loops_executed_now} new loop(s) · stopped_reason=${res.stopped_reason}${
              res.escalated_human_review ? " · Escalated for human review." : ""
            }`
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Self-correction could not execute.");
    } finally {
      setRunning(false);
    }
  };

  const genuineLoopsCount = iterations.filter((i) => i.counts_as_correction_loop).length;
  const escalatedCount = iterations.filter((i) => i.escalated_human_review).length;
  const noopCount = iterations.filter(
    (i) => !i.is_initial_pass && !i.counts_as_correction_loop
  ).length;
  const linkedAcceptedFeedback = feedbackList.filter((f) => f.validation_outcome === "ACCEPTED");
  const lastIteration = iterations.length > 0 ? iterations[iterations.length - 1] : null;
  const hasRevised = Boolean(activeDecision?.has_been_revised || genuineLoopsCount > 0);

  // Determine 8-stage pipeline status cleanly from persisted records
  const stageDone = (idx: number): boolean => {
    if (!activeDecision) return false;
    if (idx <= 3) return true; // examine, select, justify, validate
    if (idx === 4) return feedbackList.some((f) => f.decision_id === activeDecision.decision_id) || Boolean(selectedFeedbackId);
    if (idx === 5) return genuineLoopsCount > 0;
    if (idx === 6) return hasRevised;
    if (idx === 7) return Boolean(lastIteration?.validation_passed && genuineLoopsCount > 0);
    return false;
  };

  // Diff between immutable initial_snapshot (or previous_conclusion) and current revised conclusion
  const isAbstained = Boolean(activeDecision?.confidence_assessment?.abstained);
  const initialIds =
    activeDecision?.initial_snapshot?.selected_evidence_ids ||
    lastIteration?.previous_conclusion?.selected_evidence_ids ||
    activeDecision?.selected_evidence.map((e) => e.evidence_id) ||
    [];
  const revisedIds =
    (activeDecision?.selected_evidence.length || 0) > 0
      ? activeDecision!.selected_evidence.map((e) => e.evidence_id)
      : isAbstained
        ? []
        : activeDecision?.initial_snapshot?.selected_evidence_ids || [];
  const addedIds = revisedIds.filter((id) => !initialIds.includes(id));
  const removedIds = initialIds.filter((id) => !revisedIds.includes(id));
  const prevSummary =
    activeDecision?.initial_snapshot?.summary_explanation ||
    lastIteration?.previous_conclusion?.summary_explanation ||
    activeDecision?.summary_explanation ||
    "";
  const revSummary = activeDecision?.summary_explanation || "";
  const prevConf = activeDecision?.initial_snapshot?.confidence_assessment?.confidence_score ?? lastIteration?.previous_conclusion?.confidence_assessment?.confidence_score ?? null;
  const revConf = activeDecision?.confidence_assessment?.confidence_score ?? null;

  return (
    <div className="space-y-5">
      <WorkspaceHeader
        activeCase={activeCase}
        title="Adaptive Reasoning & Self-Correction Engine"
        subtitle="Inspect the 8-stage self-correction workflow, compare immutable original vs revised conclusions, and track genuine reasoning iterations, stopping conditions, and human escalations."
        onRefresh={() => void loadWorkspace(selectedId)}
        loading={loading}
        rightSlot={
          <button
            type="button"
            onClick={() => onNavigate("justification")}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg text-xs font-medium border border-[#2d415f] bg-[#162236] hover:bg-[#1e2f4b] text-slate-200"
          >
            Evidence Justification
          </button>
        }
      />

      <WorkspaceBanners
        error={error}
        success={success}
        onDismissError={() => setError(null)}
        onDismissSuccess={() => setSuccess(null)}
      />

      {/* Metrics */}
      <div className="grid grid-cols-2 lg:grid-cols-5 gap-3">
        <MetricCard label="Decisions" value={decisions.length} subtitle={activeCase.case_id} accent="cyan" icon={GitCompare} />
        <MetricCard label="Reasoning Loops" value={activeDecision?.reasoning_loops ?? null} emptyLabel="—" subtitle="Current decision total" accent="blue" icon={RefreshCw} />
        <MetricCard label="Genuine Corrections" value={genuineLoopsCount} subtitle="Non-noop iterations" accent="teal" icon={CheckCircle2} />
        <MetricCard label="No-Op Prevented" value={noopCount} subtitle="Stopped cleanly" accent="amber" icon={ShieldCheck} />
        <MetricCard label="Human Escalations" value={escalatedCount} subtitle="Requires investigator" accent="rose" icon={ShieldAlert} />
      </div>

      {loading ? (
        <LoadingCard message="Loading reasoning iterations..." />
      ) : !activeDecision ? (
        <div className="bg-[#101929] border border-dashed border-[#2d415f] rounded-2xl p-10 text-center space-y-3">
          <GitCompare className="w-7 h-7 text-cyan-400 mx-auto" />
          <div className="text-sm font-semibold text-slate-100">No Reasoning Decisions Yet in {activeCase.case_id}</div>
          <p className="text-xs text-slate-400 max-w-md mx-auto">
            Run an evidence selection examination in Evidence Justification first to examine genuine self-correction iterations and conclusion diffs.
          </p>
          <button
            type="button"
            onClick={() => onNavigate("justification")}
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-cyan-600 hover:bg-cyan-500 text-white text-xs font-semibold"
          >
            Go to Evidence Justification
            <ArrowRight className="w-3.5 h-3.5" />
          </button>
        </div>
      ) : (
        <>
          {/* Decision Selector & Trigger Bar */}
          <div className="bg-[#101929] border border-[#1f2f47] rounded-2xl p-4 flex flex-wrap items-end gap-3 text-xs">
            <div className="flex-1 min-w-[260px]">
              <label className="block text-[10px] uppercase font-semibold text-slate-400 mb-1">Active Decision</label>
              <select
                value={selectedId}
                onChange={(e) => void handleSelectDecision(e.target.value)}
                className="w-full px-3 py-2 text-xs cw-input-dark"
              >
                {decisions.map((d) => (
                  <option key={d.decision_id} value={d.decision_id}>
                    {d.decision_id} [{d.task_type === "report_generation" ? "Report" : "Select"}] · {d.reasoning_loops} loops · {d.completion_status} — {d.query_or_task.slice(0, 44)}
                  </option>
                ))}
              </select>
            </div>

            <div className="flex-1 min-w-[240px]">
              <label className="block text-[10px] uppercase font-semibold text-slate-400 mb-1">
                Optional Validated Feedback Input
              </label>
              <select
                value={selectedFeedbackId}
                onChange={(e) => setSelectedFeedbackId(e.target.value)}
                className="w-full px-3 py-2 text-xs cw-input-dark"
              >
                <option value="">No feedback attached (re-examine autonomously)</option>
                {feedbackList.map((f) => (
                  <option key={f.feedback_id} value={f.feedback_id}>
                    {f.feedback_id} [{f.validation_outcome}] — {f.feedback_text.slice(0, 42)}
                  </option>
                ))}
              </select>
            </div>

            <button
              type="button"
              disabled={running}
              onClick={() => void handleRunSelfCorrection()}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-teal-600 hover:bg-teal-500 text-white font-semibold disabled:opacity-50"
            >
              {running ? <RefreshCw className="w-3.5 h-3.5 animate-spin" /> : <Play className="w-3.5 h-3.5" />}
              {running ? "Re-examining..." : "Run Self-Correction"}
            </button>
          </div>

          {selectedFeedbackId && !linkedAcceptedFeedback.some((f) => f.feedback_id === selectedFeedbackId) && (
            <div className="p-3 rounded-xl bg-amber-500/10 border border-amber-500/35 text-xs text-amber-200 flex items-center gap-2">
              <AlertTriangle className="w-4 h-4 shrink-0 text-amber-300" />
              <span>
                The selected feedback is not ACCEPTED by the validation gateway. Running self-correction with unverified feedback will be blocked or rejected to preserve integrity.
              </span>
            </div>
          )}

          {/* 8-Stage Pipeline */}
          <div className="bg-[#101929] border border-[#1f2f47] rounded-2xl p-5 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-xs font-bold uppercase tracking-wider text-slate-200">
                8-Stage Adaptive Reasoning Pipeline
              </h2>
              <span className="font-mono text-[11px] text-slate-400">
                Status: {activeDecision.completion_status} · Policy: {activeDecision.policy_version}
              </span>
            </div>
            <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-8 gap-2">
              {WORKFLOW_STAGES.map((st, idx) => {
                const done = stageDone(idx);
                return (
                  <div
                    key={st.key}
                    className={`p-2.5 rounded-xl border text-center space-y-1 ${
                      done
                        ? "bg-teal-500/10 border-teal-500/40 text-teal-200"
                        : "bg-[#090f1a] border-[#1f2f47] text-slate-500"
                    }`}
                  >
                    <div className="text-[10px] font-mono">0{idx + 1}</div>
                    <div className="text-[11px] font-semibold leading-tight">{st.label}</div>
                    <div className="text-[9px] uppercase">{done ? "Done" : "Pending"}</div>
                  </div>
                );
              })}
            </div>
          </div>

          {/* Immutable Before vs After Conclusion Diff */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            <div className="bg-[#090f1a] border border-[#1f2f47] rounded-2xl p-5 space-y-3 text-xs">
              <div className="flex items-center justify-between">
                <h3 className="text-xs font-bold uppercase tracking-wider text-slate-400">
                  Original Conclusion (Immutable Snapshot)
                </h3>
                {prevConf !== null && (
                  <span className="font-mono text-[11px] text-slate-300">{(prevConf * 100).toFixed(0)}%</span>
                )}
              </div>
              <p className="text-slate-300 leading-relaxed">{prevSummary || "No summary snapshot recorded."}</p>
              <div className="flex flex-wrap gap-1.5 items-center text-[11px]">
                <span className="text-slate-500">Evidence:</span>
                {initialIds.length > 0 ? (
                  initialIds.map((eid) => (
                    <button
                      key={eid}
                      type="button"
                      onClick={() => onOpenEvidence(eid)}
                      className={`font-mono text-[10px] px-2 py-0.5 rounded border ${
                        removedIds.includes(eid)
                          ? "bg-rose-500/15 border-rose-500/40 text-rose-200 line-through"
                          : "bg-[#101929] border-[#2d415f] text-slate-200"
                      }`}
                    >
                      {eid}
                    </button>
                  ))
                ) : (
                  <span className="text-slate-500">None (Abstained)</span>
                )}
              </div>
            </div>

            <div className="bg-[#101929] border border-cyan-500/35 rounded-2xl p-5 space-y-3 text-xs">
              <div className="flex items-center justify-between">
                <h3 className="text-xs font-bold uppercase tracking-wider text-cyan-300">
                  Current / Revised Conclusion
                </h3>
                <div className="flex items-center gap-2">
                  {revConf !== null && (
                    <span className="font-mono text-[11px] text-cyan-200">
                      {(revConf * 100).toFixed(0)}%
                      {prevConf !== null && Math.abs(revConf - prevConf) >= 0.005 && (
                        <span className={`ml-1 ${revConf >= prevConf ? "text-teal-300" : "text-amber-300"}`}>
                          ({revConf >= prevConf ? "+" : ""}{((revConf - prevConf) * 100).toFixed(0)}pp)
                        </span>
                      )}
                    </span>
                  )}
                  <span className={`px-2 py-0.5 rounded-full text-[10px] font-semibold border ${
                    hasRevised
                      ? "bg-teal-500/15 border-teal-500/40 text-teal-200"
                      : "bg-slate-700/40 border-slate-500/40 text-slate-300"
                  }`}>
                    {hasRevised ? "REVISED" : "INITIAL"}
                  </span>
                </div>
              </div>
              <p className="text-slate-100 leading-relaxed">{revSummary}</p>
              <div className="flex flex-wrap gap-1.5 items-center text-[11px]">
                <span className="text-slate-400">Evidence:</span>
                {revisedIds.length > 0 ? (
                  revisedIds.map((eid) => (
                    <button
                      key={eid}
                      type="button"
                      onClick={() => onOpenEvidence(eid)}
                      className={`font-mono text-[10px] px-2 py-0.5 rounded border ${
                        addedIds.includes(eid)
                          ? "bg-teal-500/20 border-teal-400/50 text-teal-100"
                          : "bg-cyan-500/15 border-cyan-500/35 text-cyan-200"
                      }`}
                    >
                      {addedIds.includes(eid) ? "+ " : ""}
                      {eid}
                    </button>
                  ))
                ) : isAbstained ? (
                  <span className="text-amber-300">Abstained ({activeDecision.abstention_reason || "Insufficient evidence"})</span>
                ) : (
                  <span className="text-slate-400">No evidence cards attached to this snapshot.</span>
                )}
              </div>
              {(addedIds.length > 0 || removedIds.length > 0) && (
                <div className="text-[11px] font-mono text-slate-300 pt-1">
                  Added: {addedIds.join(", ") || "none"} · Removed: {removedIds.join(", ") || "none"}
                </div>
              )}
            </div>
          </div>

          {/* Iteration Table */}
          <div className="space-y-2">
            <h2 className="text-xs font-bold uppercase tracking-wider text-slate-200">
              Iteration &amp; Stopping Condition Audit ({iterations.length})
            </h2>
            <DataTable
              dense
              rows={iterations}
              rowKey={(i) => i.iteration_id}
              emptyTitle="No iterations logged"
              emptyMessage="Run an examination or self-correction loop to record genuine iteration telemetry."
              columns={[
                {
                  key: "num",
                  header: "Iteration",
                  render: (i) => (
                    <div>
                      <div className="font-mono font-semibold text-cyan-300">#{i.iteration_number}</div>
                      <span className={`inline-block mt-0.5 px-1.5 py-0.5 rounded text-[9px] font-semibold border ${
                        i.is_initial_pass
                          ? "bg-blue-500/15 border-blue-500/35 text-blue-200"
                          : i.counts_as_correction_loop
                            ? "bg-teal-500/15 border-teal-500/35 text-teal-200"
                            : "bg-amber-500/15 border-amber-500/35 text-amber-200"
                      }`}>
                        {i.is_initial_pass
                          ? "INITIAL PASS"
                          : i.counts_as_correction_loop
                            ? "GENUINE LOOP"
                            : "NO-OP / CONTROL"}
                      </span>
                    </div>
                  ),
                },
                {
                  key: "gap",
                  header: "Trigger & Gap",
                  render: (i) => (
                    <div className="text-[11px] space-y-0.5 max-w-xs">
                      <div className="text-slate-200">{i.trigger_reason}</div>
                      {i.identified_gap && <div className="text-slate-400">Gap: {i.identified_gap}</div>}
                    </div>
                  ),
                },
                {
                  key: "change",
                  header: "What Changed & Why",
                  render: (i) => (
                    <div className="text-[11px] space-y-0.5 max-w-sm">
                      <div className="text-slate-100">{i.what_changed}</div>
                      {i.why_better_supported && <div className="text-slate-400">{i.why_better_supported}</div>}
                    </div>
                  ),
                },
                {
                  key: "after",
                  header: "Selected After",
                  render: (i) => (
                    <div className="font-mono text-[10px] text-slate-300">
                      {i.selected_evidence_after.join(", ") || "abstained"}
                    </div>
                  ),
                },
                {
                  key: "stop",
                  header: "Validation / Stop",
                  render: (i) => (
                    <div className="space-y-1 text-[10px]">
                      <span className={`px-2 py-0.5 rounded-full border font-semibold ${
                        i.validation_passed
                          ? "bg-teal-500/15 border-teal-500/35 text-teal-200"
                          : "bg-amber-500/15 border-amber-500/35 text-amber-200"
                      }`}>
                        {i.stopped_reason}
                      </span>
                      {i.escalated_human_review && (
                        <div className="text-rose-300 font-semibold flex items-center gap-1">
                          <ShieldAlert className="w-3 h-3" /> Escalated to Human
                        </div>
                      )}
                    </div>
                  ),
                },
              ]}
            />
          </div>
        </>
      )}

      {/* Substantive Contradictions & Cross-Evidence Conflicts in Active Case */}
      <section className="bg-[#101929] border border-[#1f2f47] rounded-2xl p-5 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#1f2f47] pb-2.5">
          <div>
            <h2 className="text-xs font-bold uppercase tracking-wider text-slate-200 flex items-center gap-2">
              <GitFork className="w-4 h-4 text-amber-400" />
              Case Contradictions Affecting Reasoning ({contradictions.length})
            </h2>
            <p className="text-[11px] text-slate-400 mt-0.5">
              Conflicting statements, timestamps, or evidence claims in {activeCase.case_id} that require investigator verification rather than automatic blame.
            </p>
          </div>
          <button
            type="button"
            onClick={() => onNavigate("contradictions")}
            className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg text-[11px] font-semibold bg-[#162236] hover:bg-[#1e2f4b] border border-[#2d415f] text-cyan-200"
          >
            Open Contradiction Explorer
            <ArrowRight className="w-3 h-3" />
          </button>
        </div>

        {contradictionsError ? (
          <div className="p-3 rounded-xl bg-rose-950/50 border border-rose-500/40 text-xs text-rose-200">{contradictionsError}</div>
        ) : contradictions.length === 0 ? (
          <div className="p-4 rounded-xl bg-[#090f1a] border border-dashed border-[#2d415f] text-xs text-slate-400">
            No substantive contradictions detected in {activeCase.case_id}. Cross-source conflicts will appear here when detected.
          </div>
        ) : (
          <div className="space-y-2.5">
            {contradictions.slice(0, 6).map((c) => {
              const allIds = Array.from(new Set([...(c.sideA?.evidenceIds || []), ...(c.sideB?.evidenceIds || [])]));
              return (
                <div key={c.contradictionId} className="p-3.5 rounded-xl border border-amber-500/30 bg-[#0c1320] space-y-1.5 text-xs">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-mono font-semibold text-amber-300">{c.contradictionId}</span>
                      <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-[#090f1a] border border-[#2d415f] text-slate-200 uppercase">
                        {c.category}
                      </span>
                      <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-amber-500/15 border border-amber-500/35 text-amber-200">
                        {c.severity} · {c.status}
                      </span>
                    </div>
                  </div>
                  <div className="font-semibold text-slate-100">{c.title}</div>
                  <p className="text-slate-300 text-[11px]">{c.description}</p>
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-2 text-[11px] pt-0.5">
                    <div className="p-2 rounded bg-[#090f1a] border border-[#1f2f47] text-slate-300">
                      <b className="text-slate-200">{c.sideA.label}:</b> {c.sideA.detail}
                    </div>
                    <div className="p-2 rounded bg-[#090f1a] border border-[#1f2f47] text-slate-300">
                      <b className="text-slate-200">{c.sideB.label}:</b> {c.sideB.detail}
                    </div>
                  </div>
                  <div className="flex flex-wrap items-center gap-2 pt-0.5 text-[11px]">
                    <span className="text-slate-400">Linked Evidence:</span>
                    <EvidenceChipList ids={allIds} onOpenEvidence={onOpenEvidence} />
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </section>
    </div>
  );
};
