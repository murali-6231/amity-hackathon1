import React, { useCallback, useEffect, useRef, useState } from "react";
import { AlertTriangle, CheckCircle2, RefreshCw, SearchCheck, ShieldAlert, XCircle } from "lucide-react";
import { api } from "../api";
import {
  EmptyCard,
  EpistemicBadge,
  HumanReviewHistoryList,
  InlineReasonBox,
  LoadingCard,
  WorkspaceBanners,
} from "../components/InnovationPrimitives";
import { StatusPill } from "../components/StatusPill";
import type { AnomalyFinding, CaseRecord, CaseReviewRecord } from "../types";

interface Props {
  activeCase: CaseRecord;
  onOpenEvidence: (eid: string) => void;
  onUpdated?: () => void;
}

export const AnomaliesPage: React.FC<Props> = ({ activeCase, onOpenEvidence, onUpdated }) => {
  const [findings, setFindings] = useState<AnomalyFinding[]>([]);
  const [allFindings, setAllFindings] = useState<AnomalyFinding[]>([]);
  const [reviews, setReviews] = useState<CaseReviewRecord[]>([]);
  const [severity, setSeverity] = useState("all");
  const [statusFilter, setStatusFilter] = useState("all");
  const [categoryFilter, setCategoryFilter] = useState("all");
  const [notes, setNotes] = useState<Record<string, string>>({});
  const [loading, setLoading] = useState(true);
  const [detecting, setDetecting] = useState(false);
  const [submittingId, setSubmittingId] = useState<string | null>(null);
  const [rejectTarget, setRejectTarget] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);
  const inFlightRef = useRef<Set<string>>(new Set());

  const load = useCallback(async (updatedFinding?: AnomalyFinding, preserveOtherDrafts = false) => {
    setLoading(true);
    setError(null);
    const hasFilter = severity !== "all" || statusFilter !== "all" || categoryFilter !== "all";
    try {
      const [list, fullList, revList] = await Promise.all([
        api.listAnomalies(activeCase.case_id, severity, statusFilter, categoryFilter),
        hasFilter ? api.listAnomalies(activeCase.case_id) : Promise.resolve(null),
        api.listCaseReviews(activeCase.case_id, "finding").catch(() => []),
      ]);
      const full = fullList ?? list;
      setFindings(list);
      setAllFindings(full);
      setReviews(revList);
      setNotes((prevNotes) => {
        const nextMap: Record<string, string> = {};
        full.forEach((f) => {
          if (preserveOtherDrafts && (!updatedFinding || f.finding_id !== updatedFinding.finding_id) && prevNotes[f.finding_id] !== undefined) {
            nextMap[f.finding_id] = prevNotes[f.finding_id];
          } else {
            nextMap[f.finding_id] = f.investigator_notes || "";
          }
        });
        if (updatedFinding) {
          nextMap[updatedFinding.finding_id] = updatedFinding.investigator_notes || "";
        }
        return nextMap;
      });
    } catch (err) {
      setFindings([]);
      setAllFindings([]);
      setError(err instanceof Error ? err.message : "Failed to load anomalies.");
    } finally {
      setLoading(false);
    }
  }, [activeCase.case_id, severity, statusFilter, categoryFilter]);

  useEffect(() => {
    setRejectTarget(null);
    setSuccess(null);
    setNotes({});
    load();
  }, [load]);

  const handleRerunDetection = async () => {
    setDetecting(true);
    setError(null);
    setSuccess(null);
    try {
      const refreshed = await api.detectAnomalies(activeCase.case_id);
      setSuccess(
        `Anomaly detection refreshed for ${activeCase.case_id}: ${refreshed.length} finding(s) evaluated. Existing review decisions were preserved.`
      );
      await load(undefined, true);
      onUpdated?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to run anomaly detection.");
    } finally {
      setDetecting(false);
    }
  };

  const handleReview = async (
    finding: AnomalyFinding,
    decision: AnomalyFinding["verification_status"],
    explicitNotes?: string
  ) => {
    const fid = finding.finding_id;
    if (inFlightRef.current.has(fid)) return;
    const finalNotes = (explicitNotes !== undefined ? explicitNotes : notes[fid] || "").trim();
    if (decision === "Rejected" && !finalNotes) {
      setError("Rejecting or dismissing a finding requires a non-empty reason.");
      return;
    }
    inFlightRef.current.add(fid);
    setSubmittingId(fid);
    setError(null);
    setSuccess(null);
    try {
      const updated = await api.reviewAnomaly(
        activeCase.case_id,
        fid,
        decision,
        finalNotes,
        finding.verification_status,
        finding.reviewed_at
      );
      if (!updated || updated.finding_id !== fid || updated.verification_status !== decision) {
        throw new Error("Backend did not confirm persistence of the review decision.");
      }
      setRejectTarget(null);
      await load(updated, true);
      onUpdated?.();
      setSuccess(
        `Saved review '${updated.verification_status}' for ${updated.finding_id} (reviewer: ${updated.reviewed_by || "Local"}${updated.reviewed_at ? ` · ${new Date(updated.reviewed_at).toLocaleString()}` : ""}).`
      );
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Failed to save anomaly review.";
      setError(msg);
      if (/refresh|already|concurrent|duplicate|conflict/i.test(msg)) {
        await load(undefined, true);
      }
    } finally {
      inFlightRef.current.delete(fid);
      setSubmittingId(null);
    }
  };

  const categories = Array.from(new Set((allFindings.length ? allFindings : findings).map((f) => f.category))).sort();
  const countSource = allFindings.length ? allFindings : findings;
  const pendingCount = countSource.filter((f) => f.verification_status === "Requires verification").length;
  const confirmedCount = countSource.filter((f) => f.verification_status === "Confirmed").length;
  const followUpCount = countSource.filter((f) => f.verification_status === "Requires further examination").length;
  const rejectedCount = countSource.filter((f) => f.verification_status === "Rejected").length;

  return (
    <div className="space-y-5">
      <div className="bg-[#101929] rounded-2xl border border-[#1f2f47] p-5 flex flex-wrap items-start justify-between gap-4">
        <div className="space-y-1 max-w-2xl">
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
          <h1 className="text-xl font-bold text-slate-100">Anomaly Detection &amp; Findings Review</h1>
          <p className="text-xs text-slate-400">
            Deterministic checks highlight file mismatches, duplicates, geo-temporal conflicts, timezone ambiguity, missing metadata, and timeline gaps. Every automated finding requires human verification and never determines guilt.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            disabled={detecting || activeCase.evidence_count === 0}
            onClick={handleRerunDetection}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg text-xs font-semibold bg-cyan-600 hover:bg-cyan-500 text-white disabled:opacity-50"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${detecting ? "animate-spin" : ""}`} />
            {detecting ? "Running Detection..." : "Re-run Anomaly Detection"}
          </button>
          <button
            type="button"
            disabled={loading}
            onClick={() => load()}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg text-xs font-medium border border-[#2d415f] bg-[#162236] hover:bg-[#1e2f4b] text-slate-200 disabled:opacity-50"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />
            Refresh
          </button>
        </div>
      </div>

      <div className="grid grid-cols-2 lg:grid-cols-5 gap-3">
        <div className="bg-[#101929] rounded-xl border border-[#1f2f47] p-3.5">
          <div className="text-[11px] text-slate-400">Displayed Findings</div>
          <div className="text-xl font-bold font-mono text-slate-100 mt-0.5">{findings.length}</div>
        </div>
        <div className="bg-[#101929] rounded-xl border border-[#1f2f47] p-3.5">
          <div className="text-[11px] text-slate-400">Pending Review</div>
          <div className="text-xl font-bold font-mono text-amber-300 mt-0.5">{pendingCount}</div>
        </div>
        <div className="bg-[#101929] rounded-xl border border-[#1f2f47] p-3.5">
          <div className="text-[11px] text-slate-400">Confirmed</div>
          <div className="text-xl font-bold font-mono text-teal-300 mt-0.5">{confirmedCount}</div>
        </div>
        <div className="bg-[#101929] rounded-xl border border-[#1f2f47] p-3.5">
          <div className="text-[11px] text-slate-400">Needs Follow-up</div>
          <div className="text-xl font-bold font-mono text-cyan-300 mt-0.5">{followUpCount}</div>
        </div>
        <div className="bg-[#101929] rounded-xl border border-[#1f2f47] p-3.5">
          <div className="text-[11px] text-slate-400">Rejected / Dismissed</div>
          <div className="text-xl font-bold font-mono text-rose-300 mt-0.5">{rejectedCount}</div>
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-2">
        <select aria-label="Filter anomalies by severity" value={severity} onChange={(e) => setSeverity(e.target.value)} className="px-3 py-2 text-xs cw-input-dark">
          <option value="all">All Priorities</option>
          <option value="High priority">High priority</option>
          <option value="Medium priority">Medium priority</option>
          <option value="Requires verification">Requires verification</option>
          <option value="Low priority">Low priority</option>
          <option value="Information">Information</option>
        </select>
        <select aria-label="Filter anomalies by verification status" value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)} className="px-3 py-2 text-xs cw-input-dark">
          <option value="all">All Review Statuses</option>
          <option value="Requires verification">Requires verification</option>
          <option value="Confirmed">Confirmed</option>
          <option value="Requires further examination">Requires further examination</option>
          <option value="Rejected">Rejected</option>
        </select>
        <select aria-label="Filter anomalies by category" value={categoryFilter} onChange={(e) => setCategoryFilter(e.target.value)} className="px-3 py-2 text-xs cw-input-dark">
          <option value="all">All Categories</option>
          {categories.map((cat) => (
            <option key={cat} value={cat}>{cat}</option>
          ))}
        </select>
      </div>

      <WorkspaceBanners error={error} success={success} onDismissError={() => setError(null)} onDismissSuccess={() => setSuccess(null)} />

      {loading && findings.length === 0 ? (
        <LoadingCard message={`Loading anomalies and findings for ${activeCase.case_id}...`} />
      ) : findings.length === 0 ? (
        <EmptyCard
          title="No Anomalies Match Current Filters"
          detail={
            activeCase.evidence_count === 0
              ? "Upload and analyse evidence files in this case first so deterministic anomaly checks can evaluate them."
              : "No findings matched your current priority, review-status, or category filter. Reset filters above or click Re-run Anomaly Detection."
          }
        />
      ) : (
        <div className="space-y-4">
          {findings.map((f) => {
            const history = reviews.filter((r) => r.target_id === f.finding_id);
            const busy = submittingId === f.finding_id;
            const epistemic = f.verification_status === "Confirmed" ? "INVESTIGATOR_APPROVED" : "DETERMINISTIC_FINDING";
            return (
              <div key={f.finding_id} className="bg-[#101929] rounded-2xl border border-[#1f2f47] p-5 space-y-3">
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div className="space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <StatusPill status={f.severity} />
                      <span className="text-xs font-medium text-slate-400">{f.category}</span>
                      <StatusPill status={f.verification_status} />
                      <EpistemicBadge value={epistemic} />
                    </div>
                    <h3 className="text-base font-semibold text-slate-100 flex items-center gap-2">
                      <AlertTriangle className="w-4 h-4 text-amber-400 shrink-0" />
                      {f.title}
                    </h3>
                  </div>
                  <span className="font-mono text-[11px] text-slate-500">{f.finding_id}</span>
                </div>

                <p className="text-sm text-slate-200">{f.description}</p>

                <div className="p-3 rounded-xl bg-[#0c1320] border border-[#1f2f47] text-xs text-slate-300 space-y-1">
                  <div>
                    <b className="text-slate-100">Why it was detected: </b>
                    {f.explanation}
                  </div>
                  <div className="text-[11px] text-slate-400">
                    Detection method: <code className="text-cyan-300">{f.detection_method}</code>
                    {f.relevant_timestamps.length > 0 && (
                      <span className="ml-3">
                        Timestamps: <code>{f.relevant_timestamps.slice(0, 3).join(", ")}</code>
                      </span>
                    )}
                  </div>
                </div>

                <div className="flex flex-wrap items-center gap-2 text-xs">
                  <span className="text-slate-400">Supporting Files:</span>
                  {f.supporting_evidence_ids.map((eid) => (
                    <button
                      key={eid}
                      type="button"
                      onClick={() => onOpenEvidence(eid)}
                      className="font-mono text-[11px] px-2 py-0.5 rounded bg-cyan-500/15 hover:bg-cyan-500/25 text-cyan-200 border border-cyan-500/35"
                    >
                      {eid}
                    </button>
                  ))}
                  {f.supporting_evidence_ids.length === 0 && (
                    <span className="text-slate-500">Case-wide check (no single file ID)</span>
                  )}
                </div>

                <div className="pt-3 border-t border-[#1f2f47] space-y-2">
                  <textarea
                    rows={2}
                    value={notes[f.finding_id] ?? ""}
                    onChange={(e) => setNotes({ ...notes, [f.finding_id]: e.target.value })}
                    placeholder="Add investigator observations or comments (included in generated PDF and JSON reports)..."
                    className="w-full px-3 py-2 text-xs cw-input-dark"
                  />
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="text-[11px] text-slate-400">
                      {f.reviewed_by
                        ? `Last reviewed by ${f.reviewed_by}${f.reviewed_at ? ` · ${new Date(f.reviewed_at).toLocaleString()}` : ""}`
                        : "Pending investigator decision"}
                    </span>
                    <div className="flex flex-wrap gap-2">
                      <button
                        type="button"
                        disabled={busy || (f.verification_status === "Confirmed" && (notes[f.finding_id] ?? "").trim() === (f.investigator_notes || "").trim())}
                        onClick={() => handleReview(f, "Confirmed")}
                        className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg text-xs font-medium bg-teal-600 hover:bg-teal-500 text-white disabled:opacity-45"
                      >
                        <CheckCircle2 className="w-3.5 h-3.5" /> Confirm Finding
                      </button>
                      <button
                        type="button"
                        disabled={busy || (f.verification_status === "Requires further examination" && (notes[f.finding_id] ?? "").trim() === (f.investigator_notes || "").trim())}
                        onClick={() => handleReview(f, "Requires further examination")}
                        className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg text-xs font-medium bg-amber-600 hover:bg-amber-500 text-white disabled:opacity-45"
                      >
                        <SearchCheck className="w-3.5 h-3.5" /> Needs Verification
                      </button>
                      <button
                        type="button"
                        disabled={busy || (f.verification_status === "Requires verification" && (notes[f.finding_id] ?? "").trim() === (f.investigator_notes || "").trim())}
                        onClick={() => handleReview(f, "Requires verification")}
                        className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg text-xs font-medium bg-[#162236] border border-[#2d415f] hover:bg-[#1e2f4b] text-slate-200 disabled:opacity-45"
                      >
                        <ShieldAlert className="w-3.5 h-3.5" /> Reset to Pending
                      </button>
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => setRejectTarget(f.finding_id)}
                        className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg text-xs font-medium bg-rose-600 hover:bg-rose-500 text-white disabled:opacity-45"
                      >
                        <XCircle className="w-3.5 h-3.5" /> Reject (Reason Required)
                      </button>
                    </div>
                  </div>

                  {rejectTarget === f.finding_id && (
                    <InlineReasonBox
                      title="Mandatory Reason for Rejecting / Dismissing Finding"
                      placeholder="Explain why this automated finding is incorrect, benign, or already resolved..."
                      submitLabel="Confirm Reject"
                      initialValue={notes[f.finding_id] ?? ""}
                      danger
                      submitting={busy}
                      onCancel={() => setRejectTarget(null)}
                      onSubmit={(val) => handleReview(f, "Rejected", val)}
                    />
                  )}

                  <HumanReviewHistoryList reviews={history} defaultOpen={history.length > 0} label="Finding Review History" />
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
};
