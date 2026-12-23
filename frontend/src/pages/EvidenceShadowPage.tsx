import React, { useCallback, useEffect, useState } from "react";
import { CheckCircle2, ShieldAlert, Undo2 } from "lucide-react";
import { api } from "../api";
import {
  EmptyCard,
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
  Panel,
  ProvenanceBlock,
  Select,
  type ProvenanceKind,
} from "../components/ui";
import { formatBadgeLabel, formatStructuredTimestamp } from "../formatters";
import type {
  CaseRecord,
  CaseReviewRecord,
  V1EvidenceGapItem,
  V1EvidenceShadowResponse,
} from "../types";

interface Props {
  activeCase: CaseRecord;
  onOpenEvidence: (eid: string) => void;
}

type GapReviewPrompt = {
  gapId: string;
  targetStatus: "acquired_or_resolved" | "accepted_limitation";
} | null;

function gapProvenance(g: V1EvidenceGapItem): ProvenanceKind {
  if (g.status === "acquired_or_resolved") return "confirmed";
  if (g.importance === "CRITICAL" || g.importance === "HIGH") return "contradiction";
  return "automated_review";
}

export const EvidenceShadowPage: React.FC<Props> = ({ activeCase, onOpenEvidence }) => {
  const [data, setData] = useState<V1EvidenceShadowResponse | null>(null);
  const [reviews, setReviews] = useState<CaseReviewRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);
  const [filterImportance, setFilterImportance] = useState("ALL");
  const [filterStatus, setFilterStatus] = useState("ALL");
  const [reviewPrompt, setReviewPrompt] = useState<GapReviewPrompt>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [res, revList] = await Promise.all([
        api.getV1EvidenceShadow(activeCase.case_id),
        api.listCaseReviews(activeCase.case_id, "evidence_gap").catch(() => []),
      ]);
      setData(res);
      setReviews(revList);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load evidence gaps.");
    } finally {
      setLoading(false);
    }
  }, [activeCase.case_id]);

  useEffect(() => {
    setReviewPrompt(null);
    setSuccess(null);
    setFilterImportance("ALL");
    setFilterStatus("ALL");
    void load();
  }, [load]);

  const handleGapReview = async (
    gap: V1EvidenceGapItem,
    status: "open" | "acquired_or_resolved" | "accepted_limitation",
    notes: string
  ) => {
    setSubmitting(true);
    setError(null);
    setSuccess(null);
    try {
      await api.reviewEvidenceGap(activeCase.case_id, gap.gapId, { status, notes });
      setReviewPrompt(null);
      setSuccess(`Updated ${gap.gapId} to ${formatBadgeLabel(status)}.`);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update evidence gap status.");
    } finally {
      setSubmitting(false);
    }
  };

  const filteredGaps = (data?.prioritizedGaps || []).filter(
    (g) =>
      (filterImportance === "ALL" || g.importance === filterImportance) &&
      (filterStatus === "ALL" || g.status === filterStatus)
  );

  return (
    <div className="space-y-6">
      <WorkspaceHeader
        activeCase={activeCase}
        title="Evidence gaps"
        subtitle="Track missing records, single-source dependencies, partial files, and unverified identities by priority."
        onRefresh={() => void load()}
        loading={loading}
      />

      <WorkspaceBanners
        error={error}
        success={success}
        onDismissError={() => setError(null)}
        onDismissSuccess={() => setSuccess(null)}
      />

      <div className="flex flex-wrap items-center justify-between gap-4">
        <p className="text-cw-14 text-ink">
          {data ? (
            <>
              <strong className="font-semibold tabular-nums">{data.summary.totalGaps}</strong>{" "}
              {data.summary.totalGaps === 1 ? "gap" : "gaps"} prioritised
              <span className="text-ink-secondary">
                {" · "}
                <span className="tabular-nums text-contradiction font-medium">
                  {data.summary.criticalGaps}
                </span>{" "}
                critical
                {" · "}
                <span className="tabular-nums">{data.summary.incompleteRecordsCount}</span> partial
                or limited files
                {" · "}
                <span className="tabular-nums">{data.summary.unverifiedIdentitiesCount}</span>{" "}
                unverified identities
              </span>
            </>
          ) : (
            <span className="text-ink-secondary">Checking evidence coverage…</span>
          )}
        </p>

        {data && (
          <div className="flex flex-wrap items-center gap-2.5">
            <div className="w-48">
              <Select
                aria-label="Filter gaps by priority"
                value={filterImportance}
                onChange={(e) => setFilterImportance(e.target.value)}
                className="h-9 text-cw-13"
              >
                <option value="ALL">All priorities ({data.prioritizedGaps.length})</option>
                <option value="CRITICAL">Critical</option>
                <option value="HIGH">High</option>
                <option value="MEDIUM">Medium</option>
                <option value="LOW">Low</option>
              </Select>
            </div>
            <div className="w-52">
              <Select
                aria-label="Filter gaps by status"
                value={filterStatus}
                onChange={(e) => setFilterStatus(e.target.value)}
                className="h-9 text-cw-13"
              >
                <option value="ALL">All statuses</option>
                <option value="open">Open</option>
                <option value="acquired_or_resolved">Acquired or resolved</option>
                <option value="accepted_limitation">Accepted limitation</option>
              </Select>
            </div>
          </div>
        )}
      </div>

      <WorkspaceAIInsightPanel
        caseId={activeCase.case_id}
        workspace="evidence_shadow"
        title="Evidence gap summary"
        onOpenEvidence={onOpenEvidence}
      />

      {loading && !data ? (
        <LoadingCard message="Checking evidence gaps and unverified links…" />
      ) : !data ? (
        <EmptyCard
          title="No gap analysis available"
          detail="Unable to load evidence gap analysis for this case."
        />
      ) : (
        <div className="space-y-6">
          {filteredGaps.length === 0 ? (
            <EmptyCard
              title="No evidence gaps match this view"
              detail={
                data.prioritizedGaps.length > 0
                  ? "Clear the priority or status filter above to view all detected gaps."
                  : "Upload and analyse evidence files to evaluate single-source dependencies and missing records."
              }
            />
          ) : (
            <div className="space-y-4">
              {filteredGaps.map((g) => (
                <article
                  key={g.gapId}
                  className="bg-surface rounded-panel border border-border p-5 space-y-4"
                >
                  <ProvenanceBlock
                    kind={gapProvenance(g)}
                    reviewer={g.reviewedBy}
                    timestamp={g.reviewedAt}
                    meta={
                      <span className="font-mono text-cw-13 text-ink-secondary">
                        {g.gapId} · Score {g.priorityScore.toFixed(0)}
                      </span>
                    }
                  >
                    <div className="space-y-3">
                      <div className="flex flex-wrap items-center gap-2">
                        <Badge tone="neutral">Rank #{g.priorityRank}</Badge>
                        <StatusPill status={g.importance} />
                        <StatusPill status={g.status} />
                        <Badge tone="neutral">{formatBadgeLabel(g.gapType)}</Badge>
                      </div>

                      <div className="space-y-1">
                        <h2 className="text-cw-16 font-semibold text-ink">{g.title}</h2>
                        <p className="text-cw-14 text-ink leading-relaxed">{g.whyItMatters}</p>
                      </div>

                      <p className="text-cw-13 text-ink-secondary leading-relaxed">
                        <strong className="font-medium text-ink">Recommended next step:</strong>{" "}
                        {g.nextVerification}
                      </p>

                      <div className="flex flex-wrap items-center gap-4 text-cw-13">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="text-ink-secondary">Related files:</span>
                          <EvidenceChipList
                            ids={g.relatedEvidenceIds}
                            onOpenEvidence={onOpenEvidence}
                          />
                        </div>
                        {g.affectedHypothesisIds.length > 0 && (
                          <span className="text-ink-secondary">
                            Affects hypotheses:{" "}
                            <span className="font-mono text-ink">
                              {g.affectedHypothesisIds.join(", ")}
                            </span>
                          </span>
                        )}
                      </div>
                    </div>
                  </ProvenanceBlock>

                  <div className="pt-3 border-t border-border flex flex-wrap items-center justify-between gap-3">
                    <div className="flex flex-wrap items-center gap-2">
                      <Button
                        variant="secondary"
                        size="sm"
                        disabled={submitting || g.status === "acquired_or_resolved"}
                        onClick={() =>
                          setReviewPrompt({
                            gapId: g.gapId,
                            targetStatus: "acquired_or_resolved",
                          })
                        }
                      >
                        <CheckCircle2 className="w-3.5 h-3.5 text-confirmed" aria-hidden="true" />
                        Mark resolved
                      </Button>
                      <Button
                        variant="secondary"
                        size="sm"
                        disabled={submitting || g.status === "accepted_limitation"}
                        onClick={() =>
                          setReviewPrompt({
                            gapId: g.gapId,
                            targetStatus: "accepted_limitation",
                          })
                        }
                      >
                        <ShieldAlert className="w-3.5 h-3.5 text-review" aria-hidden="true" />
                        Accept limitation
                      </Button>
                      {g.status !== "open" && (
                        <Button
                          variant="ghost"
                          size="sm"
                          disabled={submitting}
                          onClick={() =>
                            void handleGapReview(g, "open", "Reopened in Evidence gaps.")
                          }
                        >
                          <Undo2 className="w-3.5 h-3.5" aria-hidden="true" />
                          Reopen
                        </Button>
                      )}
                    </div>

                    <span className="text-cw-13 text-ink-secondary">
                      {g.reviewedBy ? (
                        <>
                          Reviewed by {g.reviewedBy}
                          {g.reviewedAt ? (
                            <>
                              {" · "}
                              <span className="font-mono">
                                {formatStructuredTimestamp(g.reviewedAt)}
                              </span>
                            </>
                          ) : null}
                        </>
                      ) : (
                        "Awaiting investigator review"
                      )}
                    </span>
                  </div>

                  {reviewPrompt?.gapId === g.gapId && (
                    <InlineReasonBox
                      title={
                        reviewPrompt.targetStatus === "acquired_or_resolved"
                          ? "Resolution or acquired record note"
                          : "Reason for accepting this limitation"
                      }
                      placeholder={
                        reviewPrompt.targetStatus === "acquired_or_resolved"
                          ? "Reference the acquired file ID or verification step…"
                          : "Explain why the missing record cannot be obtained…"
                      }
                      submitLabel={
                        reviewPrompt.targetStatus === "acquired_or_resolved"
                          ? "Confirm resolved"
                          : "Accept limitation"
                      }
                      required={reviewPrompt.targetStatus === "accepted_limitation"}
                      submitting={submitting}
                      onCancel={() => setReviewPrompt(null)}
                      onSubmit={(val) =>
                        handleGapReview(
                          g,
                          reviewPrompt.targetStatus,
                          val || "Marked resolved in Evidence gaps."
                        )
                      }
                    />
                  )}

                  <HumanReviewHistoryList
                    reviews={reviews.filter((r) => r.target_id === g.gapId)}
                    label="Review history"
                  />
                </article>
              ))}
            </div>
          )}

          {/* Bottom two-column breakdown on one clean divided surface */}
          <Panel title="Incomplete files and unverified identities" padded={false}>
            <div className="grid grid-cols-1 lg:grid-cols-2 divide-y lg:divide-y-0 lg:divide-x divide-border text-cw-13">
              <div className="p-5 space-y-3">
                <div className="font-semibold text-ink">
                  Partial or limited files ({data.incompleteEvidence.length})
                </div>
                {data.incompleteEvidence.length === 0 ? (
                  <p className="text-ink-secondary">
                    All case files completed extraction with no recorded limitations.
                  </p>
                ) : (
                  <div className="divide-y divide-border max-h-72 overflow-y-auto">
                    {data.incompleteEvidence.map((ev) => (
                      <div key={ev.evidenceId} className="py-3 first:pt-0 last:pb-0 space-y-1.5">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="flex items-center gap-2">
                            <EvidenceChipList
                              ids={[ev.evidenceId]}
                              onOpenEvidence={onOpenEvidence}
                            />
                            <span className="font-medium text-ink">{ev.title}</span>
                          </div>
                          <StatusPill status={ev.status} />
                        </div>
                        {ev.missingFields.length > 0 && (
                          <p className="text-ink-secondary">
                            Limitations: {ev.missingFields.join("; ")}
                          </p>
                        )}
                      </div>
                    ))}
                  </div>
                )}
              </div>

              <div className="p-5 space-y-3">
                <div className="font-semibold text-ink">
                  Single-source or unverified entities ({data.unverifiedEntities.length})
                </div>
                {data.unverifiedEntities.length === 0 ? (
                  <p className="text-ink-secondary">
                    No unverified entity links flagged in this case.
                  </p>
                ) : (
                  <div className="divide-y divide-border max-h-72 overflow-y-auto">
                    {data.unverifiedEntities.slice(0, 25).map((ent) => (
                      <div key={ent.entityId} className="py-3 first:pt-0 last:pb-0 space-y-1.5">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="flex items-center gap-2">
                            <Badge tone="neutral">{formatBadgeLabel(ent.entityType)}</Badge>
                            <span className="font-medium text-ink">{ent.label}</span>
                          </div>
                          <StatusPill status={ent.verificationStatus} />
                        </div>
                        <p className="text-ink-secondary">{ent.notes}</p>
                        <EvidenceChipList
                          ids={ent.supportingEvidenceIds}
                          onOpenEvidence={onOpenEvidence}
                        />
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>
          </Panel>
        </div>
      )}
    </div>
  );
};
