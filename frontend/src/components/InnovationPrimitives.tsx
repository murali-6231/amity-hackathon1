import React, { useEffect, useState } from "react";
import {
  AlertOctagon,
  BarChart3,
  BrainCircuit,
  CheckCircle2,
  ChevronRight,
  EyeOff,
  FlaskConical,
  GitBranch,
  GitFork,
  History,
  Loader2,
  MessageSquarePlus,
  MessageSquareText,
  RefreshCw,
  Scale,
  ScrollText,
  SearchCheck,
  ShieldCheck,
  XCircle,
} from "lucide-react";
import { api } from "../api";
import { formatBadgeLabel, formatStructuredTimestamp } from "../formatters";
import type { CaseRecord, CaseReviewRecord, SectionId, WorkspaceAIResponse } from "../types";
import {
  Badge,
  Button,
  EmptyState,
  InlineAlert,
  Input,
  PageHeader,
  ProvenanceBlock,
  Textarea,
  type BadgeTone,
} from "./ui";

export const INNOVATION_WORKSPACE_LINKS: Array<{
  id: SectionId;
  label: string;
  description: string;
  icon: React.ComponentType<{ className?: string }>;
}> = [
  {
    id: "hypotheses",
    label: "Hypotheses",
    description: "Compare competing explanations against supporting and conflicting evidence.",
    icon: Scale,
  },
  {
    id: "challenges",
    label: "Challenges",
    description: "Inspect and review single-source dependencies and unverified assumptions.",
    icon: AlertOctagon,
  },
  {
    id: "contradictions",
    label: "Contradictions",
    description: "Compare conflicting timestamps, locations, and statements side by side.",
    icon: GitFork,
  },
  {
    id: "shadow",
    label: "Evidence gaps",
    description: "Track missing records and unverified entity links by priority.",
    icon: EyeOff,
  },
  {
    id: "crashtest",
    label: "Simulations",
    description: "Run isolated what-if checks on temporary snapshots without altering case data.",
    icon: FlaskConical,
  },
  {
    id: "robustness",
    label: "Robustness",
    description: "Check how conclusions hold up when single evidence sources are withheld.",
    icon: BarChart3,
  },
];

const EPISTEMIC_CFG: Record<string, { tone: BadgeTone; dashed?: boolean; label: string }> = {
  EXTRACTED_FACT: { tone: "accent", label: "Extracted fact" },
  DETERMINISTIC_FINDING: { tone: "neutral", label: "Rule-based check" },
  AI_INTERPRETATION: { tone: "neutral", dashed: true, label: "AI interpretation" },
  UNVERIFIED_HYPOTHESIS: { tone: "review", dashed: true, label: "Unverified hypothesis" },
  SIMULATED_OUTCOME: { tone: "review", dashed: true, label: "Simulated (not evidence)" },
  INVESTIGATOR_APPROVED: { tone: "confirmed", label: "Investigator confirmed" },
};

export const EpistemicBadge: React.FC<{ value?: string }> = ({ value }) => {
  const key = (value || "UNVERIFIED_HYPOTHESIS").toUpperCase();
  const cfg = EPISTEMIC_CFG[key];
  if (cfg) {
    return (
      <Badge tone={cfg.tone} dashed={cfg.dashed}>
        {cfg.label}
      </Badge>
    );
  }
  return <Badge tone="neutral">{formatBadgeLabel(value)}</Badge>;
};

export const WorkspaceHeader: React.FC<{
  activeCase: CaseRecord;
  title: string;
  subtitle: string;
  onRefresh?: () => void;
  loading?: boolean;
  rightSlot?: React.ReactNode;
}> = ({ activeCase, title, subtitle, onRefresh, loading = false, rightSlot }) => (
  <PageHeader
    meta={
      <>
        <span className="font-mono text-ink-secondary">{activeCase.case_id}</span>
        {activeCase.is_demo && <Badge tone="review">Synthetic demo</Badge>}
      </>
    }
    title={title}
    description={subtitle}
    actions={
      (rightSlot || onRefresh) ? (
        <>
          {rightSlot}
          {onRefresh && (
            <Button variant="secondary" size="sm" loading={loading} onClick={onRefresh}>
              {!loading && <RefreshCw className="w-3.5 h-3.5" aria-hidden="true" />}
              Refresh
            </Button>
          )}
        </>
      ) : undefined
    }
  />
);

