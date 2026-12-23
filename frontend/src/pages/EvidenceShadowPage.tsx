import React, { useCallback, useEffect, useState } from "react";
import { CheckCircle2, EyeOff, FileWarning, Info, ShieldAlert, Undo2, UserX } from "lucide-react";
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
import type { CaseRecord, CaseReviewRecord, V1EvidenceGapItem, V1EvidenceShadowResponse } from "../types";

interface Props {
  activeCase: CaseRecord;
  onOpenEvidence: (eid: string) => void;
}

type GapReviewPrompt = {
  gapId: string;
  targetStatus: "acquired_or_resolved" | "accepted_limitation";
} | null;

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
      setError(err instanceof Error ? err.message : "Failed to load Evidence Shadow gaps.");
    } finally {
      setLoading(false);
    }
  }, [activeCase.case_id]);

  useEffect(() => {
    setReviewPrompt(null);
    setSuccess(null);
    setFilterImportance("ALL");
    setFilterStatus("ALL");
    load();
  }, [load]);

  const handleGapReview = async (gap: V1EvidenceGapItem, status: "open" | "acquired_or_resolved" | "accepted_limitation", notes: string) => {
    setSubmitting(true);
    setError(null);
    setSuccess(null);
    try {
      await api.reviewEvidenceGap(activeCase.case_id, gap.gapId, { status, notes });
      setReviewPrompt(null);
      setSuccess(`Evidence gap ${gap.gapId} updated to '${status}'.`);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update evidence gap status.");
    } finally {
      setSubmitting(false);
    }
  };

  const filteredGaps = (data?.prioritizedGaps || []).filter(
    (g) => (filterImportance === "ALL" || g.importance === filterImportance) && (filterStatus === "ALL" || g.status === filterStatus)
  );

  return (
    <div className="space-y-5">
      <WorkspaceHeader
        activeCase={activeCase}
        title="Evidence Shadow Detector"
        subtitle="Surfaces prioritised corroboration gaps, incomplete or partially extracted records, unexplained events, and unverified entity identities."
        onRefresh={load}
        loading={loading}
        rightSlot={
          data && (
            <div className="flex flex-wrap gap-2">
              <select aria-label="Filter gaps by importance" value={filterImportance} onChange={(e) => setFilterImportance(e.target.value)} className="px-3 py-2 text-xs cw-input-dark">
                <option value="ALL">All Impact ({data.prioritizedGaps.length})</option>
                <option value="CRITICAL">CRITICAL</option>
                <option value="HIGH">HIGH</option>
                <option value="MEDIUM">MEDIUM</option>
                <option value="LOW">LOW</option>
              </select>
              <select aria-label="Filter gaps by status" value={filterStatus} onChange={(e) => setFilterStatus(e.target.value)} className="px-3 py-2 text-xs cw-input-dark">
                <option value="ALL">All Statuses</option>
                <option value="open">open</option>
                <option value="acquired_or_resolved">acquired_or_resolved</option>
                <option value="accepted_limitation">accepted_limitation</option>
              </select>
            </div>
          )
        }
      />

      <WorkspaceBanners error={error} success={success} onDismissError={() => setError(null)} onDismissSuccess={() => setSuccess(null)} />

      <div className="p-3 rounded-xl bg-blue-950/25 border border-blue-500/35 text-xs text-blue-200 flex items-start gap-2">
        <Info className="w-4 h-4 shrink-0 mt-0.5 text-blue-300" />
        <span>
          <b>Provenance Note:</b> Gap identifiers (<code className="text-cyan-300">GAP-*</code>) reflect current evidence coverage and may regenerate when full evidence re-analysis runs. Review decisions are logged to the case audit trail. Missing evidence does not imply fabrication or guilt.
        </span>
      </div>

      <WorkspaceAIInsightPanel caseId={activeCase.case_id} workspace="evidence_shadow" title="Evidence Shadow — Local AI Gap Explanation" onOpenEvidence={onOpenEvidence} />

      {loading && !data ? (
        <LoadingCard message="Analysing evidence shadows and unverified links..." />
      ) : !data ? (
        <EmptyCard title="No Evidence Shadow Data" detail="Unable to load evidence gap analysis for this case." />
      ) : (
        <>
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
            <div className="bg-[#101929] rounded-xl border border-[#1f2f47] p-4">
              <div className="text-xs text-slate-400">Prioritised Gaps</div>
              <div className="text-2xl font-bold font-mono text-slate-100 mt-1">{data.summary.totalGaps}</div>
            </div>
            <div className="bg-[#101929] rounded-xl border border-[#1f2f47] p-4">
              <div className="text-xs text-slate-400">Critical Impact Gaps</div>
              <div className="text-2xl font-bold font-mono text-rose-300 mt-1">{data.summary.criticalGaps}</div>
            </div>
            <div className="bg-[#101929] rounded-xl border border-[#1f2f47] p-4">
              <div className="text-xs text-slate-400">Incomplete / Partial Records</div>
              <div className="text-2xl font-bold font-mono text-amber-300 mt-1">{data.summary.incompleteRecordsCount}</div>
            </div>
            <div className="bg-[#101929] rounded-xl border border-[#1f2f47] p-4">
              <div className="text-xs text-slate-400">Unverified Identities</div>
              <div className="text-2xl font-bold font-mono text-cyan-300 mt-1">{data.summary.unverifiedIdentitiesCount}</div>
            </div>
          </div>

          {filteredGaps.length === 0 ? (
            <EmptyCard
              title="No Evidence Gaps Match Filters"
              detail={data.prioritizedGaps.length > 0 ? "Clear the impact or status filter above to view all detected gaps." : "Upload and analyse evidence files to evaluate single-source dependencies and missing records."}
            />
          ) : (
            <div className="space-y-3">
              {filteredGaps.map((g) => (
                <div key={g.gapId} className="bg-[#101929] rounded-2xl border border-[#1f2f47] p-5 space-y-2.5">
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div className="space-y-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-mono text-xs font-semibold text-cyan-300">#{g.priorityRank}</span>
                        <StatusPill status={g.importance} />
                        <span className="font-mono text-[11px] px-2 py-0.5 rounded bg-[#090f1a] border border-[#2d415f] text-slate-300">{g.gapType}</span>
                        <StatusPill status={g.status} />
                        <EpistemicBadge value={g.status === "acquired_or_resolved" ? "INVESTIGATOR_APPROVED" : "DETERMINISTIC_FINDING"} />
                      </div>
                      <h2 className="text-base font-semibold text-slate-100 flex items-center gap-2">
                        <EyeOff className="w-4 h-4 text-slate-400 shrink-0" />
                        {g.title}
                      </h2>
                    </div>
                    <span className="font-mono text-[11px] text-slate-400">{g.gapId} · Priority {g.priorityScore.toFixed(0)}</span>
                  </div>

                  <p className="text-xs text-slate-200"><b className="text-slate-100">Why it matters: </b>{g.whyItMatters}</p>
                  <div className="p-2.5 rounded-lg bg-[#0c1320] border border-[#1f2f47] text-xs text-slate-300">
                    <b className="text-slate-100">Recommended Next Verification: </b>{g.nextVerification}
                  </div>

                  <div className="flex flex-wrap items-center gap-4 text-xs pt-1">
                    <div className="flex items-center gap-2">
                      <span className="text-slate-400">Related Evidence:</span>
                      <EvidenceChipList ids={g.relatedEvidenceIds} onOpenEvidence={onOpenEvidence} />
                    </div>
                    {g.affectedHypothesisIds.length > 0 && (
                      <span className="text-slate-400">Affects Hypotheses: <code className="text-slate-200">{g.affectedHypothesisIds.join(", ")}</code></span>
                    )}
                  </div>

                  <div className="pt-2 border-t border-[#1f2f47] flex flex-wrap items-center justify-between gap-2">
                    <span className="text-[11px] text-slate-400">
                      {g.reviewedBy ? `Last reviewed by ${g.reviewedBy}${g.reviewedAt ? ` · ${new Date(g.reviewedAt).toLocaleString()}` : ""}` : "Awaiting investigator review"}
                    </span>
                    <div className="flex flex-wrap gap-2">
                      <button type="button" disabled={submitting || g.status === "acquired_or_resolved"} onClick={() => setReviewPrompt({ gapId: g.gapId, targetStatus: "acquired_or_resolved" })} className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg text-xs font-medium bg-teal-600 hover:bg-teal-500 text-white disabled:opacity-45">
                        <CheckCircle2 className="w-3.5 h-3.5" /> Acquired / Resolved
                      </button>
                      <button type="button" disabled={submitting || g.status === "accepted_limitation"} onClick={() => setReviewPrompt({ gapId: g.gapId, targetStatus: "accepted_limitation" })} className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg text-xs font-medium bg-amber-600 hover:bg-amber-500 text-white disabled:opacity-45">
                        <ShieldAlert className="w-3.5 h-3.5" /> Accept Limitation
                      </button>
                      {g.status !== "open" && (
                        <button type="button" disabled={submitting} onClick={() => handleGapReview(g, "open", "Reopened in Evidence Shadow workspace.")} className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg text-xs font-medium border border-[#2d415f] bg-[#162236] hover:bg-[#1e2f4b] text-slate-200 disabled:opacity-45">
                          <Undo2 className="w-3.5 h-3.5" /> Reopen
                        </button>
                      )}
                    </div>
                  </div>

                  {reviewPrompt?.gapId === g.gapId && (
                    <InlineReasonBox
                      title={reviewPrompt.targetStatus === "acquired_or_resolved" ? "Record Acquisition / Resolution Note" : "Mandatory Reason for Accepting Evidence Limitation"}
                      placeholder={reviewPrompt.targetStatus === "acquired_or_resolved" ? "Reference acquired record ID or verification step..." : "Explain why missing record cannot be obtained..."}
                      submitLabel={reviewPrompt.targetStatus === "acquired_or_resolved" ? "Mark Resolved" : "Accept Limitation"}
                      required={reviewPrompt.targetStatus === "accepted_limitation"}
                      submitting={submitting}
                      onCancel={() => setReviewPrompt(null)}
                      onSubmit={(val) => handleGapReview(g, reviewPrompt.targetStatus, val || "Marked acquired/resolved in Evidence Shadow workspace.")}
                    />
                  )}
                  <HumanReviewHistoryList reviews={reviews.filter((r) => r.target_id === g.gapId)} label="Evidence Gap Review History" />
                </div>
              ))}
            </div>
          )}

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            <div className="bg-[#101929] rounded-2xl border border-[#1f2f47] p-5 space-y-3">
              <div className="text-sm font-semibold text-slate-100 flex items-center gap-2">
                <FileWarning className="w-4 h-4 text-amber-400" />
                Incomplete / Limited Evidence Files ({data.incompleteEvidence.length})
              </div>
              {data.incompleteEvidence.length === 0 ? (
                <p className="text-xs text-slate-500">All case evidence items completed full extraction with zero limitations.</p>
              ) : (
                <div className="space-y-2 max-h-72 overflow-y-auto">
                  {data.incompleteEvidence.map((ev) => (
                    <div key={ev.evidenceId} className="p-3 rounded-xl bg-[#0c1320] border border-[#1f2f47] text-xs space-y-1">
                      <div className="flex items-center justify-between gap-2">
                        <EvidenceChipList ids={[ev.evidenceId]} onOpenEvidence={onOpenEvidence} />
                        <StatusPill status={ev.status} />
                      </div>
                      <div className="font-medium text-slate-100">{ev.title}</div>
                      {ev.missingFields.length > 0 && <div className="text-slate-400">Limitations: {ev.missingFields.join("; ")}</div>}
                    </div>
                  ))}
                </div>
              )}
            </div>

            <div className="bg-[#101929] rounded-2xl border border-[#1f2f47] p-5 space-y-3">
              <div className="text-sm font-semibold text-slate-100 flex items-center gap-2">
                <UserX className="w-4 h-4 text-slate-400" />
                Unverified / Single-Source Entities ({data.unverifiedEntities.length})
              </div>
              {data.unverifiedEntities.length === 0 ? (
                <p className="text-xs text-slate-500">No unverified entity links flagged in this case.</p>
              ) : (
                <div className="space-y-2 max-h-72 overflow-y-auto">
                  {data.unverifiedEntities.slice(0, 25).map((ent) => (
                    <div key={ent.entityId} className="p-3 rounded-xl bg-[#0c1320] border border-[#1f2f47] text-xs space-y-1">
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-semibold text-slate-100">{ent.label}</span>
                        <StatusPill status={ent.verificationStatus} />
                      </div>
                      <div className="text-slate-400">{ent.entityType} · {ent.notes}</div>
                      <EvidenceChipList ids={ent.supportingEvidenceIds} onOpenEvidence={onOpenEvidence} />
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        </>
      )}
    </div>
  );
};
