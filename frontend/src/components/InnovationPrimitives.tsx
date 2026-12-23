import React, { useEffect, useState } from "react";
import { AlertCircle, AlertOctagon, ArrowRight, BarChart3, Bot, BrainCircuit, CheckCircle2, EyeOff, FlaskConical, GitBranch, GitFork, History, MessageSquarePlus, MessageSquareText, RefreshCw, Scale, ScrollText, SearchCheck, ShieldAlert, ShieldCheck, XCircle } from "lucide-react";
import { api } from "../api";
import type { CaseRecord, CaseReviewRecord, SectionId, WorkspaceAIResponse } from "../types";

export const INNOVATION_WORKSPACE_LINKS: Array<{
  id: SectionId;
  label: string;
  description: string;
  icon: React.ComponentType<{ className?: string }>;
}> = [
  { id: "hypotheses", label: "Hypothesis Arena", description: "Compare competing explanations & create manual hypotheses.", icon: Scale },
  { id: "challenges", label: "Devil's Advocate", description: "Inspect & triage adversarial single-source/assumption challenges.", icon: AlertOctagon },
  { id: "contradictions", label: "Contradiction Explorer", description: "Review side-by-side conflicts with TZ/format noise filtering.", icon: GitFork },
  { id: "shadow", label: "Evidence Shadow", description: "Track prioritised missing records & unverified entity links.", icon: EyeOff },
  { id: "crashtest", label: "Crash Test Lab", description: "Run isolated 4-mode counterfactual simulations.", icon: FlaskConical },
  { id: "robustness", label: "Robustness Report", description: "Leave-one-out sensitivity & Markdown/JSON exports.", icon: BarChart3 },
];

const EPISTEMIC_STYLES: Record<string, string> = {
  EXTRACTED_FACT: "bg-cyan-500/15 text-cyan-200 border-cyan-500/35",
  DETERMINISTIC_FINDING: "bg-blue-500/15 text-blue-200 border-blue-500/35",
  AI_INTERPRETATION: "bg-violet-500/15 text-violet-200 border-violet-500/35",
  UNVERIFIED_HYPOTHESIS: "bg-amber-500/15 text-amber-200 border-amber-500/35",
  SIMULATED_OUTCOME: "bg-fuchsia-500/15 text-fuchsia-200 border-fuchsia-500/35",
  INVESTIGATOR_APPROVED: "bg-teal-500/15 text-teal-200 border-teal-500/35",
};

export const EpistemicBadge: React.FC<{ value?: string }> = ({ value }) => {
  const key = (value || "UNVERIFIED_HYPOTHESIS").toUpperCase();
  const cls = EPISTEMIC_STYLES[key] || "bg-slate-800 text-slate-200 border-slate-600/60";
  return (
    <span className={`inline-flex items-center px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide rounded-full border ${cls}`}>
      {key.replace(/_/g, " ")}
    </span>
  );
};

