import React, { useEffect, useState } from "react";
import {
  ArrowRight,
  CheckCircle2,
  GitBranch,
  History,
  MessageSquareText,
  PlusCircle,
  Scale,
  Send,
  ShieldAlert,
  ShieldCheck,
  X,
} from "lucide-react";
import { api } from "../api";
import { DataTable } from "../components/DataTable";
import { LoadingCard, WorkspaceBanners, WorkspaceHeader } from "../components/InnovationPrimitives";
import { MetricCard } from "../components/MetricCard";
import type {
  CaseRecord,
  EvidenceItem,
  EvidenceSelectionDecision,
  FeedbackEntryRecord,
  FeedbackStatusEventItem,
  SectionId,
} from "../types";

interface Props {
  activeCase: CaseRecord;
  allCases: CaseRecord[];
  evidence: EvidenceItem[];
  onOpenEvidence: (eid: string, sourceLoc?: string) => void;
  onNavigate: (sec: SectionId) => void;
}

const FEEDBACK_STATUS_STYLES: Record<string, { label: string; cls: string }> = {
  submitted: { label: "Submitted", cls: "bg-slate-700/40 text-slate-200 border-slate-500/40" },
  under_validation: { label: "Under Validation", cls: "bg-blue-500/15 text-blue-200 border-blue-500/35" },
  accepted: { label: "Accepted", cls: "bg-teal-500/15 text-teal-200 border-teal-500/35" },
  awaiting_clarification: { label: "Awaiting Clarification", cls: "bg-amber-500/15 text-amber-200 border-amber-500/35" },
  rejected_unrelated: { label: "Rejected", cls: "bg-rose-500/15 text-rose-200 border-rose-500/35" },
  quarantined_for_review: { label: "Quarantined", cls: "bg-violet-500/15 text-violet-200 border-violet-500/35" },
  incorporated: { label: "Incorporated", cls: "bg-emerald-500/20 text-emerald-200 border-emerald-500/40" },
};

const OUTCOME_STYLES: Record<string, string> = {
  ACCEPTED: "bg-teal-500/15 text-teal-200 border-teal-500/35",
  NEEDS_CLARIFICATION: "bg-amber-500/15 text-amber-200 border-amber-500/35",
  QUARANTINED_FOR_REVIEW: "bg-violet-500/15 text-violet-200 border-violet-500/35",
  REJECTED: "bg-rose-500/15 text-rose-200 border-rose-500/35",
};

const CATEGORY_OPTIONS = [
  { value: "selection_error", label: "Evidence selection error" },
  { value: "missed_evidence", label: "Relevant evidence missed" },
  { value: "overlooked_proof", label: "Specific proof / record overlooked" },
  { value: "reasoning_error", label: "Reasoning logic incorrect" },
  { value: "alternative_interpretation", label: "Alternative interpretation required" },
  { value: "missing_evidence", label: "Evidence missing from case vault" },
  { value: "report_correction", label: "Report conclusion needs correction" },
];

