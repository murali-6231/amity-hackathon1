import React, { useCallback, useEffect, useState } from "react";
import { CheckCircle2, SearchCheck, XCircle } from "lucide-react";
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
import { Badge, Button, ProvenanceBlock, Select, type ProvenanceKind } from "../components/ui";
import { formatBadgeLabel, formatStructuredTimestamp } from "../formatters";
import type {
  CaseRecord,
  CaseReviewRecord,
  V1ChallengeItem,
  V1DevilsAdvocateResponse,
} from "../types";

interface Props {
  activeCase: CaseRecord;
  onOpenEvidence: (eid: string) => void;
}

function challengeProvenance(ch: V1ChallengeItem): ProvenanceKind {
  if (ch.status === "ACCEPTED") return "confirmed";
  if (ch.status === "REJECTED") return "rejected";
  return "automated_review";
}

export const DevilsAdvocatePage: React.FC<Props> = ({ activeCase, onOpenEvidence }) => {
  const [data, setData] = useState<V1DevilsAdvocateResponse | null>(null);
  const [reviews, setReviews] = useState<CaseReviewRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);
  const [filterStatus, setFilterStatus] = useState("ALL");
  const [filterType, setFilterType] = useState("ALL");
  const [rejectTarget, setRejectTarget] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [res, revList] = await Promise.all([
        api.getV1DevilsAdvocate(activeCase.case_id),
        api.listCaseReviews(activeCase.case_id, "challenge").catch(() => []),
      ]);
      setData(res);
      setReviews(revList);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load challenges.");
    } finally {
      setLoading(false);
    }
  }, [activeCase.case_id]);

  useEffect(() => {
    setRejectTarget(null);
    setSuccess(null);
    setFilterStatus("ALL");
    setFilterType("ALL");
    void load();
  }, [load]);

  const handleReview = async (
    ch: V1ChallengeItem,
    status: "ACCEPTED" | "REJECTED" | "REQUIRES_VERIFICATION",
    reason?: string
  ) => {
    setSubmitting(true);
    setError(null);
    setSuccess(null);
    try {
      await api.reviewV1Challenge(activeCase.case_id, ch.challengeId, {
        status,
        reason,
        comment: reason || `Marked ${status}.`,
      });
      setRejectTarget(null);
      setSuccess(`Updated ${ch.challengeId} to ${formatBadgeLabel(status)}.`);
      await load();
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Failed to update challenge.";
      setError(`${msg} Refreshing latest challenge list.`);
      await load();
    } finally {
      setSubmitting(false);
    }
  };

  const challengeTypes = data ? Object.keys(data.byType).sort() : [];
  const filtered = (data?.challenges || []).filter(
    (ch) =>
      (filterStatus === "ALL" || ch.status === filterStatus) &&
      (filterType === "ALL" || ch.challengeType === filterType)
  );

  return (
    <div className="space-y-6">
      <WorkspaceHeader
        activeCase={activeCase}
        title="Challenges"
        subtitle="Review single-source dependencies, unverified assumptions, and alternative explanations."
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
              Showing <strong className="font-semibold tabular-nums">{filtered.length}</strong> of{" "}
              <span className="tabular-nums">{data.totalChallenges}</span>{" "}
              {data.totalChallenges === 1 ? "challenge" : "challenges"}
              <span className="text-ink-secondary">
                {" · "}
                <span className="tabular-nums">{data.byStatus.OPEN || 0}</span> open,{" "}
                <span className="tabular-nums">{data.byStatus.ACCEPTED || 0}</span> accepted,{" "}
                <span className="tabular-nums">{data.byStatus.REQUIRES_VERIFICATION || 0}</span>{" "}
                needing verification,{" "}
                <span className="tabular-nums">{data.byStatus.REJECTED || 0}</span> rejected
              </span>
            </>
          ) : (
            <span className="text-ink-secondary">Loading challenge counts…</span>
          )}
        </p>

        {data && (
          <div className="flex flex-wrap items-center gap-2.5">
            <div className="w-52">
              <Select
                aria-label="Filter by challenge status"
                value={filterStatus}
                onChange={(e) => setFilterStatus(e.target.value)}
                className="h-9 text-cw-13"
              >
                <option value="ALL">All statuses ({data.totalChallenges})</option>
                <option value="OPEN">Open ({data.byStatus.OPEN || 0})</option>
                <option value="ACCEPTED">Accepted ({data.byStatus.ACCEPTED || 0})</option>
                <option value="REQUIRES_VERIFICATION">
                  Needs verification ({data.byStatus.REQUIRES_VERIFICATION || 0})
                </option>
                <option value="REJECTED">Rejected ({data.byStatus.REJECTED || 0})</option>
              </Select>
            </div>
            <div className="w-56">
              <Select
                aria-label="Filter by challenge category"
                value={filterType}
                onChange={(e) => setFilterType(e.target.value)}
                className="h-9 text-cw-13"
              >
                <option value="ALL">All categories</option>
                {challengeTypes.map((t) => (
                  <option key={t} value={t}>
                    {formatBadgeLabel(t)} ({data.byType[t]})
                  </option>
                ))}
              </Select>
            </div>
          </div>
        )}
      </div>

      <WorkspaceAIInsightPanel
        caseId={activeCase.case_id}
        workspace="devils_advocate"
        title="Challenge summary"
        onOpenEvidence={onOpenEvidence}
      />

      {loading && !data ? (
        <LoadingCard message="Loading challenges…" />
      ) : filtered.length === 0 ? (
        <EmptyCard
          title="No challenges match this view"
          detail="Clear the status or category filter above, or upload and analyse case evidence first."
        />
      ) : (
        <div className="space-y-4">
          {filtered.map((ch) => (
            <article
              key={ch.challengeId}
              className="bg-surface rounded-panel border border-border p-5 space-y-4"
            >
              <ProvenanceBlock
                kind={challengeProvenance(ch)}
                reviewer={ch.reviewedBy}
                timestamp={ch.reviewedAt}
                meta={
                  <span className="font-mono text-cw-13 text-ink-secondary">{ch.challengeId}</span>
                }
              >
                <div className="space-y-3">
                  <div className="flex flex-wrap items-center gap-2">
                    <StatusPill status={ch.severity} />
                    <StatusPill status={ch.status} />
                    <Badge tone="neutral">{formatBadgeLabel(ch.challengeType)}</Badge>
                    <EpistemicBadge value={ch.epistemicClass} />
                  </div>

                  <div className="space-y-1">
                    <h2 className="text-cw-16 font-semibold text-ink">{ch.title}</h2>
                    <p className="text-cw-14 text-ink leading-relaxed">{ch.description}</p>
                  </div>

                  {ch.alternativeExplanation && (
                    <p className="text-cw-13 text-ink-secondary leading-relaxed">
                      <strong className="font-medium text-ink">Alternative explanation:</strong>{" "}
                      {ch.alternativeExplanation}
                    </p>
                  )}

                  <div className="flex flex-wrap items-center gap-4 text-cw-13">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-ink-secondary">Linked files:</span>
                      <EvidenceChipList
                        ids={ch.associatedEvidenceIds}
                        onOpenEvidence={onOpenEvidence}
                      />
                    </div>
                    {ch.targetId && (
                      <span className="text-ink-secondary">
                        Target:{" "}
                        <span className="font-mono text-ink">
                          {formatBadgeLabel(ch.targetType)} · {ch.targetId}
                        </span>
                      </span>
                    )}
                  </div>

                  {ch.recommendedVerification.length > 0 && (
                    <div className="space-y-1 text-cw-13">
                      <div className="font-medium text-ink">Suggested verification checks</div>
                      <ul className="list-disc pl-4 space-y-0.5 text-ink-secondary">
                        {ch.recommendedVerification.map((q, i) => (
                          <li key={i}>{q}</li>
                        ))}
                      </ul>
                    </div>
                  )}

                  {ch.resolutionReason && (
                    <p className="text-cw-13 text-ink-secondary">
                      <strong className="font-medium text-ink">Review note:</strong>{" "}
                      {ch.resolutionReason}
                    </p>
                  )}
                </div>
              </ProvenanceBlock>

              <div className="pt-3 border-t border-border flex flex-wrap items-center justify-between gap-3">
                <div className="flex flex-wrap items-center gap-2">
                  <Button
                    variant="secondary"
                    size="sm"
                    disabled={submitting}
                    onClick={() => void handleReview(ch, "ACCEPTED")}
                  >
                    <CheckCircle2 className="w-3.5 h-3.5 text-confirmed" aria-hidden="true" />
                    Accept challenge
                  </Button>
                  <Button
                    variant="secondary"
                    size="sm"
                    disabled={submitting}
                    onClick={() => void handleReview(ch, "REQUIRES_VERIFICATION")}
                  >
                    <SearchCheck className="w-3.5 h-3.5 text-review" aria-hidden="true" />
                    Needs verification
                  </Button>
                  <Button
                    variant="secondary"
                    size="sm"
                    disabled={submitting}
                    onClick={() => setRejectTarget(ch.challengeId)}
                  >
                    <XCircle className="w-3.5 h-3.5 text-contradiction" aria-hidden="true" />
                    Reject
                  </Button>
                </div>

                <span className="text-cw-13 text-ink-secondary">
                  {ch.reviewedBy ? (
                    <>
                      Reviewed by {ch.reviewedBy}
                      {ch.reviewedAt ? (
                        <>
                          {" · "}
                          <span className="font-mono">
                            {formatStructuredTimestamp(ch.reviewedAt)}
                          </span>
                        </>
                      ) : null}
                    </>
                  ) : (
                    "Awaiting investigator review"
                  )}
                </span>
              </div>

              {rejectTarget === ch.challengeId && (
                <InlineReasonBox
                  title="Reason for rejecting this challenge"
                  placeholder="Explain why this challenge does not apply or has already been addressed…"
                  submitLabel="Confirm rejection"
                  danger
                  submitting={submitting}
                  onCancel={() => setRejectTarget(null)}
                  onSubmit={(val) => handleReview(ch, "REJECTED", val)}
                />
              )}

              <HumanReviewHistoryList
                reviews={reviews.filter((r) => r.target_id === ch.challengeId)}
                label="Review history"
              />
            </article>
          ))}
        </div>
      )}
    </div>
  );
};
