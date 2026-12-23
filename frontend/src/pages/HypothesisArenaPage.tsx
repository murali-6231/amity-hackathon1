import React, { useCallback, useEffect, useState } from "react";
import { CheckCircle2, FileSearch, MessageSquarePlus, PlusCircle, RefreshCw, XCircle } from "lucide-react";
import { api } from "../api";
import {
  EmptyCard,
  EpistemicBadge,
  EvidenceChipList,
  HumanReviewHistoryList,
  InlineReasonBox,
  LoadingCard,
  WorkspaceAIInsightPanel,
  WorkspaceBanners,
  WorkspaceHeader,
} from "../components/InnovationPrimitives";
import { StatusPill } from "../components/StatusPill";
import {
  Badge,
  Button,
  ConfirmDialog,
  Field,
  Input,
  Panel,
  ProvenanceBlock,
  Textarea,
  type ProvenanceKind,
} from "../components/ui";
import { formatBadgeLabel, formatStructuredTimestamp } from "../formatters";
import type {
  CaseRecord,
  CaseReviewRecord,
  EvidenceItem,
  V1HypothesisArenaResponse,
  V1HypothesisCard,
} from "../types";

interface Props {
  activeCase: CaseRecord;
  onOpenEvidence: (eid: string) => void;
}

type ActivePrompt = {
  hypothesisId: string;
  action: "REJECT" | "REQUEST_EVIDENCE" | "COMMENT";
} | null;

function hypothesisProvenance(h: V1HypothesisCard): ProvenanceKind {
  const s = (h.status || "").toUpperCase();
  if (s === "REJECTED") return "rejected";
  if ((s === "RETAINED" || h.epistemicClass === "INVESTIGATOR_APPROVED") && h.reviewedBy) {
    return "confirmed";
  }
  return "automated_review";
}