export const InvestigatorFeedbackPage: React.FC<Props> = ({
  activeCase,
  allCases,
  evidence,
  onOpenEvidence,
  onNavigate,
}) => {
  const [decisions, setDecisions] = useState<EvidenceSelectionDecision[]>([]);
  const [selectedDecisionId, setSelectedDecisionId] = useState<string>("");
  const [feedbackList, setFeedbackList] = useState<FeedbackEntryRecord[]>([]);
  const [scopeAllCases, setScopeAllCases] = useState(false);
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);

  // Form state
  const [feedbackCategory, setFeedbackCategory] = useState("selection_error");
  const [explicitCaseId, setExplicitCaseId] = useState("");
  const [startNewContext, setStartNewContext] = useState(false);
  const [feedbackText, setFeedbackText] = useState("");
  const [proposedCorrectionText, setProposedCorrectionText] = useState("");
  const [attachedRefs, setAttachedRefs] = useState<Array<{ evidence_id: string; source_location: string; note: string }>>([]);
  const [customEvId, setCustomEvId] = useState("");
  const [customLoc, setCustomLoc] = useState("");
  const [customNote, setCustomNote] = useState("");

  // Inspector & immutable history state
  const [inspectedFeedback, setInspectedFeedback] = useState<FeedbackEntryRecord | null>(null);
  const [historyEvents, setHistoryEvents] = useState<FeedbackStatusEventItem[]>([]);
  const [loadingHistory, setLoadingHistory] = useState(false);

  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  const loadData = async () => {
    setLoading(true);
    setError(null);
    try {
      const [decs, fb] = await Promise.all([
        api.listJustificationDecisions(activeCase.case_id),
        api.listFeedbackEntries(scopeAllCases ? {} : { case_id: activeCase.case_id }),
      ]);
      setDecisions(decs);
      if (decs.length > 0 && !selectedDecisionId) {
        const defaultDec = decs.find((d) => d.task_type === "evidence_selection") || decs[0];
        setSelectedDecisionId(defaultDec.decision_id);
      } else if (selectedDecisionId && !decs.some((d) => d.decision_id === selectedDecisionId)) {
        const defaultDec = decs.find((d) => d.task_type === "evidence_selection") || decs[0];
        setSelectedDecisionId(defaultDec?.decision_id || "");
      }
      setFeedbackList(fb);
      if (inspectedFeedback) {
        const refreshed = fb.find((x) => x.feedback_id === inspectedFeedback.feedback_id);
        if (refreshed) setInspectedFeedback(refreshed);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load investigator feedback workspace.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    setSelectedDecisionId("");
    setExplicitCaseId("");
    setAttachedRefs([]);
    setInspectedFeedback(null);
    setHistoryEvents([]);
    void loadData();
  }, [activeCase.case_id]);

  useEffect(() => {
    void loadData();
  }, [scopeAllCases]);

  const activeDecision = decisions.find((d) => d.decision_id === selectedDecisionId) || null;

  const toggleEvidenceChip = (eid: string) => {
    setAttachedRefs((prev) =>
      prev.some((r) => r.evidence_id === eid)
        ? prev.filter((r) => r.evidence_id !== eid)
        : [...prev, { evidence_id: eid, source_location: "extracted_text", note: "" }]
    );
  };

  const handleAddCustomRef = () => {
    const clean = customEvId.trim().toUpperCase();
    if (!clean) return;
    if (!attachedRefs.some((r) => r.evidence_id === clean && r.source_location === (customLoc.trim() || "document"))) {
      setAttachedRefs((prev) => [
        ...prev,
        { evidence_id: clean, source_location: customLoc.trim() || "document", note: customNote.trim() },
      ]);
    }
    setCustomEvId("");
    setCustomLoc("");
    setCustomNote("");
  };

  const handleInspectFeedback = async (fb: FeedbackEntryRecord) => {
    setInspectedFeedback(fb);
    setLoadingHistory(true);
    try {
      const hist = await api.getFeedbackHistory(fb.feedback_id);
      setHistoryEvents(hist);
    } catch {
      setHistoryEvents([]);
    } finally {
      setLoadingHistory(false);
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!feedbackText.trim()) {
      setError("Please describe the reasoning error or supporting rationale before submitting feedback.");
      return;
    }
    setSubmitting(true);
    setError(null);
    setSuccess(null);
    try {
      const res = await api.submitFeedback({
        feedback_text: feedbackText.trim(),
        proposed_correction_text: proposedCorrectionText.trim() || undefined,
        feedback_category: feedbackCategory,
        decision_id: selectedDecisionId || null,
        ui_case_id: activeCase.case_id,
        explicit_case_id: explicitCaseId.trim() || null,
        referenced_evidence: attachedRefs,
        expected_selected_evidence_ids: attachedRefs.map((r) => r.evidence_id),
        start_new_context: startNewContext,
      });
      setSuccess(
        `Submitted ${res.feedback.feedback_id}: validation=${res.feedback.validation_outcome} · context=${res.context_session.context_state}. Original conclusion snapshot preserved immutably.`
      );
      setFeedbackText("");
      setProposedCorrectionText("");
      setAttachedRefs([]);
      setStartNewContext(false);
      await loadData();
      await handleInspectFeedback(res.feedback);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to submit investigator feedback.");
    } finally {
      setSubmitting(false);
    }
  };

  const counts = {
    total: feedbackList.length,
    accepted: feedbackList.filter((f) => f.validation_outcome === "ACCEPTED").length,
    clarify: feedbackList.filter((f) => f.validation_outcome === "NEEDS_CLARIFICATION").length,
    quarantined: feedbackList.filter((f) => f.validation_outcome === "QUARANTINED_FOR_REVIEW").length,
    incorporated: feedbackList.filter((f) => f.status === "incorporated").length,
  };

  return (
    <div className="space-y-5">
      <WorkspaceHeader
        activeCase={activeCase}
        title="Investigator Feedback Workspace"
        subtitle="Record evidence-linked corrections alongside immutable snapshots of the original conclusion. Every submission passes the Feedback Validation Gateway and progressive case disambiguation."
        onRefresh={() => void loadData()}
        loading={loading}
        rightSlot={
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              onClick={() => onNavigate("feedback-validation")}
              className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg text-xs font-medium border border-[#2d415f] bg-[#162236] hover:bg-[#1e2f4b] text-slate-200"
            >
              <Scale className="w-3.5 h-3.5 text-cyan-400" />
              Validation Queue
            </button>
            <button
              type="button"
              onClick={() => onNavigate("disambiguation")}
              className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg text-xs font-medium border border-[#2d415f] bg-[#162236] hover:bg-[#1e2f4b] text-slate-200"
            >
              <GitBranch className="w-3.5 h-3.5 text-amber-400" />
              Disambiguation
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

      {/* Lifecycle Metrics */}
      <div className="grid grid-cols-2 lg:grid-cols-5 gap-3">
        <MetricCard label="Visible Submissions" value={counts.total} subtitle={scopeAllCases ? "All cases" : activeCase.case_id} accent="cyan" icon={MessageSquareText} />
        <MetricCard label="Gateway Accepted" value={counts.accepted} subtitle="Verified case proof" accent="teal" icon={ShieldCheck} />
        <MetricCard label="Needs Clarification" value={counts.clarify} subtitle="Pending context/details" accent="amber" icon={GitBranch} />
        <MetricCard label="Quarantined" value={counts.quarantined} subtitle="Cross-case or review hold" accent="violet" icon={ShieldAlert} />
        <MetricCard label="Incorporated" value={counts.incorporated} subtitle="Verified learning memory" accent="blue" icon={CheckCircle2} />
      </div>

      {/* Submission Form with Original vs Correction Side-by-Side */}
      <form onSubmit={handleSubmit} className="bg-[#101929] border border-[#1f2f47] rounded-2xl p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#1f2f47] pb-3">
          <div>
            <h2 className="text-sm font-bold text-slate-100 uppercase tracking-wide">Submit Evidence-Linked Correction</h2>
            <p className="text-xs text-slate-400 mt-0.5">
              Unverified feedback never alters AI conclusions or enters verified learning memory automatically.
            </p>
          </div>
          <label className="inline-flex items-center gap-2 text-[11px] text-slate-300 cursor-pointer">
            <input
              type="checkbox"
              checked={startNewContext}
              onChange={(e) => setStartNewContext(e.target.checked)}
              className="rounded border-[#2d415f] bg-[#090f1a]"
            />
            Start new feedback context sequence
          </label>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-3 text-xs">
          <div>
            <label className="block text-[11px] font-semibold uppercase tracking-wide text-slate-400 mb-1">
              Target Decision (Optional)
            </label>
            <select
              value={selectedDecisionId}
              onChange={(e) => setSelectedDecisionId(e.target.value)}
              className="w-full px-3 py-2 text-xs cw-input-dark"
            >
              <option value="">General case feedback (no specific decision)</option>
              {decisions.map((d) => (
                <option key={d.decision_id} value={d.decision_id}>
                  {d.decision_id} ({d.reasoning_loops} loops) — {d.query_or_task.slice(0, 44)}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="block text-[11px] font-semibold uppercase tracking-wide text-slate-400 mb-1">
              Correction Category
            </label>
            <select
              value={feedbackCategory}
              onChange={(e) => setFeedbackCategory(e.target.value)}
              className="w-full px-3 py-2 text-xs cw-input-dark"
            >
              {CATEGORY_OPTIONS.map((o) => (
                <option key={o.value} value={o.value}>{o.label}</option>
              ))}
            </select>
          </div>

          <div>
            <label className="block text-[11px] font-semibold uppercase tracking-wide text-slate-400 mb-1">
              Explicit Case ID (Blank = Auto-Disambiguate)
            </label>
            <select
              value={explicitCaseId}
              onChange={(e) => setExplicitCaseId(e.target.value)}
              className="w-full px-3 py-2 text-xs cw-input-dark"
            >
              <option value="">Auto-disambiguate from sequence &amp; content</option>
              {allCases.map((c) => (
                <option key={c.case_id} value={c.case_id}>
                  {c.case_id} ({c.status}): {c.title}
                </option>
              ))}
            </select>
          </div>
        </div>

        {/* Side-by-Side Original Conclusion vs Proposed Correction */}
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          <div className="p-4 rounded-xl bg-[#090f1a] border border-[#1f2f47] space-y-2 text-xs">
            <div className="flex items-center justify-between gap-2">
              <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                Original Conclusion (Immutable Snapshot)
              </span>
              {activeDecision && (
                <span className="font-mono text-[10px] px-2 py-0.5 rounded bg-[#162236] border border-[#2d415f] text-cyan-300">
                  {activeDecision.decision_id}
                </span>
              )}
            </div>
            {activeDecision ? (
              <div className="space-y-2 text-slate-200">
                <p className="text-xs leading-relaxed">
                  {activeDecision.initial_snapshot?.summary_explanation || activeDecision.summary_explanation}
                </p>
                <div className="flex flex-wrap gap-1.5 items-center text-[11px]">
                  <span className="text-slate-400">Selected:</span>
                  {(activeDecision.initial_snapshot?.selected_evidence_ids || activeDecision.selected_evidence.map((e) => e.evidence_id)).length > 0 ? (
                    (activeDecision.initial_snapshot?.selected_evidence_ids || activeDecision.selected_evidence.map((e) => e.evidence_id)).map((eid) => (
                      <button
                        key={eid}
                        type="button"
                        onClick={() => onOpenEvidence(eid)}
                        className="font-mono text-[10px] px-1.5 py-0.5 rounded bg-cyan-500/15 text-cyan-200 border border-cyan-500/35 hover:bg-cyan-500/25"
                      >
                        {eid}
                      </button>
                    ))
                  ) : (
                    <span className="text-amber-300">None (Abstained)</span>
                  )}
                </div>
                {activeDecision.confidence_assessment && (
                  <div className="text-[11px] text-slate-400 font-mono">
                    Stance: {activeDecision.confidence_assessment.stance_label} · Score {(activeDecision.confidence_assessment.confidence_score * 100).toFixed(0)}%
                  </div>
                )}
              </div>
            ) : (
              <div className="text-xs text-slate-500 italic py-4">
                No decision selected. Submit general feedback or generate an examination in Evidence Justification first.
              </div>
            )}
          </div>

          <div className="p-4 rounded-xl bg-[#0c1320] border border-cyan-500/30 space-y-2 text-xs">
            <label className="block text-[11px] font-semibold uppercase tracking-wider text-cyan-300">
              Proposed Correction (Preserved Separately)
            </label>
            <textarea
              rows={4}
              value={proposedCorrectionText}
              onChange={(e) => setProposedCorrectionText(e.target.value)}
              placeholder="State the revised conclusion, overlooked event sequence, or corrected evidence ranking proposed by the investigator..."
              className="w-full px-3 py-2 text-xs cw-input-dark"
            />
          </div>
        </div>

        <div>
          <label className="block text-[11px] font-semibold uppercase tracking-wide text-slate-400 mb-1">
            Supporting Rationale &amp; Specific Feedback <span className="text-rose-400">*</span>
          </label>
          <textarea
            rows={3}
            required
            value={feedbackText}
            onChange={(e) => setFeedbackText(e.target.value)}
            placeholder="Explain why the original conclusion needs revision, what evidence supports the correction, and any timeline/entity discrepancies..."
            className="w-full px-3 py-2 text-xs cw-input-dark"
          />
        </div>

        {/* Evidence Reference Attachment */}
        <div className="p-3.5 rounded-xl bg-[#090f1a] border border-[#1f2f47] space-y-2.5 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="font-semibold text-slate-200">Attach Supporting Evidence References</span>
            <span className="text-[11px] text-slate-400 font-mono">{attachedRefs.length} attached</span>
          </div>

          {evidence.length > 0 ? (
            <div className="flex flex-wrap gap-1.5 max-h-28 overflow-y-auto pr-1">
              {evidence.map((ef) => {
                const active = attachedRefs.some((r) => r.evidence_id === ef.evidence_id);
                return (
                  <button
                    key={ef.evidence_id}
                    type="button"
                    onClick={() => toggleEvidenceChip(ef.evidence_id)}
                    className={`px-2 py-1 rounded-lg border text-[11px] font-mono transition ${
                      active
                        ? "bg-cyan-600 text-white border-cyan-500"
                        : "bg-[#101929] text-slate-300 border-[#2d415f] hover:border-cyan-500/50"
                    }`}
                  >
                    {active ? "✓ " : "+ "}
                    {ef.evidence_id} ({ef.original_filename.slice(0, 22)})
                  </button>
                );
              })}
            </div>
          ) : (
            <div className="text-[11px] text-slate-500">No evidence files uploaded to {activeCase.case_id} yet.</div>
          )}

          <div className="flex flex-wrap gap-2 items-center pt-1">
            <input
              value={customEvId}
              onChange={(e) => setCustomEvId(e.target.value)}
              placeholder="Custom Evidence ID (e.g. EVD-...)"
              className="px-2.5 py-1.5 text-xs cw-input-dark w-48 font-mono"
            />
            <input
              value={customLoc}
              onChange={(e) => setCustomLoc(e.target.value)}
              placeholder="Source location (e.g. line 12)"
              className="px-2.5 py-1.5 text-xs cw-input-dark w-44"
            />
            <input
              value={customNote}
              onChange={(e) => setCustomNote(e.target.value)}
              placeholder="Optional note"
              className="px-2.5 py-1.5 text-xs cw-input-dark flex-1 min-w-[160px]"
            />
            <button
              type="button"
              onClick={handleAddCustomRef}
              className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg border border-[#2d415f] bg-[#162236] hover:bg-[#1e2f4b] text-xs font-medium text-slate-200"
            >
              <PlusCircle className="w-3.5 h-3.5 text-cyan-400" />
              Attach Ref
            </button>
          </div>

          {attachedRefs.length > 0 && (
            <div className="flex flex-wrap gap-1.5 pt-1">
              {attachedRefs.map((ref, idx) => (
                <span
                  key={`${ref.evidence_id}-${ref.source_location}-${idx}`}
                  className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded bg-cyan-500/15 border border-cyan-500/35 text-cyan-200 text-[11px] font-mono"
                >
                  {ref.evidence_id}@{ref.source_location}
                  <button
                    type="button"
                    aria-label={`Remove ${ref.evidence_id}`}
                    onClick={() => setAttachedRefs((prev) => prev.filter((_, i) => i !== idx))}
                    className="hover:text-white"
                  >
                    <X className="w-3 h-3" />
                  </button>
                </span>
              ))}
            </div>
          )}
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3">
          <button
            type="submit"
            disabled={submitting || !feedbackText.trim()}
            className="inline-flex items-center gap-2 px-4 py-2 rounded-xl text-xs font-semibold bg-cyan-600 hover:bg-cyan-500 text-white disabled:opacity-50"
          >
            <Send className="w-3.5 h-3.5" />
            {submitting ? "Submitting & Validating..." : "Submit Feedback to Gateway"}
          </button>
          <span className="text-[11px] text-slate-400">
            Feedback enters the validation gateway immediately; accepted items remain eligible for adaptive self-correction and human review.
          </span>
        </div>
      </form>

      {/* Feedback Ledger & Lifecycle History */}
      <div className="grid grid-cols-1 xl:grid-cols-3 gap-4">
        <div className="xl:col-span-2 space-y-2.5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-sm font-bold text-slate-100 uppercase tracking-wide">
              Submitted Feedback Ledger ({feedbackList.length})
            </h2>
            <div className="inline-flex rounded-lg border border-[#1f2f47] bg-[#090f1a] p-0.5 text-[11px]">
              <button
                type="button"
                onClick={() => setScopeAllCases(false)}
                className={`px-2.5 py-1 rounded-md font-medium ${
                  !scopeAllCases ? "bg-[#162236] text-cyan-200 border border-cyan-500/30" : "text-slate-400"
                }`}
              >
                {activeCase.case_id}
              </button>
              <button
                type="button"
                onClick={() => setScopeAllCases(true)}
                className={`px-2.5 py-1 rounded-md font-medium ${
                  scopeAllCases ? "bg-[#162236] text-cyan-200 border border-cyan-500/30" : "text-slate-400"
                }`}
              >
                All Cases
              </button>
            </div>
          </div>

          {loading ? (
            <LoadingCard message="Loading feedback records..." />
          ) : (
            <DataTable
              dense
              rows={feedbackList}
              rowKey={(r) => r.feedback_id}
              onRowClick={(r) => void handleInspectFeedback(r)}
              emptyTitle="No investigator feedback recorded"
              emptyMessage="Submit a correction above to test the validation gateway, case disambiguation, and immutable lifecycle tracking."
              columns={[
                {
                  key: "id",
                  header: "Feedback ID",
                  render: (r) => (
                    <div>
                      <div className="font-mono font-semibold text-cyan-300">{r.feedback_id}</div>
                      <div className="text-[10px] text-slate-400">{r.feedback_category.replace(/_/g, " ")}</div>
                    </div>
                  ),
                },
                {
                  key: "case",
                  header: "Case / Decision",
                  render: (r) => (
                    <div className="font-mono text-[11px]">
                      <div className="text-slate-200">{r.associated_case_id || "Ambiguous"}</div>
                      <div className="text-[10px] text-slate-500">{r.decision_id || "—"}</div>
                    </div>
                  ),
                },
                {
                  key: "outcome",
                  header: "Gateway Outcome",
                  render: (r) => (
                    <span className={`px-2 py-0.5 rounded-full border text-[10px] font-semibold ${OUTCOME_STYLES[r.validation_outcome] || "bg-slate-700/40 text-slate-200 border-slate-500/40"}`}>
                      {r.validation_outcome}
                    </span>
                  ),
                },
                {
                  key: "status",
                  header: "Lifecycle Status",
                  render: (r) => {
                    const st = FEEDBACK_STATUS_STYLES[r.status] || { label: r.status, cls: "bg-slate-700/40 text-slate-200 border-slate-500/40" };
                    return <span className={`px-2 py-0.5 rounded-full border text-[10px] font-semibold ${st.cls}`}>{st.label}</span>;
                  },
                },
                {
                  key: "summary",
                  header: "Summary",
                  render: (r) => <div className="max-w-xs truncate text-[11px] text-slate-300">{r.feedback_text}</div>,
                },
              ]}
            />
          )}
        </div>

        {/* Selected Entry Detail & Immutable Status Event Timeline */}
        <div className="bg-[#101929] border border-[#1f2f47] rounded-2xl p-4 space-y-3">
          <div className="flex items-center justify-between border-b border-[#1f2f47] pb-2">
            <h3 className="text-xs font-bold uppercase tracking-wider text-slate-200 flex items-center gap-1.5">
              <History className="w-3.5 h-3.5 text-cyan-400" />
              Feedback Detail &amp; History
            </h3>
            {inspectedFeedback && (
              <span className="font-mono text-[10px] text-cyan-300">{inspectedFeedback.feedback_id}</span>
            )}
          </div>

          {!inspectedFeedback ? (
            <div className="text-xs text-slate-500 py-8 text-center">
              Click any row in the feedback ledger to compare the preserved original snapshot against the proposed correction and view its append-only status history.
            </div>
          ) : (
            <div className="space-y-3 text-xs">
              <div className="p-3 rounded-xl bg-[#090f1a] border border-[#1f2f47] space-y-1.5">
                <div className="text-[10px] uppercase font-semibold text-slate-400">Original Conclusion Snapshot</div>
                <div className="text-slate-200 leading-relaxed">
                  {inspectedFeedback.original_conclusion_snapshot?.summary_explanation || "No decision linked at submission."}
                </div>
                {inspectedFeedback.original_conclusion_snapshot?.selected_evidence_ids && (
                  <div className="text-[10px] font-mono text-slate-400">
                    Selected: {inspectedFeedback.original_conclusion_snapshot.selected_evidence_ids.join(", ") || "none"}
                  </div>
                )}
              </div>

              <div className="p-3 rounded-xl bg-[#0c1320] border border-cyan-500/30 space-y-1.5">
                <div className="text-[10px] uppercase font-semibold text-cyan-300">Proposed Correction &amp; Rationale</div>
                {inspectedFeedback.proposed_correction_text && (
                  <div className="text-slate-100 font-medium">{inspectedFeedback.proposed_correction_text}</div>
                )}
                <div className="text-slate-300">{inspectedFeedback.feedback_text}</div>
                {inspectedFeedback.referenced_evidence.length > 0 && (
                  <div className="flex flex-wrap gap-1 pt-1">
                    {inspectedFeedback.referenced_evidence.map((ref, i) => (
                      <button
                        key={i}
                        type="button"
                        onClick={() => onOpenEvidence(ref.evidence_id, ref.source_location)}
                        className="font-mono text-[10px] px-1.5 py-0.5 rounded bg-cyan-500/15 text-cyan-200 border border-cyan-500/35"
                      >
                        {ref.evidence_id}{ref.source_location ? ` (${ref.source_location})` : ""}
                      </button>
                    ))}
                  </div>
                )}
              </div>

              <div className="space-y-1.5">
                <div className="text-[10px] uppercase font-semibold text-slate-400">
                  Append-Only Lifecycle Events ({historyEvents.length})
                </div>
                {loadingHistory ? (
                  <div className="text-[11px] text-slate-400">Loading history...</div>
                ) : historyEvents.length === 0 ? (
                  <div className="text-[11px] text-slate-500">No lifecycle events recorded.</div>
                ) : (
                  <div className="space-y-1.5 max-h-60 overflow-y-auto pr-1">
                    {historyEvents.map((ev) => (
                      <div key={ev.event_id} className="p-2.5 rounded-lg bg-[#090f1a] border border-[#1f2f47] text-[11px] space-y-0.5">
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-mono font-semibold text-slate-100">
                            {ev.from_status ? `${ev.from_status} → ` : ""}{ev.to_status}
                          </span>
                          <span className="text-[10px] text-slate-500 font-mono">
                            {ev.created_at ? new Date(ev.created_at).toLocaleTimeString() : ""}
                          </span>
                        </div>
                        <div className="text-slate-400">
                          {ev.validation_outcome && <span className="text-cyan-300 mr-1.5">[{ev.validation_outcome}]</span>}
                          actor: {ev.actor}
                        </div>
                        {ev.reason && <div className="text-slate-300">{ev.reason}</div>}
                      </div>
                    ))}
                  </div>
                )}
              </div>

              <div className="flex flex-wrap gap-2 pt-2 border-t border-[#1f2f47]">
                <button
                  type="button"
                  onClick={() => onNavigate("feedback-validation")}
                  className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-[#162236] hover:bg-[#1e2f4b] border border-[#2d415f] text-[11px] text-cyan-200"
                >
                  Inspect Validation <ArrowRight className="w-3 h-3" />
                </button>
                {inspectedFeedback.validation_outcome === "ACCEPTED" && inspectedFeedback.decision_id && (
                  <button
                    type="button"
                    onClick={() => onNavigate("adaptive-reasoning")}
                    className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-teal-600 hover:bg-teal-500 text-[11px] font-semibold text-white"
                  >
                    Adaptive Self-Correction <ArrowRight className="w-3 h-3" />
                  </button>
                )}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
