import React, { useCallback, useEffect, useState } from "react";
import { AlertTriangle, CheckCircle2, Info, SearchCheck, XCircle } from "lucide-react";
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
import type { CaseRecord, CaseReviewRecord, V1ChallengeItem, V1DevilsAdvocateResponse } from "../types";

interface Props {
  activeCase: CaseRecord;
  onOpenEvidence: (eid: string) => void;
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
      setError(err instanceof Error ? err.message : "Failed to load Devil's Advocate challenges.");
    } finally {
      setLoading(false);
    }
  }, [activeCase.case_id]);

  useEffect(() => {
    setRejectTarget(null);
    setSuccess(null);
    setFilterStatus("ALL");
    setFilterType("ALL");
    load();
  }, [load]);

  const handleReview = async (ch: V1ChallengeItem, status: "ACCEPTED" | "REJECTED" | "REQUIRES_VERIFICATION", reason?: string) => {
    setSubmitting(true);
    setError(null);
    setSuccess(null);
    try {
      await api.reviewV1Challenge(activeCase.case_id, ch.challengeId, {
        status,
        reason,
        comment: reason || `Marked ${status} in Devil's Advocate workspace.`,
      });
      setRejectTarget(null);
      setSuccess(`Challenge ${ch.challengeId} marked ${status}.`);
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
    (ch) => (filterStatus === "ALL" || ch.status === filterStatus) && (filterType === "ALL" || ch.challengeType === filterType)
  );

  return (
    <div className="space-y-5">
      <WorkspaceHeader
        activeCase={activeCase}
        title="Devil's Advocate Workspace"
        subtitle="Systematic adversarial challenges against unsupported assumptions, single-source dependencies, weak entity links, and disconfirming evidence."
        onRefresh={load}
        loading={loading}
        rightSlot={
          data && (
            <div className="flex flex-wrap gap-2">
              <select aria-label="Filter by challenge status" value={filterStatus} onChange={(e) => setFilterStatus(e.target.value)} className="px-3 py-2 text-xs cw-input-dark">
                <option value="ALL">All Statuses ({data.totalChallenges})</option>
                <option value="OPEN">OPEN ({data.byStatus.OPEN || 0})</option>
                <option value="ACCEPTED">ACCEPTED ({data.byStatus.ACCEPTED || 0})</option>
                <option value="REQUIRES_VERIFICATION">REQUIRES_VERIFICATION ({data.byStatus.REQUIRES_VERIFICATION || 0})</option>
                <option value="REJECTED">REJECTED ({data.byStatus.REJECTED || 0})</option>
              </select>
              <select aria-label="Filter by challenge type" value={filterType} onChange={(e) => setFilterType(e.target.value)} className="px-3 py-2 text-xs cw-input-dark">
                <option value="ALL">All Categories</option>
                {challengeTypes.map((t) => (
                  <option key={t} value={t}>{t} ({data.byType[t]})</option>
                ))}
              </select>
            </div>
          )
        }
      />

      <WorkspaceBanners error={error} success={success} onDismissError={() => setError(null)} onDismissSuccess={() => setSuccess(null)} />

      <div className="p-3 rounded-xl bg-blue-950/25 border border-blue-500/35 text-xs text-blue-200 flex items-start gap-2">
        <Info className="w-4 h-4 shrink-0 mt-0.5 text-blue-300" />
        <span>
          <b>Provenance Note:</b> Challenge IDs (<code className="text-cyan-300">CHL-*</code>) may regenerate if full evidence re-analysis is triggered cleanly on the backend, while review status is matched by challenge category and target. Refresh if new evidence is uploaded.
        </span>
      </div>

      <WorkspaceAIInsightPanel caseId={activeCase.case_id} workspace="devils_advocate" title="Devil's Advocate — Local AI Alternative Explanations" onOpenEvidence={onOpenEvidence} />

      {loading && !data ? (
        <LoadingCard message="Loading adversarial challenges..." />
      ) : filtered.length === 0 ? (
        <EmptyCard title="No Challenges Match Current Filters" detail="Try clearing your status/category filter or upload and analyse case evidence first." />
      ) : (
        <div className="space-y-4">
          {filtered.map((ch) => (
            <div key={ch.challengeId} className="bg-[#101929] rounded-2xl border border-[#1f2f47] p-5 space-y-3">
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div className="space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <StatusPill status={ch.severity} />
                    <span className="font-mono text-[11px] px-2 py-0.5 rounded bg-[#090f1a] border border-[#2d415f] text-slate-300">{ch.challengeType}</span>
                    <StatusPill status={ch.status} />
                    <EpistemicBadge value={ch.epistemicClass} />
                  </div>
                  <h2 className="text-base font-semibold text-slate-100 flex items-center gap-2">
                    <AlertTriangle className="w-4 h-4 text-amber-400 shrink-0" />
                    {ch.title}
                  </h2>
                </div>
                <span className="font-mono text-[11px] text-slate-500">{ch.challengeId}</span>
              </div>

              <p className="text-xs text-slate-200 leading-relaxed">{ch.description}</p>

              {ch.alternativeExplanation && (
                <div className="p-3 rounded-xl bg-[#0c1320] border border-[#1f2f47] text-xs text-slate-300">
                  <b className="text-slate-100">Alternative Explanation: </b>{ch.alternativeExplanation}
                </div>
              )}

              <div className="flex flex-wrap items-center gap-4 text-xs">
                <div className="flex items-center gap-2">
                  <span className="text-slate-400">Associated Evidence:</span>
                  <EvidenceChipList ids={ch.associatedEvidenceIds} onOpenEvidence={onOpenEvidence} />
                </div>
                {ch.targetId && (
                  <span className="text-slate-400">Target: <code className="text-slate-200">{ch.targetType} / {ch.targetId}</code></span>
                )}
              </div>

              {ch.recommendedVerification.length > 0 && (
                <div className="text-xs">
                  <div className="font-semibold text-slate-300 mb-1">Questions for Investigator Verification:</div>
                  <ul className="list-disc pl-4 space-y-0.5 text-slate-400">
                    {ch.recommendedVerification.map((q, i) => <li key={i}>{q}</li>)}
                  </ul>
                </div>
              )}

              {ch.resolutionReason && (
                <div className="p-2.5 rounded-lg bg-[#090f1a] border border-[#2d415f] text-xs text-slate-200">
                  <b>Investigator Resolution Note:</b> {ch.resolutionReason}
                </div>
              )}

              <div className="text-[11px] text-slate-400">
                {ch.reviewedBy ? `Last reviewed by ${ch.reviewedBy}${ch.reviewedAt ? ` · ${new Date(ch.reviewedAt).toLocaleString()}` : ""}` : "Awaiting investigator review"}
              </div>

              <div className="pt-2 border-t border-[#1f2f47] flex flex-wrap gap-2">
                <button type="button" disabled={submitting} onClick={() => handleReview(ch, "ACCEPTED")} className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg text-xs font-medium bg-teal-600 hover:bg-teal-500 text-white disabled:opacity-50">
                  <CheckCircle2 className="w-3.5 h-3.5" /> Accept Challenge
                </button>
                <button type="button" disabled={submitting} onClick={() => handleReview(ch, "REQUIRES_VERIFICATION")} className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg text-xs font-medium bg-amber-600 hover:bg-amber-500 text-white disabled:opacity-50">
                  <SearchCheck className="w-3.5 h-3.5" /> Requires Verification
                </button>
                <button type="button" disabled={submitting} onClick={() => setRejectTarget(ch.challengeId)} className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg text-xs font-medium bg-rose-600 hover:bg-rose-500 text-white disabled:opacity-50">
                  <XCircle className="w-3.5 h-3.5" /> Reject (Reason Required)
                </button>
              </div>

              {rejectTarget === ch.challengeId && (
                <InlineReasonBox title="Mandatory Reason for Rejecting Challenge" placeholder="Explain why this adversarial challenge is inapplicable or already mitigated..." submitLabel="Confirm Rejection" danger submitting={submitting} onCancel={() => setRejectTarget(null)} onSubmit={(val) => handleReview(ch, "REJECTED", val)} />
              )}
              <HumanReviewHistoryList reviews={reviews.filter((r) => r.target_id === ch.challengeId)} label="Challenge Review History" />
            </div>
          ))}
        </div>
      )}
    </div>
  );
};