export const EvidenceChipList: React.FC<{
  ids: string[];
  onOpenEvidence: (eid: string) => void;
  emptyLabel?: string;
}> = ({ ids, onOpenEvidence, emptyLabel = "None referenced" }) => {
  if (!ids || ids.length === 0) {
    return <span className="text-cw-13 text-ink-secondary">{emptyLabel}</span>;
  }
  return (
    <div className="flex flex-wrap gap-1.5">
      {ids.map((eid) => (
        <button
          key={eid}
          type="button"
          onClick={() => onOpenEvidence(eid)}
          className="font-mono text-cw-13 px-2 py-0.5 rounded-control bg-canvas hover:bg-accent-soft text-accent border border-border hover:border-accent/40 transition-colors duration-150"
          title={`Inspect ${eid}`}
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
      <InlineAlert tone="contradiction" onDismiss={onDismissError}>
        {error}
      </InlineAlert>
    )}
    {success && (
      <InlineAlert tone="success" onDismiss={onDismissSuccess}>
        {success}
      </InlineAlert>
    )}
  </>
);

export const LoadingCard: React.FC<{ message?: string }> = ({ message = "Loading analysis…" }) => (
  <div
    role="status"
    className="bg-surface rounded-panel border border-border p-8 text-center text-cw-13 text-ink-secondary flex items-center justify-center gap-2"
  >
    <Loader2 className="w-4 h-4 animate-spin text-accent shrink-0" aria-hidden="true" />
    <span>{message}</span>
  </div>
);

export const EmptyCard: React.FC<{ title: string; detail: string }> = ({ title, detail }) => (
  <EmptyState title={title} description={detail} />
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
}> = ({
  title,
  placeholder,
  submitLabel,
  initialValue = "",
  required = true,
  submitting = false,
  danger = false,
  onSubmit,
  onCancel,
}) => {
  const [val, setVal] = useState(initialValue);
  const [localErr, setLocalErr] = useState<string | null>(null);

  const handleConfirm = async () => {
    const trimmed = val.trim();
    if (required && !trimmed) {
      setLocalErr("Enter a short note or reason before submitting.");
      return;
    }
    setLocalErr(null);
    await onSubmit(trimmed);
  };

  return (
    <div
      className="mt-3 p-4 rounded-panel bg-canvas border border-border space-y-3"
      data-testid="inline-reason-box"
    >
      <label className="block text-cw-13 font-semibold text-ink">{title}</label>
      <Textarea
        rows={2}
        data-testid="inline-reason-textarea"
        invalid={Boolean(localErr)}
        value={val}
        onChange={(e) => {
          setVal(e.target.value);
          if (localErr && e.target.value.trim()) setLocalErr(null);
        }}
        placeholder={placeholder}
      />
      {localErr && (
        <p role="alert" className="text-cw-13 text-contradiction">
          {localErr}
        </p>
      )}
      <div className="flex flex-wrap items-center gap-2">
        <Button
          variant={danger ? "danger" : "primary"}
          size="sm"
          loading={submitting}
          onClick={() => void handleConfirm()}
        >
          {submitting ? "Saving…" : submitLabel}
        </Button>
        <Button variant="secondary" size="sm" onClick={onCancel} disabled={submitting}>
          Cancel
        </Button>
      </div>
    </div>
  );
};

export const HumanReviewHistoryList: React.FC<{
  reviews: CaseReviewRecord[];
  defaultOpen?: boolean;
  label?: string;
}> = ({ reviews, defaultOpen = false, label = "Review history" }) => {
  const [open, setOpen] = useState(defaultOpen);
  if (!reviews || reviews.length === 0) return null;
  return (
    <div className="pt-1">
      <Button variant="ghost" size="sm" onClick={() => setOpen((v) => !v)}>
        <History className="w-3.5 h-3.5" aria-hidden="true" />
        {open ? "Hide" : "Show"} {label.toLowerCase()} ({reviews.length})
      </Button>
      {open && (
        <div className="mt-2 border border-border rounded-panel divide-y divide-border bg-canvas max-h-48 overflow-y-auto">
          {reviews.map((r) => (
            <div key={r.review_id} className="px-3.5 py-2.5 text-cw-13 space-y-1">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="font-medium text-ink">
                  {formatBadgeLabel(r.decision)}
                  {r.previous_status && r.new_status && r.previous_status !== r.new_status ? (
                    <span className="text-ink-secondary font-normal">
                      {" "}
                      ({formatBadgeLabel(r.previous_status)} → {formatBadgeLabel(r.new_status)})
                    </span>
                  ) : null}
                </span>
                <span className="text-ink-secondary">
                  {r.reviewer}
                  {r.created_at ? (
                    <>
                      {" · "}
                      <span className="font-mono">{formatStructuredTimestamp(r.created_at)}</span>
                    </>
                  ) : null}
                </span>
              </div>
              {r.notes && <p className="text-ink-secondary">{r.notes}</p>}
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
}> = ({ caseId, targetId, label = "Investigator review of AI note" }) => {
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
      setOkMsg(`Saved review (${formatBadgeLabel(decision)}). Source evidence remains unchanged.`);
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Failed to save review.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="pt-3 border-t border-border space-y-3 text-cw-13">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="font-medium text-ink">{label}</span>
        <span className="text-ink-secondary">AI notes require human review before inclusion in conclusions.</span>
      </div>
      {err && <InlineAlert tone="contradiction">{err}</InlineAlert>}
      {okMsg && <InlineAlert tone="success">{okMsg}</InlineAlert>}
      <div className="flex flex-wrap gap-2">
        <Button
          variant="secondary"
          size="sm"
          disabled={submitting}
          onClick={() =>
            void submit(
              "approved",
              "Reviewed against cited evidence records and accepted as an investigator-checked note."
            )
          }
        >
          <CheckCircle2 className="w-3.5 h-3.5 text-confirmed" aria-hidden="true" />
          Confirm note
        </Button>
        <Button
          variant="secondary"
          size="sm"
          disabled={submitting}
          onClick={() => setPromptDecision("requires_verification")}
        >
          <SearchCheck className="w-3.5 h-3.5 text-review" aria-hidden="true" />
          Needs verification
        </Button>
        <Button
          variant="secondary"
          size="sm"
          disabled={submitting}
          onClick={() => setPromptDecision("rejected")}
        >
          <XCircle className="w-3.5 h-3.5 text-contradiction" aria-hidden="true" />
          Reject
        </Button>
        <Button
          variant="ghost"
          size="sm"
          disabled={submitting}
          onClick={() => setPromptDecision("comment")}
        >
          <MessageSquarePlus className="w-3.5 h-3.5" aria-hidden="true" />
          Add comment
        </Button>
      </div>
      {promptDecision === "rejected" && (
        <InlineReasonBox
          title="Reason for rejecting this AI note"
          placeholder="Explain what is unsupported or contradicted by source files…"
          submitLabel="Confirm rejection"
          danger
          submitting={submitting}
          onCancel={() => setPromptDecision(null)}
          onSubmit={(val) => submit("rejected", val)}
        />
      )}
      {promptDecision === "requires_verification" && (
        <InlineReasonBox
          title="What requires verification"
          placeholder="Specify which source file or detail needs independent checking…"
          submitLabel="Save verification note"
          submitting={submitting}
          onCancel={() => setPromptDecision(null)}
          onSubmit={(val) => submit("requires_verification", val)}
        />
      )}
      {promptDecision === "comment" && (
        <InlineReasonBox
          title="Investigator comment"
          placeholder="Add an audit note on this AI summary…"
          submitLabel="Save comment"
          submitting={submitting}
          onCancel={() => setPromptDecision(null)}
          onSubmit={(val) => submit("comment", val)}
        />
      )}
      <HumanReviewHistoryList reviews={reviews} defaultOpen={reviews.length > 0} label="Review history" />
    </div>
  );
};

export const WorkspaceAIInsightPanel: React.FC<{
  caseId: string;
  workspace:
    | "hypothesis_arena"
    | "devils_advocate"
    | "contradictions"
    | "evidence_shadow"
    | "crash_test"
    | "robustness";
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
      setError(err instanceof Error ? err.message : "Failed to generate local AI summary.");
    } finally {
      setLoading(false);
    }
  };

  const citationsValid =
    result &&
    result.citation_validation.cited_ids_valid &&
    result.citation_validation.source_locations_valid !== false;

  return (
    <section className="bg-surface rounded-panel border border-border p-5">
      <ProvenanceBlock
        kind="automated"
        sourceLabel={`${title} · Read-only local summary`}
        meta={
          <Button variant="secondary" size="sm" loading={loading} onClick={() => void handleGenerate()}>
            {!loading && <RefreshCw className="w-3.5 h-3.5" aria-hidden="true" />}
            {loading ? "Generating…" : result ? "Regenerate summary" : "Generate local AI summary"}
          </Button>
        }
      >
        <div className="space-y-3 pt-1">
          <div className="flex flex-wrap items-center gap-2">
            <label htmlFor={`cw-ai-focus-${workspace}`} className="sr-only">
              Optional focus question
            </label>
            <Input
              id={`cw-ai-focus-${workspace}`}
              type="text"
              value={focusQuestion}
              onChange={(e) => setFocusQuestion(e.target.value)}
              placeholder="Optional focus question for this view…"
              className="max-w-xl"
            />
            {!result && !loading && !error && (
              <span className="text-cw-13 text-ink-secondary">
                Summarises existing case records locally without changing evidence or findings.
              </span>
            )}
          </div>

          {error && <InlineAlert tone="contradiction">{error}</InlineAlert>}

          {result && (
            <div className="space-y-3 pt-1">
              <div className="flex flex-wrap items-center gap-2">
                <Badge tone="neutral">
                  {formatBadgeLabel(result.mode)} · {result.latency_ms.toFixed(0)} ms
                </Badge>
                {result.used_fallback && <Badge tone="review">Rule-based fallback</Badge>}
                <Badge tone={citationsValid ? "confirmed" : "contradiction"}>
                  {citationsValid ? "Citations verified" : "Citation check needed"} ·{" "}
                  {(result.citation_validation.grounded_claim_ratio * 100).toFixed(0)}% grounded
                </Badge>
              </div>

              <p className="text-cw-14 text-ink whitespace-pre-wrap leading-relaxed">
                {result.interpretation}
              </p>

              <p className="text-cw-13 text-ink-secondary">
                {result.non_evidentiary_disclaimer}
              </p>

              {result.uncertainty_notes.length > 0 && (
                <p className="text-cw-13 text-review">
                  <span className="font-medium">Limitations:</span> {result.uncertainty_notes.join(" · ")}
                </p>
              )}

              {result.citations.length > 0 && (
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-cw-13 text-ink-secondary">Cited files:</span>
                  <EvidenceChipList
                    ids={Array.from(new Set(result.citations.map((c) => c.evidence_id)))}
                    onOpenEvidence={onOpenEvidence}
                  />
                </div>
              )}

              {(result.citation_validation.claim_evidence_map?.length ?? 0) > 0 && (
                <div className="space-y-2">
                  <button
                    type="button"
                    onClick={() => setShowClaimMap((v) => !v)}
                    className="text-cw-13 font-medium text-accent hover:text-accent-hover hover:underline"
                  >
                    {showClaimMap ? "Hide" : "Show"} claim-to-evidence check (
                    {result.citation_validation.claim_evidence_map!.length})
                  </button>
                  {showClaimMap && (
                    <div className="divide-y divide-border border border-border rounded-panel bg-canvas max-h-48 overflow-y-auto">
                      {result.citation_validation.claim_evidence_map!.map((row, idx) => (
                        <div key={idx} className="px-3.5 py-2.5 text-cw-13 space-y-1">
                          <div className="text-ink">{row.claim}</div>
                          <div className="text-ink-secondary flex flex-wrap items-center gap-2">
                            <Badge tone={row.supported ? "confirmed" : "contradiction"}>
                              {row.supported ? "Supported" : "Flagged"}
                            </Badge>
                            <span>
                              Cited:{" "}
                              <span className="font-mono">{row.cited_ids.join(", ") || "none"}</span>
                            </span>
                            {row.rejected_ids.length > 0 && (
                              <span className="text-contradiction">
                                Rejected: <span className="font-mono">{row.rejected_ids.join(", ")}</span>
                              </span>
                            )}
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
                label="Investigator review of AI summary"
              />
            </div>
          )}
        </div>
      </ProvenanceBlock>
    </section>
  );
};

export const APPROACH3_WORKSPACE_LINKS: Array<{
  id: SectionId;
  label: string;
  description: string;
  icon: React.ComponentType<{ className?: string }>;
  requiresCase?: boolean;
}> = [
  {
    id: "justification",
    label: "Justification",
    description: "Inspect why specific evidence records were ranked first and compare alternatives.",
    icon: ShieldCheck,
    requiresCase: true,
  },
  {
    id: "feedback",
    label: "Feedback",
    description: "Record evidence-backed corrections against saved conclusions.",
    icon: MessageSquareText,
    requiresCase: true,
  },
  {
    id: "feedback-validation",
    label: "Validation",
    description: "Check submitted feedback across seven consistency rules before approval.",
    icon: Scale,
    requiresCase: true,
  },
  {
    id: "disambiguation",
    label: "Case matching",
    description: "Compare ambiguous records across open investigations to spot overlap.",
    icon: GitBranch,
    requiresCase: true,
  },
  {
    id: "adaptive-reasoning",
    label: "Revisions",
    description: "Review step-by-step revision passes and linked contradictions.",
    icon: RefreshCw,
    requiresCase: true,
  },
  {
    id: "intelligence-dashboard",
    label: "Metrics",
    description: "View local review counts, ranking accuracy, and case split checks.",
    icon: BrainCircuit,
  },
  {
    id: "audit",
    label: "Audit trail",
    description: "Browse append-only custody, processing, and investigator review logs.",
    icon: ScrollText,
  },
];

export const Approach3OverviewCard: React.FC<{
  activeCaseId: string | null;
  onNavigate: (sec: SectionId) => void;
  hideWorkspaceWide?: boolean;
}> = ({ activeCaseId, onNavigate, hideWorkspaceWide = false }) => {
  const caseScoped = APPROACH3_WORKSPACE_LINKS.filter((item) => item.requiresCase);
  const workspaceWide = APPROACH3_WORKSPACE_LINKS.filter((item) => !item.requiresCase);
  const isLocked = !activeCaseId;

  return (
    <section data-testid="approach3-overview-card" className="pt-6 border-t border-border space-y-4">
      <div className="flex flex-wrap items-baseline justify-between gap-3">
        <div className="space-y-1 max-w-2xl">
          <h2 className="text-cw-16 font-semibold text-ink">Review and verification tools</h2>
          <p className="text-cw-13 text-ink-secondary leading-relaxed">
            Inspect evidence selection reasons, submit corrections, compare ambiguous records across cases, and review audit logs.
          </p>
        </div>
        <span className="text-cw-13 text-ink-secondary">
          {isLocked ? "Open a case to use case-scoped review tools" : <span className="font-mono">{activeCaseId}</span>}
        </span>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-x-8">
        {caseScoped.map((item) => {
          if (isLocked) {
            return (
              <div
                key={item.id}
                aria-disabled="true"
                className="py-3 border-t border-border space-y-1"
              >
                <div className="text-cw-13 font-medium text-ink-disabled">{item.label}</div>
                <div className="text-cw-13 text-ink-secondary leading-relaxed">{item.description}</div>
              </div>
            );
          }

          return (
            <button
              key={item.id}
              type="button"
              onClick={() => onNavigate(item.id)}
              className="py-3 border-t border-border hover:border-accent/50 text-left flex items-start justify-between gap-3 transition-colors duration-150 group"
            >
              <div className="min-w-0 space-y-1">
                <div className="text-cw-13 font-medium text-ink group-hover:text-accent transition-colors duration-150">
                  {item.label}
                </div>
                <div className="text-cw-13 text-ink-secondary leading-relaxed">{item.description}</div>
              </div>
              <ChevronRight
                className="w-4 h-4 text-ink-secondary group-hover:text-accent shrink-0 mt-0.5 transition-colors duration-150"
                aria-hidden="true"
              />
            </button>
          );
        })}

        {!hideWorkspaceWide &&
          workspaceWide.map((item) => (
            <button
              key={item.id}
              type="button"
              onClick={() => onNavigate(item.id)}
              className="py-3 border-t border-border hover:border-accent/50 text-left flex items-start justify-between gap-3 transition-colors duration-150 group"
            >
              <div className="min-w-0 space-y-1">
                <div className="text-cw-13 font-medium text-ink group-hover:text-accent transition-colors duration-150">
                  {item.label}
                </div>
                <div className="text-cw-13 text-ink-secondary leading-relaxed">{item.description}</div>
              </div>
              <ChevronRight
                className="w-4 h-4 text-ink-secondary group-hover:text-accent shrink-0 mt-0.5 transition-colors duration-150"
                aria-hidden="true"
              />
            </button>
          ))}
      </div>
    </section>
  );
};
