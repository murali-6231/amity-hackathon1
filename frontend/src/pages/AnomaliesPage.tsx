import React, { useCallback, useEffect, useRef, useState } from "react";
import { CheckCircle2, RefreshCw, SearchCheck, Undo2, XCircle } from "lucide-react";
import { api } from "../api";
import {
  EmptyCard,
  EvidenceChipList,
  HumanReviewHistoryList,
  InlineReasonBox,
  LoadingCard,
  WorkspaceBanners,
  WorkspaceHeader,
} from "../components/InnovationPrimitives";
import { StatusPill } from "../components/StatusPill";
import {
  Badge,
  Button,
  ProvenanceBlock,
  Select,
  Textarea,
  type ProvenanceKind,
} from "../components/ui";
import { formatBadgeLabel, formatStructuredTimestamp } from "../formatters";
import type { AnomalyFinding, CaseRecord, CaseReviewRecord } from "../types";

interface Props {
  activeCase: CaseRecord;
  onOpenEvidence: (eid: string) => void;
  onUpdated?: () => void;
}

function getFindingProvenance(f: AnomalyFinding): ProvenanceKind {
  if (f.verification_status === "Confirmed") return "confirmed";
  if (f.verification_status === "Rejected") return "rejected";
  if (f.severity.toLowerCase().includes("high")) return "contradiction";
  return "automated_review";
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

  const load = useCallback(
    async (updatedFinding?: AnomalyFinding, preserveOtherDrafts = false) => {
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
            if (
              preserveOtherDrafts &&
              (!updatedFinding || f.finding_id !== updatedFinding.finding_id) &&
              prevNotes[f.finding_id] !== undefined
            ) {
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
        setError(err instanceof Error ? err.message : "Failed to load findings.");
      } finally {
        setLoading(false);
      }
    },
    [activeCase.case_id, severity, statusFilter, categoryFilter]
  );

  useEffect(() => {
    setRejectTarget(null);
    setSuccess(null);
    setNotes({});
    void load();
  }, [load]);

  const handleRerunDetection = async () => {
    setDetecting(true);
    setError(null);
    setSuccess(null);
    try {
      const refreshed = await api.detectAnomalies(activeCase.case_id);
      setSuccess(
        `Refreshed rule checks for ${activeCase.case_id}: ${refreshed.length} findings evaluated. Existing review decisions were preserved.`
      );
      await load(undefined, true);
      onUpdated?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to run anomaly checks.");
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
      setError("Enter a short reason before rejecting a finding.");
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
      setSuccess(`Saved "${updated.verification_status}" for ${updated.finding_id}.`);
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Failed to save review.";
      setError(msg);
      if (/refresh|already|concurrent|duplicate|conflict/i.test(msg)) {
        await load(undefined, true);
      }
    } finally {
      inFlightRef.current.delete(fid);
      setSubmittingId(null);
    }
  };

  const categories = Array.from(
    new Set((allFindings.length ? allFindings : findings).map((f) => f.category))
  ).sort();
  const countSource = allFindings.length ? allFindings : findings;
  const pendingCount = countSource.filter(
    (f) => f.verification_status === "Requires verification"
  ).length;
  const confirmedCount = countSource.filter((f) => f.verification_status === "Confirmed").length;
  const followUpCount = countSource.filter(
    (f) => f.verification_status === "Requires further examination"
  ).length;
  const rejectedCount = countSource.filter((f) => f.verification_status === "Rejected").length;

  return (
    <div className="space-y-6">
      <WorkspaceHeader
        activeCase={activeCase}
        title="Anomalies"
        subtitle="Rule-based checks for file mismatches, duplicates, location and time conflicts, and missing metadata."
        onRefresh={() => void load()}
        loading={loading}
        rightSlot={
          <Button
            variant="primary"
            size="sm"
            loading={detecting}
            disabled={activeCase.evidence_count === 0}
            disabledReason="Upload evidence files first to run anomaly checks."
            onClick={() => void handleRerunDetection()}
          >
            {!detecting && <RefreshCw className="w-3.5 h-3.5" aria-hidden="true" />}
            {detecting ? "Running checks…" : "Re-run checks"}
          </Button>
        }
      />

      <WorkspaceBanners
        error={error}
        success={success}
        onDismissError={() => setError(null)}
        onDismissSuccess={() => setSuccess(null)}
      />

      {/* Single summary line + filter controls replacing the 5 KPI cards */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <p className="text-cw-14 text-ink">
          Showing <strong className="font-semibold tabular-nums">{findings.length}</strong>{" "}
          {findings.length === 1 ? "finding" : "findings"}
          <span className="text-ink-secondary">
            {" · "}
            <span className="tabular-nums font-medium text-review">{pendingCount}</span> awaiting review,{" "}
            <span className="tabular-nums">{confirmedCount}</span> confirmed,{" "}
            <span className="tabular-nums">{followUpCount}</span> follow-up,{" "}
            <span className="tabular-nums">{rejectedCount}</span> rejected
          </span>
        </p>

        <div className="flex flex-wrap items-center gap-2.5">
          <div className="w-44">
            <Select
              aria-label="Filter anomalies by priority"
              value={severity}
              onChange={(e) => setSeverity(e.target.value)}
              className="h-9 text-cw-13"
            >
              <option value="all">All priorities</option>
              <option value="High priority">High priority</option>
              <option value="Medium priority">Medium priority</option>
              <option value="Requires verification">Requires verification</option>
              <option value="Low priority">Low priority</option>
              <option value="Information">Information</option>
            </Select>
          </div>
          <div className="w-52">
            <Select
              aria-label="Filter anomalies by review status"
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className="h-9 text-cw-13"
            >
              <option value="all">All review statuses</option>
              <option value="Requires verification">Requires verification</option>
              <option value="Confirmed">Confirmed</option>
              <option value="Requires further examination">Requires further examination</option>
              <option value="Rejected">Rejected</option>
            </Select>
          </div>
          <div className="w-48">
            <Select
              aria-label="Filter anomalies by category"
              value={categoryFilter}
              onChange={(e) => setCategoryFilter(e.target.value)}
              className="h-9 text-cw-13"
            >
              <option value="all">All categories</option>
              {categories.map((cat) => (
                <option key={cat} value={cat}>
                  {cat}
                </option>
              ))}
            </Select>
          </div>
        </div>
      </div>

      {loading && findings.length === 0 ? (
        <LoadingCard message={`Loading findings for ${activeCase.case_id}…`} />
      ) : findings.length === 0 ? (
        <EmptyCard
          title="No findings match this view"
          detail={
            activeCase.evidence_count === 0
              ? "Upload and analyse evidence files in this case first so rule-based checks can evaluate them."
              : "Clear the priority, status, or category filters above, or click Re-run checks."
          }
        />
      ) : (
        <div className="space-y-4">
          {findings.map((f) => {
            const history = reviews.filter((r) => r.target_id === f.finding_id);
            const busy = submittingId === f.finding_id;
            const draftUnchanged =
              (notes[f.finding_id] ?? "").trim() === (f.investigator_notes || "").trim();

            return (
              <article
                key={f.finding_id}
                className="bg-surface rounded-panel border border-border p-5 space-y-4"
              >
                <ProvenanceBlock
                  kind={getFindingProvenance(f)}
                  sourceLabel={formatBadgeLabel(f.detection_method)}
                  reviewer={f.reviewed_by}
                  timestamp={f.reviewed_at}
                  meta={
                    <span className="font-mono text-cw-13 text-ink-secondary">{f.finding_id}</span>
                  }
                >
                  <div className="space-y-3">
                    <div className="flex flex-wrap items-center gap-2">
                      <StatusPill status={f.severity} />
                      <StatusPill status={f.verification_status} />
                      <Badge tone="neutral">{formatBadgeLabel(f.category)}</Badge>
                    </div>

                    <div className="space-y-1">
                      <h2 className="text-cw-16 font-semibold text-ink">{f.title}</h2>
                      <p className="text-cw-14 text-ink leading-relaxed">{f.description}</p>
                    </div>

                    <p className="text-cw-13 text-ink-secondary leading-relaxed">
                      <strong className="font-medium text-ink">Why flagged:</strong> {f.explanation}
                    </p>

                    {f.relevant_timestamps.length > 0 && (
                      <div className="text-cw-13 text-ink-secondary">
                        Timestamps:{" "}
                        <span className="font-mono text-ink">
                          {f.relevant_timestamps
                            .slice(0, 3)
                            .map((ts) => formatStructuredTimestamp(ts))
                            .join(" · ")}
                        </span>
                      </div>
                    )}

                    <div className="flex flex-wrap items-center gap-2 text-cw-13">
                      <span className="text-ink-secondary">Supporting files:</span>
                      <EvidenceChipList
                        ids={f.supporting_evidence_ids}
                        onOpenEvidence={onOpenEvidence}
                        emptyLabel="Case-wide check"
                      />
                    </div>
                  </div>
                </ProvenanceBlock>

                <div className="pt-4 border-t border-border space-y-3">
                  <div>
                    <label
                      htmlFor={`cw-finding-note-${f.finding_id}`}
                      className="sr-only"
                    >
                      Investigator notes for {f.finding_id}
                    </label>
                    <Textarea
                      id={`cw-finding-note-${f.finding_id}`}
                      rows={2}
                      value={notes[f.finding_id] ?? ""}
                      onChange={(e) => setNotes({ ...notes, [f.finding_id]: e.target.value })}
                      placeholder="Add investigator notes (included in generated PDF and JSON reports)…"
                      className="text-cw-13"
                    />
                  </div>

                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <div className="flex flex-wrap items-center gap-2">
                      <Button
                        variant="secondary"
                        size="sm"
                        disabled={busy || (f.verification_status === "Confirmed" && draftUnchanged)}
                        onClick={() => void handleReview(f, "Confirmed")}
                      >
                        <CheckCircle2 className="w-3.5 h-3.5 text-confirmed" aria-hidden="true" />
                        Confirm
                      </Button>
                      <Button
                        variant="secondary"
                        size="sm"
                        disabled={
                          busy ||
                          (f.verification_status === "Requires further examination" &&
                            draftUnchanged)
                        }
                        onClick={() => void handleReview(f, "Requires further examination")}
                      >
                        <SearchCheck className="w-3.5 h-3.5 text-review" aria-hidden="true" />
                        Needs follow-up
                      </Button>
                      <Button
                        variant="secondary"
                        size="sm"
                        disabled={
                          busy ||
                          (f.verification_status === "Requires verification" && draftUnchanged)
                        }
                        onClick={() => void handleReview(f, "Requires verification")}
                      >
                        <Undo2 className="w-3.5 h-3.5" aria-hidden="true" />
                        Reset to pending
                      </Button>
                      <Button
                        variant="secondary"
                        size="sm"
                        disabled={busy}
                        onClick={() => setRejectTarget(f.finding_id)}
                      >
                        <XCircle className="w-3.5 h-3.5 text-contradiction" aria-hidden="true" />
                        Reject
                      </Button>
                    </div>

                    <span className="text-cw-13 text-ink-secondary">
                      {f.reviewed_by ? (
                        <>
                          Reviewed by {f.reviewed_by}
                          {f.reviewed_at ? (
                            <>
                              {" · "}
                              <span className="font-mono">
                                {formatStructuredTimestamp(f.reviewed_at)}
                              </span>
                            </>
                          ) : null}
                        </>
                      ) : (
                        "Awaiting investigator decision"
                      )}
                    </span>
                  </div>

                  {rejectTarget === f.finding_id && (
                    <InlineReasonBox
                      title="Reason for rejecting this finding"
                      placeholder="Explain why this automated check is benign, expected, or already accounted for…"
                      submitLabel="Confirm rejection"
                      initialValue={notes[f.finding_id] ?? ""}
                      danger
                      submitting={busy}
                      onCancel={() => setRejectTarget(null)}
                      onSubmit={(val) => handleReview(f, "Rejected", val)}
                    />
                  )}

                  <HumanReviewHistoryList
                    reviews={history}
                    defaultOpen={history.length > 0}
                    label="Review history"
                  />
                </div>
              </article>
            );
          })}
        </div>
      )}
    </div>
  );
};