export const HypothesisArenaPage: React.FC<Props> = ({ activeCase, onOpenEvidence }) => {
  const [arena, setArena] = useState<V1HypothesisArenaResponse | null>(null);
  const [evidenceItems, setEvidenceItems] = useState<EvidenceItem[]>([]);
  const [reviews, setReviews] = useState<CaseReviewRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [recomputing, setRecomputing] = useState(false);
  const [confirmRecompute, setConfirmRecompute] = useState(false);
  const [showCreateForm, setShowCreateForm] = useState(false);
  const [newTitle, setNewTitle] = useState("");
  const [newDescription, setNewDescription] = useState("");
  const [newSupportIds, setNewSupportIds] = useState<string[]>([]);
  const [newContraIds, setNewContraIds] = useState<string[]>([]);
  const [newAssumptions, setNewAssumptions] = useState("");
  const [newMissing, setNewMissing] = useState("");
  const [newQuestions, setNewQuestions] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);
  const [promptState, setPromptState] = useState<ActivePrompt>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [data, evList, revList] = await Promise.all([
        api.getV1HypothesisArena(activeCase.case_id),
        api.listEvidence(activeCase.case_id).catch(() => []),
        api.listCaseReviews(activeCase.case_id, "hypothesis").catch(() => []),
      ]);
      setArena(data);
      setEvidenceItems(evList);
      setReviews(revList);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load hypotheses.");
    } finally {
      setLoading(false);
    }
  }, [activeCase.case_id]);

  useEffect(() => {
    setPromptState(null);
    setSuccess(null);
    setConfirmRecompute(false);
    setShowCreateForm(false);
    setNewTitle("");
    setNewDescription("");
    setNewSupportIds([]);
    setNewContraIds([]);
    setNewAssumptions("");
    setNewMissing("");
    setNewQuestions("");
    void load();
  }, [load]);

  const toggleId = (list: string[], id: string, setter: (next: string[]) => void) => {
    setter(list.includes(id) ? list.filter((x) => x !== id) : [...list, id]);
  };

  const splitLines = (text: string) =>
    text
      .split("\n")
      .map((s) => s.trim())
      .filter(Boolean);

  const handleCreateHypothesis = async (e: React.FormEvent) => {
    e.preventDefault();
    const title = newTitle.trim();
    const description = newDescription.trim();
    if (title.length < 3) {
      setError("Hypothesis title must be at least 3 characters.");
      return;
    }
    if (description.length < 5) {
      setError("Hypothesis description must be at least 5 characters.");
      return;
    }
    setSubmitting(true);
    setError(null);
    setSuccess(null);
    try {
      const created = await api.createHypothesis(activeCase.case_id, {
        title,
        description,
        supporting_evidence: newSupportIds.map((eid) => ({
          evidence_id: eid,
          source_location: "investigator_citation",
        })),
        contradicting_evidence: newContraIds.map((eid) => ({
          evidence_id: eid,
          source_location: "investigator_citation",
        })),
        assumptions: splitLines(newAssumptions),
        missing_evidence: splitLines(newMissing),
        unresolved_questions: splitLines(newQuestions),
      });
      setShowCreateForm(false);
      setNewTitle("");
      setNewDescription("");
      setNewSupportIds([]);
      setNewContraIds([]);
      setNewAssumptions("");
      setNewMissing("");
      setNewQuestions("");
      setSuccess(`Saved investigator hypothesis ${String(created.hypothesis_id || "")}.`);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create hypothesis.");
    } finally {
      setSubmitting(false);
    }
  };

  const handleRecomputeIntelligence = async () => {
    setRecomputing(true);
    setError(null);
    setSuccess(null);
    try {
      await api.recomputeIntelligence(activeCase.case_id);
      setConfirmRecompute(false);
      setSuccess(
        "Refreshed automated graph links, findings, contradictions, evidence gaps, and hypotheses. Manual hypotheses and saved review decisions were preserved."
      );
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to recompute case checks.");
    } finally {
      setRecomputing(false);
    }
  };

  const handleReviewAction = async (
    hypothesisId: string,
    payload: {
      action: "RETAIN" | "REJECT" | "REQUEST_EVIDENCE" | "COMMENT";
      comment?: string;
      reason?: string;
      requestedEvidence?: string;
    }
  ) => {
    setSubmitting(true);
    setError(null);
    setSuccess(null);
    try {
      const res = await api.reviewV1Hypothesis(activeCase.case_id, hypothesisId, payload);
      setPromptState(null);
      setSuccess(
        `Saved "${formatBadgeLabel(payload.action)}" on ${hypothesisId} (v${res.hypothesis.version}).`
      );
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save hypothesis review.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="space-y-6">
      <WorkspaceHeader
        activeCase={activeCase}
        title="Hypotheses"
        subtitle="Compare competing explanations against supporting and conflicting evidence without forcing a single winner."
        onRefresh={() => void load()}
        loading={loading}
        rightSlot={
          <>
            <Button
              variant="primary"
              size="sm"
              onClick={() => setShowCreateForm((v) => !v)}
            >
              <PlusCircle className="w-3.5 h-3.5" aria-hidden="true" />
              {showCreateForm ? "Close form" : "Add hypothesis"}
            </Button>
            <Button
              variant="secondary"
              size="sm"
              disabled={recomputing || evidenceItems.length === 0}
              disabledReason="Upload evidence files first to recompute automated checks."
              onClick={() => setConfirmRecompute(true)}
            >
              <RefreshCw
                className={`w-3.5 h-3.5 ${recomputing ? "animate-spin" : ""}`}
                aria-hidden="true"
              />
              Recompute checks
            </Button>
          </>
        }
      />

      <WorkspaceBanners
        error={error}
        success={success}
        onDismissError={() => setError(null)}
        onDismissSuccess={() => setSuccess(null)}
      />

      {showCreateForm && (
        <Panel
          title="Add investigator hypothesis"
          description="Investigator-authored hypotheses stay intact when automated checks are recomputed."
        >
          <form onSubmit={handleCreateHypothesis} className="space-y-4">
            <Field id="cw-hyp-title" label="Hypothesis title" required>
              <Input
                id="cw-hyp-title"
                required
                minLength={3}
                maxLength={240}
                value={newTitle}
                onChange={(e) => setNewTitle(e.target.value)}
                placeholder="e.g. Unsynchronised device clock caused apparent 1-minute location conflict"
              />
            </Field>

            <Field id="cw-hyp-desc" label="Explanation" required>
              <Textarea
                id="cw-hyp-desc"
                rows={3}
                required
                minLength={5}
                maxLength={4000}
                value={newDescription}
                onChange={(e) => setNewDescription(e.target.value)}
                placeholder="Describe the explanation and how it accounts for the recorded facts…"
              />
            </Field>

            {evidenceItems.length > 0 && (
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4 pt-2 border-t border-border text-cw-13">
                <div className="space-y-2">
                  <div className="font-medium text-ink">
                    Supporting files ({newSupportIds.length})
                  </div>
                  <div className="flex flex-wrap gap-1.5 max-h-28 overflow-y-auto">
                    {evidenceItems.map((ev) => {
                      const active = newSupportIds.includes(ev.evidence_id);
                      return (
                        <button
                          key={ev.evidence_id}
                          type="button"
                          onClick={() => toggleId(newSupportIds, ev.evidence_id, setNewSupportIds)}
                          className={`font-mono text-cw-13 px-2 py-0.5 rounded-control border transition-colors duration-150 ${
                            active
                              ? "bg-confirmed-bg text-confirmed border-confirmed-border font-medium"
                              : "bg-canvas text-ink-secondary border-border hover:border-border-control"
                          }`}
                          title={ev.original_filename}
                        >
                          {active ? "✓ " : "+ "}
                          {ev.evidence_id}
                        </button>
                      );
                    })}
                  </div>
                </div>

                <div className="space-y-2">
                  <div className="font-medium text-ink">
                    Conflicting files ({newContraIds.length})
                  </div>
                  <div className="flex flex-wrap gap-1.5 max-h-28 overflow-y-auto">
                    {evidenceItems.map((ev) => {
                      const active = newContraIds.includes(ev.evidence_id);
                      return (
                        <button
                          key={ev.evidence_id}
                          type="button"
                          onClick={() => toggleId(newContraIds, ev.evidence_id, setNewContraIds)}
                          className={`font-mono text-cw-13 px-2 py-0.5 rounded-control border transition-colors duration-150 ${
                            active
                              ? "bg-contradiction-bg text-contradiction border-contradiction-border font-medium"
                              : "bg-canvas text-ink-secondary border-border hover:border-border-control"
                          }`}
                          title={ev.original_filename}
                        >
                          {active ? "✓ " : "+ "}
                          {ev.evidence_id}
                        </button>
                      );
                    })}
                  </div>
                </div>
              </div>
            )}

            <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
              <Field id="cw-hyp-assumptions" label="Assumptions (one per line)">
                <Textarea
                  id="cw-hyp-assumptions"
                  rows={2}
                  value={newAssumptions}
                  onChange={(e) => setNewAssumptions(e.target.value)}
                />
              </Field>
              <Field id="cw-hyp-missing" label="Missing evidence (one per line)">
                <Textarea
                  id="cw-hyp-missing"
                  rows={2}
                  value={newMissing}
                  onChange={(e) => setNewMissing(e.target.value)}
                />
              </Field>
              <Field id="cw-hyp-questions" label="Open questions (one per line)">
                <Textarea
                  id="cw-hyp-questions"
                  rows={2}
                  value={newQuestions}
                  onChange={(e) => setNewQuestions(e.target.value)}
                />
              </Field>
            </div>

            <div className="flex items-center gap-2">
              <Button type="submit" variant="primary" size="sm" loading={submitting}>
                {submitting ? "Saving…" : "Save hypothesis"}
              </Button>
              <Button
                variant="secondary"
                size="sm"
                disabled={submitting}
                onClick={() => setShowCreateForm(false)}
              >
                Cancel
              </Button>
            </div>
          </form>
        </Panel>
      )}

      <WorkspaceAIInsightPanel
        caseId={activeCase.case_id}
        workspace="hypothesis_arena"
        title="Hypothesis comparison"
        onOpenEvidence={onOpenEvidence}
      />

      {loading && !arena ? (
        <LoadingCard message="Loading competing hypotheses…" />
      ) : !arena || arena.hypotheses.length === 0 ? (
        <EmptyCard
          title="No hypotheses recorded yet"
          detail="Upload and analyse case evidence to generate competing explanations, or click Add hypothesis above."
        />
      ) : (
        <div className="space-y-6">
          {(arena.sharedEvidence.length > 0 || arena.conflictingEvidence.length > 0) && (
            <Panel title="Evidence overlap across hypotheses" padded={false}>
              <div className="grid grid-cols-1 lg:grid-cols-2 divide-y lg:divide-y-0 lg:divide-x divide-border text-cw-13">
                <div className="p-5 space-y-2.5">
                  <div className="font-semibold text-ink">
                    Shared supporting files ({arena.sharedEvidence.length})
                  </div>
                  {arena.sharedEvidence.length === 0 ? (
                    <p className="text-ink-secondary">
                      No single file supports more than one hypothesis right now.
                    </p>
                  ) : (
                    <ul className="divide-y divide-border">
                      {arena.sharedEvidence.map((item) => (
                        <li
                          key={item.evidenceId}
                          className="py-2 first:pt-0 last:pb-0 flex flex-wrap items-center gap-2"
                        >
                          <EvidenceChipList
                            ids={[item.evidenceId]}
                            onOpenEvidence={onOpenEvidence}
                          />
                          <span className="font-medium text-ink">{item.title}</span>
                          <span className="text-ink-secondary">
                            ({item.sharedByHypotheses.join(", ")})
                          </span>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>

                <div className="p-5 space-y-2.5">
                  <div className="font-semibold text-ink">
                    Files supporting one and conflicting with another (
                    {arena.conflictingEvidence.length})
                  </div>
                  {arena.conflictingEvidence.length === 0 ? (
                    <p className="text-ink-secondary">
                      No file currently both supports one hypothesis and conflicts with another.
                    </p>
                  ) : (
                    <ul className="divide-y divide-border">
                      {arena.conflictingEvidence.map((item) => (
                        <li
                          key={item.evidenceId}
                          className="py-2 first:pt-0 last:pb-0 flex flex-wrap items-center gap-2"
                        >
                          <EvidenceChipList
                            ids={[item.evidenceId]}
                            onOpenEvidence={onOpenEvidence}
                          />
                          <span className="text-confirmed">
                            Supports: <span className="font-mono">{item.supports.join(", ")}</span>
                          </span>
                          <span className="text-ink-secondary">·</span>
                          <span className="text-contradiction">
                            Conflicts with:{" "}
                            <span className="font-mono">{item.contradicts.join(", ")}</span>
                          </span>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              </div>
            </Panel>
          )}

          <div className="space-y-4">
            {arena.hypotheses.map((h) => {
              const isPromptOpen = promptState?.hypothesisId === h.hypothesisId;
              return (
                <article
                  key={h.hypothesisId}
                  className="bg-surface rounded-panel border border-border p-5 space-y-4"
                >
                  <ProvenanceBlock
                    kind={hypothesisProvenance(h)}
                    reviewer={h.reviewedBy}
                    timestamp={h.reviewedAt}
                    meta={
                      <span className="text-cw-13 text-ink-secondary tabular-nums">
                        Evidence coverage:{" "}
                        <strong className="font-semibold text-ink">
                          {(h.confidence * 100).toFixed(0)}%
                        </strong>{" "}
                        <span className="text-ink-secondary">(not probability)</span>
                      </span>
                    }
                  >
                    <div className="space-y-3">
                      <div className="flex flex-wrap items-center gap-2">
                        <StatusPill status={h.status} />
                        <EpistemicBadge value={h.epistemicClass} />
                        <Badge tone="neutral">v{h.version}</Badge>
                        <span className="font-mono text-cw-13 text-ink-secondary">
                          {h.hypothesisId}
                        </span>
                      </div>

                      <div className="space-y-1">
                        <h2 className="text-cw-16 font-semibold text-ink">{h.title}</h2>
                        <p className="text-cw-14 text-ink-secondary leading-relaxed">
                          {h.narrative}
                        </p>
                      </div>

                      {h.assessmentMethodology && (
                        <p className="text-cw-13 text-ink-secondary">
                          <strong className="font-medium text-ink">Basis:</strong>{" "}
                          {h.assessmentMethodology}
                        </p>
                      )}

                      {h.rejectionReason && (
                        <p className="text-cw-13 text-contradiction">
                          <strong className="font-medium">Rejection reason:</strong>{" "}
                          {h.rejectionReason}
                        </p>
                      )}
                    </div>
                  </ProvenanceBlock>

                  {/* Two-column supporting vs conflicting evidence (no nested boxes) */}
                  <div className="pt-4 border-t border-border grid grid-cols-1 md:grid-cols-2 divide-y md:divide-y-0 md:divide-x divide-border text-cw-13">
                    <div className="pb-4 md:pb-0 md:pr-5 space-y-2">
                      <div className="font-semibold text-ink">
                        Supporting evidence ({h.supportingEvidenceIds.length})
                      </div>
                      <EvidenceChipList
                        ids={h.supportingEvidenceIds}
                        onOpenEvidence={onOpenEvidence}
                      />
                    </div>
                    <div className="pt-4 md:pt-0 md:pl-5 space-y-2">
                      <div className="font-semibold text-ink">
                        Conflicting evidence ({h.contradictingEvidenceIds.length})
                      </div>
                      <EvidenceChipList
                        ids={h.contradictingEvidenceIds}
                        onOpenEvidence={onOpenEvidence}
                      />
                    </div>
                  </div>

                  {/* Two-column assumptions vs missing evidence */}
                  <div className="pt-4 border-t border-border grid grid-cols-1 md:grid-cols-2 divide-y md:divide-y-0 md:divide-x divide-border text-cw-13">
                    <div className="pb-4 md:pb-0 md:pr-5 space-y-1.5">
                      <div className="font-semibold text-ink">
                        Assumptions ({h.assumptions.length})
                      </div>
                      {h.assumptions.length ? (
                        <ul className="list-disc pl-4 space-y-0.5 text-ink-secondary">
                          {h.assumptions.map((a, idx) => (
                            <li key={idx}>{a}</li>
                          ))}
                        </ul>
                      ) : (
                        <p className="text-ink-secondary">None listed</p>
                      )}
                    </div>
                    <div className="pt-4 md:pt-0 md:pl-5 space-y-1.5">
                      <div className="font-semibold text-ink">
                        Distinguishing or missing evidence ({h.missingEvidence.length})
                      </div>
                      {h.missingEvidence.length ? (
                        <ul className="list-disc pl-4 space-y-0.5 text-ink-secondary">
                          {h.missingEvidence.map((m, idx) => (
                            <li key={idx}>{m}</li>
                          ))}
                        </ul>
                      ) : (
                        <p className="text-ink-secondary">None listed</p>
                      )}
                    </div>
                  </div>

                  <div className="pt-3 border-t border-border flex flex-wrap items-center justify-between gap-3">
                    <div className="flex flex-wrap items-center gap-2">
                      <Button
                        variant="secondary"
                        size="sm"
                        disabled={submitting}
                        onClick={() =>
                          void handleReviewAction(h.hypothesisId, {
                            action: "RETAIN",
                            comment: "Retained for continued evaluation.",
                          })
                        }
                      >
                        <CheckCircle2 className="w-3.5 h-3.5 text-confirmed" aria-hidden="true" />
                        Retain
                      </Button>
                      <Button
                        variant="secondary"
                        size="sm"
                        disabled={submitting}
                        onClick={() =>
                          setPromptState({ hypothesisId: h.hypothesisId, action: "REQUEST_EVIDENCE" })
                        }
                      >
                        <FileSearch className="w-3.5 h-3.5 text-accent" aria-hidden="true" />
                        Request evidence
                      </Button>
                      <Button
                        variant="secondary"
                        size="sm"
                        disabled={submitting}
                        onClick={() =>
                          setPromptState({ hypothesisId: h.hypothesisId, action: "COMMENT" })
                        }
                      >
                        <MessageSquarePlus className="w-3.5 h-3.5" aria-hidden="true" />
                        Add comment
                      </Button>
                      <Button
                        variant="secondary"
                        size="sm"
                        disabled={submitting}
                        onClick={() =>
                          setPromptState({ hypothesisId: h.hypothesisId, action: "REJECT" })
                        }
                      >
                        <XCircle className="w-3.5 h-3.5 text-contradiction" aria-hidden="true" />
                        Reject
                      </Button>
                    </div>

                    <span className="text-cw-13 text-ink-secondary">
                      {h.reviewedBy ? (
                        <>
                          Reviewed by {h.reviewedBy}
                          {h.reviewedAt ? (
                            <>
                              {" · "}
                              <span className="font-mono">
                                {formatStructuredTimestamp(h.reviewedAt)}
                              </span>
                            </>
                          ) : null}
                        </>
                      ) : (
                        "Awaiting investigator decision"
                      )}
                    </span>
                  </div>

                  {isPromptOpen && promptState?.action === "REJECT" && (
                    <InlineReasonBox
                      title="Reason for rejecting this hypothesis"
                      placeholder="Cite the conflicting evidence or explain why this explanation does not hold…"
                      submitLabel="Confirm rejection"
                      danger
                      submitting={submitting}
                      onCancel={() => setPromptState(null)}
                      onSubmit={(val) =>
                        handleReviewAction(h.hypothesisId, { action: "REJECT", reason: val })
                      }
                    />
                  )}
                  {isPromptOpen && promptState?.action === "REQUEST_EVIDENCE" && (
                    <InlineReasonBox
                      title="Distinguishing or missing evidence needed"
                      placeholder="Describe the specific record needed (for example, carrier tower log or raw device clock offset)…"
                      submitLabel="Save evidence request"
                      submitting={submitting}
                      onCancel={() => setPromptState(null)}
                      onSubmit={(val) =>
                        handleReviewAction(h.hypothesisId, {
                          action: "REQUEST_EVIDENCE",
                          requestedEvidence: val,
                        })
                      }
                    />
                  )}
                  {isPromptOpen && promptState?.action === "COMMENT" && (
                    <InlineReasonBox
                      title="Investigator note"
                      placeholder="Add an observation to this hypothesis…"
                      submitLabel="Save comment"
                      submitting={submitting}
                      onCancel={() => setPromptState(null)}
                      onSubmit={(val) =>
                        handleReviewAction(h.hypothesisId, { action: "COMMENT", comment: val })
                      }
                    />
                  )}

                  <HumanReviewHistoryList
                    reviews={reviews.filter((r) => r.target_id === h.hypothesisId)}
                    label="Review history"
                  />
                </article>
              );
            })}
          </div>
        </div>
      )}

      <ConfirmDialog
        open={confirmRecompute}
        onClose={() => {
          if (!recomputing) setConfirmRecompute(false);
        }}
        onConfirm={handleRecomputeIntelligence}
        title="Recompute automated case checks"
        description={
          <>
            Refresh automated graph links, findings, contradictions, evidence gaps, and hypotheses for{" "}
            <span className="font-mono text-ink">{activeCase.case_id}</span>? Investigator-authored hypotheses and saved review decisions will be preserved.
          </>
        }
        confirmLabel="Recompute checks"
        busy={recomputing}
      />
    </div>
  );
};