export const WorkspaceHeader: React.FC<{
  activeCase: CaseRecord;
  title: string;
  subtitle: string;
  onRefresh?: () => void;
  loading?: boolean;
  rightSlot?: React.ReactNode;
}> = ({ activeCase, title, subtitle, onRefresh, loading, rightSlot }) => (
  <div className="bg-[#101929] rounded-2xl border border-[#1f2f47] p-5 flex flex-wrap items-start justify-between gap-4 text-slate-200">
    <div className="space-y-1 max-w-3xl">
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-mono text-xs px-2.5 py-0.5 rounded-full bg-cyan-500/15 text-cyan-200 border border-cyan-500/35">
          {activeCase.case_id}
        </span>
        {activeCase.is_demo && (
          <span className="text-[11px] font-semibold px-2.5 py-0.5 rounded-full bg-amber-500/15 text-amber-200 border border-amber-500/35">
            SYNTHETIC CASE DATA
          </span>
        )}
      </div>
      <h1 className="text-xl font-bold text-slate-100">{title}</h1>
      <p className="text-xs text-slate-400">{subtitle}</p>
    </div>
    <div className="flex flex-wrap items-center gap-2">
      {rightSlot}
      {onRefresh && (
        <button
          onClick={onRefresh}
          disabled={loading}
          className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg text-xs font-medium border border-[#2d415f] bg-[#162236] hover:bg-[#1c2b44] text-slate-200 disabled:opacity-50"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />
          Refresh
        </button>
      )}
    </div>
  </div>
);

export const EvidenceChipList: React.FC<{
  ids: string[];
  onOpenEvidence: (eid: string) => void;
  emptyLabel?: string;
}> = ({ ids, onOpenEvidence, emptyLabel = "None referenced" }) => {
  if (!ids || ids.length === 0) {
    return <span className="text-xs text-slate-500">{emptyLabel}</span>;
  }
  return (
    <div className="flex flex-wrap gap-1.5">
      {ids.map((eid) => (
        <button
          key={eid}
          type="button"
          onClick={() => onOpenEvidence(eid)}
          className="font-mono text-[11px] px-2 py-0.5 rounded bg-cyan-500/15 hover:bg-cyan-500/25 text-cyan-200 border border-cyan-500/35 transition"
          title={`Inspect ${eid} in Evidence Vault`}
        >
          {eid}
        </button>
      ))}
    </div>
  );
};

export const WorkspaceBanners: React.FC<{
  error?: string | null;
  success?: string | null;
  onDismissError?: () => void;
  onDismissSuccess?: () => void;
}> = ({ error, success, onDismissError, onDismissSuccess }) => (
  <>
    {error && (
      <div className="p-3.5 rounded-xl bg-rose-950/50 border border-rose-500/40 text-rose-200 text-xs flex items-start justify-between gap-3">
        <div className="flex items-start gap-2">
          <AlertCircle className="w-4 h-4 shrink-0 mt-0.5 text-rose-300" />
          <span>{error}</span>
        </div>
        {onDismissError && (
          <button onClick={onDismissError} className="text-[11px] underline shrink-0">Dismiss</button>
        )}
      </div>
    )}
    {success && (
      <div className="p-3.5 rounded-xl bg-teal-950/45 border border-teal-500/40 text-teal-100 text-xs flex items-start justify-between gap-3">
        <div className="flex items-start gap-2">
          <CheckCircle2 className="w-4 h-4 shrink-0 mt-0.5 text-teal-300" />
          <span>{success}</span>
        </div>
        {onDismissSuccess && (
          <button onClick={onDismissSuccess} className="text-[11px] underline shrink-0">Dismiss</button>
        )}
      </div>
    )}
  </>
);

export const LoadingCard: React.FC<{ message?: string }> = ({ message = "Loading analysis..." }) => (
  <div className="bg-[#101929] rounded-2xl border border-[#1f2f47] p-8 text-center text-xs text-slate-400">
    <RefreshCw className="w-5 h-5 animate-spin text-cyan-400 mx-auto mb-2" />
    {message}
  </div>
);

export const EmptyCard: React.FC<{ title: string; detail: string }> = ({ title, detail }) => (
  <div className="bg-[#101929] rounded-2xl border border-dashed border-[#2d415f] p-8 text-center space-y-1">
    <div className="text-sm font-semibold text-slate-100">{title}</div>
    <div className="text-xs text-slate-400 max-w-lg mx-auto">{detail}</div>
  </div>
);

export const InlineReasonBox: React.FC<{
  title: string;
  placeholder: string;
  submitLabel: string;
  initialValue?: string;
  required?: boolean;
  submitting?: boolean;
  danger?: boolean;
  onSubmit: (value: string) => Promise<void>;
  onCancel: () => void;
}> = ({ title, placeholder, submitLabel, initialValue = "", required = true, submitting = false, danger = false, onSubmit, onCancel }) => {
  const [val, setVal] = useState(initialValue);
  const [localErr, setLocalErr] = useState<string | null>(null);

  const handleConfirm = async () => {
    const trimmed = val.trim();
    if (required && !trimmed) {
      setLocalErr("A non-empty justification or note is required before submitting.");
      return;
    }
    setLocalErr(null);
    await onSubmit(trimmed);
  };

  return (
    <div className="mt-3 p-3.5 rounded-xl bg-[#0c1320] border border-[#2d415f] space-y-2 text-slate-200" data-testid="inline-reason-box">
      <div className="flex items-center gap-1.5 text-xs font-semibold text-slate-100">
        {danger && <ShieldAlert className="w-3.5 h-3.5 text-rose-400" />}
        <span>{title}</span>
      </div>
      <textarea
        rows={2}
        data-testid="inline-reason-textarea"
        value={val}
        onChange={(e) => {
          setVal(e.target.value);
          if (localErr && e.target.value.trim()) setLocalErr(null);
        }}
        placeholder={placeholder}
        className="w-full px-3 py-2 text-xs cw-input-dark"
      />
      {localErr && <div className="text-[11px] text-rose-300">{localErr}</div>}
      <div className="flex items-center gap-2">
        <button
          type="button"
          onClick={handleConfirm}
          disabled={submitting}
          className={`px-3 py-1.5 rounded-lg text-xs font-semibold text-white disabled:opacity-50 ${
            danger ? "bg-rose-600 hover:bg-rose-500" : "bg-blue-600 hover:bg-blue-500"
          }`}
        >
          {submitting ? "Submitting..." : submitLabel}
        </button>
        <button
          type="button"
          onClick={onCancel}
          className="px-3 py-1.5 rounded-lg text-xs font-medium border border-[#2d415f] bg-[#162236] hover:bg-[#1e2f4b] text-slate-200"
        >
          Cancel
        </button>
      </div>
    </div>
  );
};

export const HumanReviewHistoryList: React.FC<{
  reviews: CaseReviewRecord[];
  defaultOpen?: boolean;
  label?: string;
}> = ({ reviews, defaultOpen = false, label = "Review History" }) => {
  const [open, setOpen] = useState(defaultOpen);
  if (!reviews || reviews.length === 0) return null;
  return (
    <div className="pt-1.5">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        className="inline-flex items-center gap-1.5 text-[11px] font-medium px-2.5 py-1 rounded-lg bg-[#0c1320] border border-[#1f2f47] text-slate-300 hover:text-cyan-300"
      >
        <History className="w-3.5 h-3.5" />
        {open ? "Hide" : "Show"} {label} ({reviews.length})
      </button>
      {open && (
        <div className="mt-1.5 border border-[#1f2f47] rounded-xl divide-y divide-[#1a273d] bg-[#090f1a] max-h-44 overflow-y-auto text-slate-200">
          {reviews.map((r) => (
            <div key={r.review_id} className="p-2.5 text-[11px] space-y-0.5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="font-semibold text-slate-100">
                  {r.decision}
                  {r.previous_status && r.new_status && r.previous_status !== r.new_status ? (
                    <span className="text-slate-400 font-normal"> ({r.previous_status} → {r.new_status})</span>
                  ) : null}
                </span>
                <span className="font-mono text-[10px] text-slate-400">
                  {r.reviewer} · {r.created_at ? new Date(r.created_at).toLocaleString() : ""}
                </span>
              </div>
              {r.notes && <div className="text-slate-300">{r.notes}</div>}
            </div>
          ))}
        </div>
      )}
    </div>
  );
};

export const AIInterpretationReviewBar: React.FC<{
  caseId: string;
  targetId: string;
  label?: string;
}> = ({ caseId, targetId, label = "Human Verification of AI Interpretation" }) => {
  const [reviews, setReviews] = useState<CaseReviewRecord[]>([]);
  const [promptDecision, setPromptDecision] = useState<"rejected" | "requires_verification" | "comment" | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [okMsg, setOkMsg] = useState<string | null>(null);

  useEffect(() => {
    setErr(null);
    setOkMsg(null);
    setPromptDecision(null);
    api
      .listCaseReviews(caseId, "ai_interpretation", targetId)
      .then(setReviews)
      .catch(() => setReviews([]));
  }, [caseId, targetId]);

  const submit = async (decision: "approved" | "rejected" | "requires_verification" | "comment", notes: string) => {
    setSubmitting(true);
    setErr(null);
    setOkMsg(null);
    try {
      const saved = await api.createCaseReview(caseId, {
        target_type: "ai_interpretation",
        target_id: targetId,
        decision,
        notes,
      });
      setReviews((prev) => [saved, ...prev]);
      setPromptDecision(null);
      setOkMsg(`Recorded human review '${decision}' (${saved.review_id}). Source evidence remains unmodified.`);
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Failed to save human review.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="p-3.5 rounded-xl bg-[#0c1320] border border-violet-500/35 space-y-2 text-xs text-slate-200">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="font-semibold text-violet-200">{label}</span>
        <span className="text-[10px] text-slate-400">
          AI output never becomes verified fact automatically
        </span>
      </div>
      {err && <div className="p-2 rounded bg-rose-950/50 border border-rose-500/35 text-rose-200 text-[11px]">{err}</div>}
      {okMsg && <div className="p-2 rounded bg-teal-950/50 border border-teal-500/35 text-teal-100 text-[11px]">{okMsg}</div>}
      <div className="flex flex-wrap gap-1.5">
        <button
          type="button"
          disabled={submitting}
          onClick={() => submit("approved", "Reviewed against cited evidence records and accepted as an investigator-checked note.")}
          className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-[11px] font-medium bg-teal-600 hover:bg-teal-500 text-white disabled:opacity-50"
        >
          <CheckCircle2 className="w-3 h-3" /> Approve Note
        </button>
        <button
          type="button"
          disabled={submitting}
          onClick={() => setPromptDecision("requires_verification")}
          className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-[11px] font-medium bg-amber-600 hover:bg-amber-500 text-white disabled:opacity-50"
        >
          <SearchCheck className="w-3 h-3" /> Requires Verification
        </button>
        <button
          type="button"
          disabled={submitting}
          onClick={() => setPromptDecision("rejected")}
          className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-[11px] font-medium bg-rose-600 hover:bg-rose-500 text-white disabled:opacity-50"
        >
          <XCircle className="w-3 h-3" /> Reject (Reason Required)
        </button>
        <button
          type="button"
          disabled={submitting}
          onClick={() => setPromptDecision("comment")}
          className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-[11px] font-medium border border-[#2d415f] bg-[#162236] hover:bg-[#1e2f4b] text-slate-200 disabled:opacity-50"
        >
          <MessageSquarePlus className="w-3 h-3" /> Add Comment
        </button>
      </div>
      {promptDecision === "rejected" && (
        <InlineReasonBox
          title="Mandatory Reason for Rejecting AI Interpretation"
          placeholder="Explain what is unsupported, misphrased, or contradicted by source evidence..."
          submitLabel="Confirm Rejection"
          danger
          submitting={submitting}
          onCancel={() => setPromptDecision(null)}
          onSubmit={(val) => submit("rejected", val)}
        />
      )}
      {promptDecision === "requires_verification" && (
        <InlineReasonBox
          title="Specify What Needs Verification"
          placeholder="Identify which source record or claim requires independent checking..."
          submitLabel="Mark Requires Verification"
          submitting={submitting}
          onCancel={() => setPromptDecision(null)}
          onSubmit={(val) => submit("requires_verification", val)}
        />
      )}
      {promptDecision === "comment" && (
        <InlineReasonBox
          title="Add Investigator Observation"
          placeholder="Enter audit observation regarding this AI interpretation..."
          submitLabel="Save Comment"
          submitting={submitting}
          onCancel={() => setPromptDecision(null)}
          onSubmit={(val) => submit("comment", val)}
        />
      )}
      <HumanReviewHistoryList reviews={reviews} defaultOpen={reviews.length > 0} label="AI Review Audit Trail" />
    </div>
  );
};

export const WorkspaceAIInsightPanel: React.FC<{
  caseId: string;
  workspace: "hypothesis_arena" | "devils_advocate" | "contradictions" | "evidence_shadow" | "crash_test" | "robustness";
  title: string;
  simulationId?: string;
  onOpenEvidence: (eid: string) => void;
}> = ({ caseId, workspace, title, simulationId, onOpenEvidence }) => {
  const [result, setResult] = useState<WorkspaceAIResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [focusQuestion, setFocusQuestion] = useState("");
  const [showClaimMap, setShowClaimMap] = useState(false);

  useEffect(() => {
    setResult(null);
    setError(null);
    setFocusQuestion("");
    setShowClaimMap(false);
  }, [caseId, workspace, simulationId]);

  const handleGenerate = async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.interpretWorkspaceAI(caseId, workspace, {
        simulation_id: simulationId || undefined,
        focus_question: focusQuestion.trim() || undefined,
      });
      setResult(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to generate local AI interpretation.");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="bg-[#101929] rounded-2xl border border-violet-500/35 p-4 space-y-3 text-slate-200">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <Bot className="w-4 h-4 text-violet-300" />
          <span className="text-xs font-bold text-slate-100">{title}</span>
          <span className="inline-flex items-center px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide rounded-full border bg-violet-500/15 text-violet-200 border-violet-500/35">
            AI INTERPRETATION · READ-ONLY
          </span>
        </div>
        <button
          type="button"
          onClick={handleGenerate}
          disabled={loading}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold bg-violet-600 hover:bg-violet-500 text-white disabled:opacity-50"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />
          {loading ? "Analyzing locally..." : result ? "Regenerate Local AI Analysis" : "Generate Local AI Analysis"}
        </button>
      </div>

      <div className="flex flex-wrap gap-2">
        <input
          type="text"
          value={focusQuestion}
          onChange={(e) => setFocusQuestion(e.target.value)}
          placeholder="Optional focus question (runs 100% locally via Ollama / deterministic fallback)..."
          className="flex-1 min-w-[240px] px-3 py-1.5 text-xs cw-input-dark"
        />
      </div>

      {error && (
        <div className="p-2.5 rounded-lg bg-rose-950/50 border border-rose-500/35 text-xs text-rose-200 flex items-center gap-2">
          <AlertCircle className="w-4 h-4 shrink-0 text-rose-300" />
          <span>{error}</span>
        </div>
      )}

      {!result && !loading && !error && (
        <p className="text-[11px] text-slate-400">
          Opt-in local synthesis using grounded case records only. Does not modify evidence, findings, hypotheses, or simulations.
        </p>
      )}

      {result && (
        <div className="space-y-2.5 text-xs">
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="text-[11px] px-2 py-0.5 rounded-full bg-[#090f1a] border border-violet-500/35 text-violet-200 font-mono">
              {result.mode} · {result.latency_ms.toFixed(0)} ms
            </span>
            {result.used_fallback && (
              <span className="text-[10px] font-semibold px-2 py-0.5 rounded-full bg-amber-500/15 text-amber-200 border border-amber-500/35">
                DETERMINISTIC FALLBACK
              </span>
            )}
            <span
              className={`inline-flex items-center gap-1 text-[10px] font-semibold px-2 py-0.5 rounded-full border ${
                result.citation_validation.cited_ids_valid &&
                result.citation_validation.source_locations_valid !== false
                  ? "bg-teal-500/15 text-teal-200 border-teal-500/35"
                  : "bg-rose-500/15 text-rose-200 border-rose-500/35"
              }`}
            >
              {result.citation_validation.cited_ids_valid && result.citation_validation.source_locations_valid !== false ? (
                <ShieldCheck className="w-3 h-3" />
              ) : (
                <ShieldAlert className="w-3 h-3" />
              )}
              Citations Valid: {String(result.citation_validation.cited_ids_valid)} · Locations Valid: {String(result.citation_validation.source_locations_valid ?? true)} · Grounded: {(result.citation_validation.grounded_claim_ratio * 100).toFixed(0)}%
            </span>
          </div>

          <div className="p-3 rounded-xl bg-[#090f1a] border border-[#1f2f47] text-slate-200 whitespace-pre-wrap leading-relaxed">
            {result.interpretation}
          </div>

          <div className="p-2 rounded-lg bg-amber-500/10 border border-amber-500/30 text-[11px] text-amber-200">
            {result.non_evidentiary_disclaimer}
          </div>

          {result.uncertainty_notes.length > 0 && (
            <div className="p-2 rounded-lg bg-[#0c1320] border border-[#1f2f47] text-[11px] text-slate-300">
              <b>Notes:</b> {result.uncertainty_notes.join(" · ")}
            </div>
          )}

          {result.citations.length > 0 && (
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-[11px] text-slate-400">Cited Evidence:</span>
              <EvidenceChipList
                ids={Array.from(new Set(result.citations.map((c) => c.evidence_id)))}
                onOpenEvidence={onOpenEvidence}
              />
            </div>
          )}

          {(result.citation_validation.claim_evidence_map?.length ?? 0) > 0 && (
            <div>
              <button
                type="button"
                onClick={() => setShowClaimMap((v) => !v)}
                className="text-[11px] font-medium text-violet-300 hover:underline"
              >
                {showClaimMap ? "Hide" : "Show"} Claim-to-Evidence Check ({result.citation_validation.claim_evidence_map!.length})
              </button>
              {showClaimMap && (
                <div className="mt-1.5 space-y-1 max-h-48 overflow-y-auto">
                  {result.citation_validation.claim_evidence_map!.map((row, idx) => (
                    <div
                      key={idx}
                      className={`p-2 rounded-lg border text-[11px] ${
                        row.supported ? "bg-teal-950/30 border-teal-500/30 text-slate-200" : "bg-rose-950/40 border-rose-500/35 text-rose-200"
                      }`}
                    >
                      <div>{row.claim}</div>
                      <div className="text-[10px] text-slate-400 mt-0.5">
                        {row.supported ? "Supported" : "Flagged"} · Cited: {row.cited_ids.join(", ") || "none"}
                        {row.rejected_ids.length > 0 ? ` · Rejected: ${row.rejected_ids.join(", ")}` : ""}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}

          <AIInterpretationReviewBar
            caseId={caseId}
            targetId={`${workspace}${simulationId ? `:${simulationId}` : ""}`}
            label="Human Verification of Workspace AI Interpretation"
          />
        </div>
      )}
    </div>
  );
};

export const APPROACH3_WORKSPACE_LINKS: Array<{
  id: SectionId;
  label: string;
  description: string;
  icon: React.ComponentType<{ className?: string }>;
  requiresCase?: boolean;
}> = [
  { id: "justification", label: "Evidence Justification", description: "Inspect 8-factor calibrated confidence, selection proof & rejected alternatives.", icon: ShieldCheck, requiresCase: true },
  { id: "feedback", label: "Investigator Feedback", description: "Submit evidence-linked corrections against immutable conclusion snapshots.", icon: MessageSquareText, requiresCase: true },
  { id: "feedback-validation", label: "Feedback Validation", description: "Audit the 7-dimension gateway before any feedback informs learning memory.", icon: Scale, requiresCase: true },
  { id: "disambiguation", label: "Case Disambiguation", description: "Resolve multi-turn candidate case scores C(t) and cross-case conflicts.", icon: GitBranch, requiresCase: true },
  { id: "adaptive-reasoning", label: "Adaptive Reasoning", description: "Inspect 8-stage self-correction loops, conclusion diffs & contradictions.", icon: RefreshCw, requiresCase: true },
  { id: "intelligence-dashboard", label: "Intelligence & Learning Dashboard", description: "10 live persisted telemetry indicators & non-RL learning split integrity.", icon: BrainCircuit },
  { id: "audit", label: "Audit Trail", description: "Trace append-only sanitized system logs, reviews & feedback transitions.", icon: ScrollText },
];

export const Approach3OverviewCard: React.FC<{
  activeCaseId: string | null;
  onNavigate: (sec: SectionId) => void;
}> = ({ activeCaseId, onNavigate }) => (
  <section data-testid="approach3-overview-card" className="bg-[#101929] rounded-2xl border border-cyan-500/35 p-5 space-y-3">
    <div className="flex flex-wrap items-center justify-between gap-2">
      <div>
        <div className="flex flex-wrap items-center gap-2">
          <h2 className="text-sm font-bold uppercase tracking-wide text-cyan-200 flex items-center gap-2">
            <BrainCircuit className="w-4 h-4 text-cyan-400" />
            Investigation Tools — Investigator Intelligence
          </h2>
          <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-amber-500/15 text-amber-200 border border-amber-500/35">
            NON-RL · DETERMINISTIC + OFFLINE LINEAR SCORER
          </span>
        </div>
        <p className="text-xs text-slate-400 mt-0.5">
          Case-isolated evidence justification, investigator feedback validation, progressive disambiguation, genuine self-correction, and full auditability. Genuine reinforcement learning is not claimed or auto-promoted.
        </p>
      </div>
      {!activeCaseId && (
        <span className="text-[11px] text-amber-300 font-medium">
          Create or select a case to unlock case-scoped workspaces
        </span>
      )}
    </div>

    <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-3">
      {APPROACH3_WORKSPACE_LINKS.map((item) => {
        const Icon = item.icon;
        const disabled = Boolean(item.requiresCase && !activeCaseId);
        return (
          <button
            key={item.id}
            type="button"
            disabled={disabled}
            onClick={() => onNavigate(item.id)}
            className="p-3.5 rounded-xl border border-[#1f2f47] bg-[#0c1320] hover:bg-[#162236] hover:border-cyan-500/45 disabled:opacity-45 disabled:hover:bg-[#0c1320] disabled:hover:border-[#1f2f47] text-left transition flex items-start gap-3"
          >
            <Icon className="w-4 h-4 text-cyan-400 shrink-0 mt-0.5" />
            <div className="min-w-0">
              <div className="text-xs font-semibold text-slate-100 flex items-center gap-1">
                <span>{item.label}</span>
                <ArrowRight className="w-3 h-3 text-slate-400 shrink-0" />
              </div>
              <div className="text-[11px] text-slate-400 mt-0.5">
                {disabled ? "Select an investigation case above to inspect." : item.description}
              </div>
            </div>
          </button>
        );
      })}
    </div>
  </section>
);
