import React, { useCallback, useEffect, useState } from "react";
import { CheckCircle2, Clock, GitFork, XCircle } from "lucide-react";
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
import type { CaseRecord, CaseReviewRecord, V1ContradictionExplorerResponse, V1ContradictionItem } from "../types";

interface Props {
  activeCase: CaseRecord;
  onOpenEvidence: (eid: string) => void;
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
    load();
  }, [load]);

  const handleReview = async (ctr: V1ContradictionItem, status: "UNDER_REVIEW" | "RESOLVED" | "DISMISSED", reason?: string) => {
    setSubmitting(true);
    setError(null);
    setSuccess(null);
    try {
      await api.reviewV1Contradiction(activeCase.case_id, ctr.contradictionId, {
        status,
        reason,
        comment: reason || `Updated to ${status} in Contradiction Explorer.`,
      });
      setDismissTarget(null);
      setSuccess(`Contradiction ${ctr.contradictionId} updated to ${status}.`);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update contradiction status.");
    } finally {
      setSubmitting(false);
    }
  };

  const shown = data ? data.contradictions.filter((c) => filterStatus === "ALL" || c.status === filterStatus) : [];

  return (
    <div className="space-y-5">
      <WorkspaceHeader
        activeCase={activeCase}
        title="Contradiction Explorer"
        subtitle="Side-by-side comparison of substantive cross-evidence conflicts, isolating pure timezone and identifier formatting noise."
        onRefresh={load}
        loading={loading}
        rightSlot={
          <div className="flex flex-wrap items-center gap-2">
            <select aria-label="Filter contradictions by status" value={filterStatus} onChange={(e) => setFilterStatus(e.target.value)} className="px-3 py-2 text-xs cw-input-dark">
              <option value="ALL">All Statuses</option>
              <option value="UNRESOLVED">UNRESOLVED</option>
              <option value="UNDER_REVIEW">UNDER_REVIEW</option>
              <option value="RESOLVED">RESOLVED</option>
              <option value="DISMISSED">DISMISSED</option>
            </select>
            <label className="inline-flex items-center gap-2 px-3 py-2 rounded-lg border border-[#2d415f] bg-[#162236] text-xs text-slate-200 cursor-pointer">
              <input type="checkbox" checked={includeFormattingOnly} onChange={(e) => setIncludeFormattingOnly(e.target.checked)} />
              <span>Show formatting/TZ checks ({data?.formattingOnlyFilteredCount ?? 0} filtered)</span>
            </label>
          </div>
        }
      />

      <WorkspaceBanners error={error} success={success} onDismissError={() => setError(null)} onDismissSuccess={() => setSuccess(null)} />

      <WorkspaceAIInsightPanel caseId={activeCase.case_id} workspace="contradictions" title="Contradiction Explorer — Local AI Conflict Analysis" onOpenEvidence={onOpenEvidence} />

      {data && (
        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          <div className="bg-[#101929] rounded-xl border border-[#1f2f47] p-4">
            <div className="text-xs text-slate-400">Substantive Conflicts</div>
            <div className="text-2xl font-bold font-mono text-rose-300 mt-1">{data.substantiveCount}</div>
          </div>
          <div className="bg-[#101929] rounded-xl border border-[#1f2f47] p-4">
            <div className="text-xs text-slate-400">Timezone / Format Noise Filtered</div>
            <div className="text-2xl font-bold font-mono text-slate-200 mt-1">{data.formattingOnlyFilteredCount}</div>
          </div>
          <div className="bg-[#101929] rounded-xl border border-[#1f2f47] p-4">
            <div className="text-xs text-slate-400">Currently Shown</div>
            <div className="text-2xl font-bold font-mono text-cyan-300 mt-1">{shown.length}</div>
          </div>
        </div>
      )}

      {loading && !data ? (
        <LoadingCard message="Loading detected contradictions..." />
      ) : shown.length === 0 ? (
        <EmptyCard
          title="No Matching Contradictions Shown"
          detail={
            filterStatus !== "ALL"
              ? `No contradictions currently have status '${filterStatus}'. Clear the status filter above to see all entries.`
              : data && data.formattingOnlyFilteredCount > 0
                ? `${data.formattingOnlyFilteredCount} timezone/formatting differences were filtered out. Toggle the checkbox above to inspect them.`
                : "No conflicting timestamps, amounts, statements, or identifier ownership records detected for this case."
          }
        />
      ) : (
        <div className="space-y-4">
          {shown.map((c) => (
            <div key={c.contradictionId} className="bg-[#101929] rounded-2xl border border-[#1f2f47] p-5 space-y-3">
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div className="space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <StatusPill status={c.severity} />
                    <span className="font-mono text-[11px] px-2 py-0.5 rounded bg-[#090f1a] border border-[#2d415f] text-slate-300">{c.category}</span>
                    <StatusPill status={c.status} />
                    <EpistemicBadge value={c.epistemicClass} />
                    {(c.sourceType === "machine_transcript" || c.sourceType === "video_frame_ocr" || c.category === "TRANSCRIPT_STATEMENT_CONFLICT") && (
                      <span className="text-[10px] font-semibold px-2 py-0.5 rounded-full bg-amber-500/15 text-amber-200 border border-amber-500/35">
                        UNVERIFIED {c.sourceType === "video_frame_ocr" ? "VIDEO OCR" : "TRANSCRIPT"} LEAD
                      </span>
                    )}
                    {c.isFormattingOnly && (
                      <span className="text-[10px] font-semibold px-2 py-0.5 rounded-full bg-slate-700/40 text-slate-300 border border-slate-500/40">
                        TIMEZONE / FORMATTING ONLY
                      </span>
                    )}
                  </div>
                  <h2 className="text-base font-semibold text-slate-100 flex items-center gap-2">
                    <GitFork className="w-4 h-4 text-rose-400 shrink-0" />
                    {c.title}
                  </h2>
                </div>
                <span className="font-mono text-[11px] text-slate-500">{c.contradictionId}</span>
              </div>

              <p className="text-xs text-slate-200">{c.description}</p>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
                <div className="p-3.5 rounded-xl bg-[#0c1320] border border-[#1f2f47] space-y-2">
                  <div className="font-semibold text-slate-100">{c.sideA.label}</div>
                  <p className="text-slate-300">{c.sideA.detail}</p>
                  <EvidenceChipList ids={c.sideA.evidenceIds} onOpenEvidence={onOpenEvidence} />
                </div>
                <div className="p-3.5 rounded-xl bg-[#0c1320] border border-[#1f2f47] space-y-2">
                  <div className="font-semibold text-slate-100">{c.sideB.label}</div>
                  <p className="text-slate-300">{c.sideB.detail}</p>
                  <EvidenceChipList ids={c.sideB.evidenceIds} onOpenEvidence={onOpenEvidence} />
                </div>
              </div>

              {c.resolutionReason && (
                <div className="p-2.5 rounded-lg bg-[#090f1a] border border-[#2d415f] text-xs text-slate-200">
                  <b>Resolution Note:</b> {c.resolutionReason}
                </div>
              )}

              <div className="text-[11px] text-slate-400">
                {c.reviewedBy ? `Last reviewed by ${c.reviewedBy}${c.reviewedAt ? ` · ${new Date(c.reviewedAt).toLocaleString()}` : ""}` : "Awaiting investigator review"}
              </div>

              <div className="pt-2 border-t border-[#1f2f47] flex flex-wrap gap-2">
                <button type="button" disabled={submitting} onClick={() => handleReview(c, "UNDER_REVIEW")} className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg text-xs font-medium bg-amber-600 hover:bg-amber-500 text-white disabled:opacity-50">
                  <Clock className="w-3.5 h-3.5" /> Under Review
                </button>
                <button type="button" disabled={submitting} onClick={() => handleReview(c, "RESOLVED")} className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg text-xs font-medium bg-teal-600 hover:bg-teal-500 text-white disabled:opacity-50">
                  <CheckCircle2 className="w-3.5 h-3.5" /> Resolve
                </button>
                <button type="button" disabled={submitting} onClick={() => setDismissTarget(c.contradictionId)} className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg text-xs font-medium bg-rose-600 hover:bg-rose-500 text-white disabled:opacity-50">
                  <XCircle className="w-3.5 h-3.5" /> Dismiss (Reason Required)
                </button>
              </div>

              {dismissTarget === c.contradictionId && (
                <InlineReasonBox title="Mandatory Reason for Dismissing Contradiction" placeholder="Explain why these records are compatible or formatting noise..." submitLabel="Confirm Dismissal" danger submitting={submitting} onCancel={() => setDismissTarget(null)} onSubmit={(val) => handleReview(c, "DISMISSED", val)} />
              )}
              <HumanReviewHistoryList reviews={reviews.filter((r) => r.target_id === c.contradictionId)} label="Contradiction Review History" />
            </div>
          ))}
        </div>
      )}
    </div>
  );
};
