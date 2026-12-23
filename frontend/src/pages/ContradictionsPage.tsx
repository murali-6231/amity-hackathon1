import React, { useCallback, useEffect, useState } from "react";
import { CheckCircle2, Clock, XCircle } from "lucide-react";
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
import { Badge, Button, Checkbox, ProvenanceBlock, Select, type ProvenanceKind } from "../components/ui";
import { formatBadgeLabel, formatStructuredTimestamp } from "../formatters";
import type {
  CaseRecord,
  CaseReviewRecord,
  V1ContradictionExplorerResponse,
  V1ContradictionItem,
} from "../types";

interface Props {
  activeCase: CaseRecord;
  onOpenEvidence: (eid: string) => void;
}

function getContradictionProvenance(item: V1ContradictionItem): ProvenanceKind {
  if (item.status === "RESOLVED") return "confirmed";
  if (item.status === "DISMISSED") return "rejected";
  if (item.status === "UNDER_REVIEW") return "automated_review";
  return "contradiction";
}

export const ContradictionsPage: React.FC<Props> = ({ activeCase, onOpenEvidence }) => {
  const [data, setData] = useState<V1ContradictionExplorerResponse | null>(null);
  const [reviews, setReviews] = useState<CaseReviewRecord[]>([]);
  const [includeFormattingOnly, setIncludeFormattingOnly] = useState(false);
  const [filterStatus, setFilterStatus] = useState("ALL");
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);
  const [dismissTarget, setDismissTarget] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [res, revList] = await Promise.all([
        api.getV1Contradictions(activeCase.case_id, includeFormattingOnly),
        api.listCaseReviews(activeCase.case_id, "contradiction").catch(() => []),
      ]);
      setData(res);
      setReviews(revList);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load contradictions.");
    } finally {
      setLoading(false);
    }
  }, [activeCase.case_id, includeFormattingOnly]);

  useEffect(() => {
    setDismissTarget(null);
    setSuccess(null);
    setFilterStatus("ALL");
    void load();
  }, [load]);

  const handleReview = async (
    ctr: V1ContradictionItem,
    status: "UNDER_REVIEW" | "RESOLVED" | "DISMISSED",
    reason?: string
  ) => {
    setSubmitting(true);
    setError(null);
    setSuccess(null);
    try {
      await api.reviewV1Contradiction(activeCase.case_id, ctr.contradictionId, {
        status,
        reason,
        comment: reason || `Updated to ${status}.`,
      });
      setDismissTarget(null);
      setSuccess(`Updated ${ctr.contradictionId} to ${formatBadgeLabel(status)}.`);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update contradiction status.");
    } finally {
      setSubmitting(false);
    }
  };

  const shown = data
    ? data.contradictions.filter((c) => filterStatus === "ALL" || c.status === filterStatus)
    : [];

  return (
    <div className="space-y-6">
      <WorkspaceHeader
        activeCase={activeCase}
        title="Contradictions"
        subtitle="Compare conflicting timestamps, locations, and statements across evidence files."
        onRefresh={load}
        loading={loading}
      />

      <WorkspaceBanners
        error={error}
        success={success}
        onDismissError={() => setError(null)}
        onDismissSuccess={() => setSuccess(null)}
      />

      {/* Single summary line + filter controls replacing the three large stat cards */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <p className="text-cw-14 text-ink">
          {data ? (
            <>
              <strong className="font-semibold tabular-nums">{data.substantiveCount}</strong>{" "}
              {data.substantiveCount === 1 ? "conflict" : "conflicts"} detected
              <span className="text-ink-secondary">
                {" · "}
                <span className="tabular-nums">{data.formattingOnlyFilteredCount}</span> timezone or format{" "}
                {data.formattingOnlyFilteredCount === 1 ? "difference" : "differences"} filtered
                {" · "}
                Showing <span className="tabular-nums font-medium text-ink">{shown.length}</span>
              </span>
            </>
          ) : (
            <span className="text-ink-secondary">Checking records for conflicting details…</span>
          )}
        </p>

        <div className="flex flex-wrap items-center gap-4">
          <div className="w-44">
            <label htmlFor="cw-ctr-status-filter" className="sr-only">
              Filter contradictions by status
            </label>
            <Select
              id="cw-ctr-status-filter"
              value={filterStatus}
              onChange={(e) => setFilterStatus(e.target.value)}
              className="h-9 text-cw-13"
            >
              <option value="ALL">All statuses</option>
              <option value="UNRESOLVED">Unresolved</option>
              <option value="UNDER_REVIEW">Under review</option>
              <option value="RESOLVED">Resolved</option>
              <option value="DISMISSED">Dismissed</option>
            </Select>
          </div>

          <Checkbox
            id="cw-ctr-show-formatting"
            checked={includeFormattingOnly}
            onChange={(e) => setIncludeFormattingOnly(e.target.checked)}
            label={`Show timezone and format checks (${data?.formattingOnlyFilteredCount ?? 0})`}
          />
        </div>
      </div>

      <WorkspaceAIInsightPanel
        caseId={activeCase.case_id}
        workspace="contradictions"
        title="Conflict summary"
        onOpenEvidence={onOpenEvidence}
      />

      {loading && !data ? (
        <LoadingCard message="Loading detected contradictions…" />
      ) : shown.length === 0 ? (
        <EmptyCard
          title="No contradictions to show"
          detail={
            filterStatus !== "ALL"
              ? `No contradictions currently have status "${formatBadgeLabel(filterStatus)}". Switch to All statuses above to view every entry.`
              : data && data.formattingOnlyFilteredCount > 0
                ? `${data.formattingOnlyFilteredCount} timezone or formatting differences were hidden. Check "Show timezone and format checks" above to inspect them.`
                : "No conflicting timestamps, locations, statements, or identifier records were detected in this case."
          }
        />
      ) : (
        <div className="space-y-4">
          {shown.map((c) => {
            const provKind = getContradictionProvenance(c);
            const isMachineLead =
              c.sourceType === "machine_transcript" ||
              c.sourceType === "video_frame_ocr" ||
              c.category === "TRANSCRIPT_STATEMENT_CONFLICT";

            return (
              <article
                key={c.contradictionId}
                className="bg-surface rounded-panel border border-border p-5 space-y-4"
              >
                <ProvenanceBlock
                  kind={provKind}
                  reviewer={c.reviewedBy}
                  timestamp={c.reviewedAt}
                  meta={
                    <span className="font-mono text-cw-13 text-ink-secondary">
                      {c.contradictionId}
                    </span>
                  }
                >
                  <div className="space-y-3">
                    <div className="flex flex-wrap items-center gap-2">
                      <StatusPill status={c.severity} />
                      <StatusPill status={c.status} />
                      <Badge tone="neutral">{formatBadgeLabel(c.category)}</Badge>
                      <EpistemicBadge value={c.epistemicClass} />
                      {isMachineLead && (
                        <Badge tone="review" dashed>
                          Unverified {c.sourceType === "video_frame_ocr" ? "video OCR" : "transcript"} lead
                        </Badge>
                      )}
                      {c.isFormattingOnly && (
                        <Badge tone="neutral">Timezone or format difference</Badge>
                      )}
                    </div>

                    <div className="space-y-1">
                      <h2 className="text-cw-16 font-semibold text-ink">{c.title}</h2>
                      <p className="text-cw-14 text-ink-secondary leading-relaxed">
                        {c.description}
                      </p>
                    </div>
                  </div>
                </ProvenanceBlock>

                {/* Side A and Side B: two columns separated by a thin line, stacked on narrow screens (no nested boxes) */}
                <div className="pt-4 border-t border-border grid grid-cols-1 md:grid-cols-2 divide-y md:divide-y-0 md:divide-x divide-border">
                  <div className="pb-4 md:pb-0 md:pr-5 space-y-2">
                    <div className="text-cw-13 font-semibold text-ink">{c.sideA.label}</div>
                    <p className="text-cw-13 text-ink-secondary leading-relaxed">
                      {c.sideA.detail}
                    </p>
                    <EvidenceChipList ids={c.sideA.evidenceIds} onOpenEvidence={onOpenEvidence} />
                  </div>
                  <div className="pt-4 md:pt-0 md:pl-5 space-y-2">
                    <div className="text-cw-13 font-semibold text-ink">{c.sideB.label}</div>
                    <p className="text-cw-13 text-ink-secondary leading-relaxed">
                      {c.sideB.detail}
                    </p>
                    <EvidenceChipList ids={c.sideB.evidenceIds} onOpenEvidence={onOpenEvidence} />
                  </div>
                </div>

                {c.resolutionReason && (
                  <div className="pt-3 border-t border-border text-cw-13 text-ink">
                    <span className="font-semibold">Review note:</span>{" "}
                    <span className="text-ink-secondary">{c.resolutionReason}</span>
                  </div>
                )}

                <div className="pt-3 border-t border-border flex flex-wrap items-center justify-between gap-3">
                  <div className="flex flex-wrap items-center gap-2">
                    <Button
                      variant="secondary"
                      size="sm"
                      disabled={submitting}
                      onClick={() => void handleReview(c, "UNDER_REVIEW")}
                    >
                      <Clock className="w-3.5 h-3.5 text-review" aria-hidden="true" />
                      Under review
                    </Button>
                    <Button
                      variant="secondary"
                      size="sm"
                      disabled={submitting}
                      onClick={() => void handleReview(c, "RESOLVED")}
                    >
                      <CheckCircle2 className="w-3.5 h-3.5 text-confirmed" aria-hidden="true" />
                      Mark resolved
                    </Button>
                    <Button
                      variant="secondary"
                      size="sm"
                      disabled={submitting}
                      onClick={() => setDismissTarget(c.contradictionId)}
                    >
                      <XCircle className="w-3.5 h-3.5 text-contradiction" aria-hidden="true" />
                      Dismiss
                    </Button>
                  </div>

                  <span className="text-cw-13 text-ink-secondary">
                    {c.reviewedBy ? (
                      <>
                        Reviewed by {c.reviewedBy}
                        {c.reviewedAt ? (
                          <>
                            {" · "}
                            <span className="font-mono">
                              {formatStructuredTimestamp(c.reviewedAt)}
                            </span>
                          </>
                        ) : null}
                      </>
                    ) : (
                      "Awaiting investigator review"
                    )}
                  </span>
                </div>

                {dismissTarget === c.contradictionId && (
                  <InlineReasonBox
                    title="Reason for dismissing this contradiction"
                    placeholder="Explain why these records are compatible or reflect a formatting difference…"
                    submitLabel="Confirm dismissal"
                    danger
                    submitting={submitting}
                    onCancel={() => setDismissTarget(null)}
                    onSubmit={(val) => handleReview(c, "DISMISSED", val)}
                  />
                )}

                <HumanReviewHistoryList
                  reviews={reviews.filter((r) => r.target_id === c.contradictionId)}
                  label="Review history"
                />
              </article>
            );
          })}
        </div>
      )}
    </div>
  );
};
