import React, { useEffect, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  HelpCircle,
  History,
  Scale,
  ShieldAlert,
  ShieldCheck,
  XCircle,
} from "lucide-react";
import { api } from "../api";
import { DataTable } from "../components/DataTable";
import { LoadingCard, WorkspaceBanners, WorkspaceHeader } from "../components/InnovationPrimitives";
import { MetricCard } from "../components/MetricCard";
import { ForensicDonutChart } from "../components/SvgCharts";
import type { CaseRecord, FeedbackEntryRecord, FeedbackStatusEventItem, SectionId } from "../types";

interface Props {
  activeCase: CaseRecord;
  allCases: CaseRecord[];
  onOpenEvidence: (eid: string) => void;
  onNavigate: (sec: SectionId) => void;
}

const DIM_LABELS: Record<string, string> = {
  A_case_identity: "A. Case Identity & Scope",
  B_evidence_existence: "B. Evidence Existence & Case Link",
  C_source_location_match: "C. Source Location Consistency",
  D_entity_relevance: "D. Entity Relevance",
  E_timeline_consistency: "E. Timeline Consistency (±48h / ±30d)",
  F_cross_case_contamination: "F. Cross-Case Contamination Guard",
  G_feedback_completeness: "G. Feedback Completeness & Authority",
};

const OUTCOME_BADGE: Record<string, string> = {
  ACCEPTED: "bg-teal-500/15 text-teal-200 border-teal-500/35",
  NEEDS_CLARIFICATION: "bg-amber-500/15 text-amber-200 border-amber-500/35",
  QUARANTINED_FOR_REVIEW: "bg-violet-500/15 text-violet-200 border-violet-500/35",
  REJECTED: "bg-rose-500/15 text-rose-200 border-rose-500/35",
};

export const FeedbackValidationPage: React.FC<Props> = ({
  activeCase,
  allCases,
  onOpenEvidence,
  onNavigate,
}) => {
  const [entries, setEntries] = useState<FeedbackEntryRecord[]>([]);
  const [allEntriesCount, setAllEntriesCount] = useState({ accepted: 0, clarify: 0, quarantined: 0, rejected: 0 });
  const [caseFilter, setCaseFilter] = useState<string>("all");
  const [outcomeFilter, setOutcomeFilter] = useState<string>("all");
  const [statusFilter, setStatusFilter] = useState<string>("all");
  const [selected, setSelected] = useState<FeedbackEntryRecord | null>(null);
  const [history, setHistory] = useState<FeedbackStatusEventItem[]>([]);
  const [overrideReason, setOverrideReason] = useState("");
  const [reviewNotes, setReviewNotes] = useState("");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  const loadQueue = async () => {
    setLoading(true);
    setError(null);
    try {
      const [filtered, unfiltered] = await Promise.all([
        api.listFeedbackEntries({
          case_id: caseFilter !== "all" ? caseFilter : undefined,
          outcome: outcomeFilter,
          status: statusFilter,
        }),
        api.listFeedbackEntries({}),
      ]);
      setEntries(filtered);
      setAllEntriesCount({
        accepted: unfiltered.filter((f) => f.validation_outcome === "ACCEPTED").length,
        clarify: unfiltered.filter((f) => f.validation_outcome === "NEEDS_CLARIFICATION").length,
        quarantined: unfiltered.filter((f) => f.validation_outcome === "QUARANTINED_FOR_REVIEW").length,
        rejected: unfiltered.filter((f) => f.validation_outcome === "REJECTED").length,
      });
      if (selected) {
        const refreshed = filtered.find((f) => f.feedback_id === selected.feedback_id) || unfiltered.find((f) => f.feedback_id === selected.feedback_id) || null;
        setSelected(refreshed);
        if (refreshed) {
          const hist = await api.getFeedbackHistory(refreshed.feedback_id).catch(() => []);
          setHistory(hist);
        }
      } else if (filtered.length > 0) {
        setSelected(filtered[0]);
        const hist = await api.getFeedbackHistory(filtered[0].feedback_id).catch(() => []);
        setHistory(hist);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load Feedback Validation Gateway queue.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadQueue();
  }, [caseFilter, outcomeFilter, statusFilter]);

  const handleSelectRow = async (fb: FeedbackEntryRecord) => {
    setSelected(fb);
    setOverrideReason("");
    setReviewNotes("");
    try {
      const hist = await api.getFeedbackHistory(fb.feedback_id);
      setHistory(hist);
    } catch {
      setHistory([]);
    }
  };

  const handleDecision = async (decision: "accept" | "reject" | "quarantine" | "incorporate") => {
    if (!selected) return;
    const isOverride =
      (decision === "accept" || decision === "incorporate") &&
      (selected.validation_outcome === "REJECTED" || selected.validation_outcome === "QUARANTINED_FOR_REVIEW");
    if (isOverride && overrideReason.trim().length < 10) {
      setError("Overriding a REJECTED or QUARANTINED entry requires an explicit written justification of at least 10 characters.");
      return;
    }
    setBusy(true);
    setError(null);
    setSuccess(null);
    try {
      const res = await api.reviewFeedback(selected.feedback_id, {
        decision,
        override_reason: isOverride ? overrideReason.trim() : undefined,
        notes: reviewNotes.trim() || (isOverride ? overrideReason.trim() : undefined),
        associated_case_id: selected.associated_case_id || selected.submitted_case_id || selected.ui_case_id || undefined,
      });
      setSuccess(
        res.learning_record_id
          ? `Feedback ${selected.feedback_id} incorporated into verified learning record ${res.learning_record_id}.`
          : `Updated ${selected.feedback_id} → status '${res.feedback.status}' (outcome '${res.feedback.validation_outcome}').`
      );
      setOverrideReason("");
      setReviewNotes("");
      await loadQueue();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Validation review action was rejected by the gateway.");
    } finally {
      setBusy(false);
    }
  };

  const dims = selected?.validation_report?.dimensions || {};
  const needsOverride =
    selected !== null &&
    (selected.validation_outcome === "REJECTED" || selected.validation_outcome === "QUARANTINED_FOR_REVIEW");

  return (
    <div className="space-y-5">
      <WorkspaceHeader
        activeCase={activeCase}
        title="Feedback Validation Gateway"
        subtitle="Inspect all 7 deterministic validation dimensions before any correction can enter verified learning records. Unverified, cross-case, or authority-only feedback is blocked."
        onRefresh={() => void loadQueue()}
        loading={loading}
        rightSlot={
          <button
            type="button"
            onClick={() => onNavigate("feedback")}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg text-xs font-medium border border-[#2d415f] bg-[#162236] hover:bg-[#1e2f4b] text-slate-200"
          >
            Submit New Feedback
          </button>
        }
      />

      <WorkspaceBanners
        error={error}
        success={success}
        onDismissError={() => setError(null)}
        onDismissSuccess={() => setSuccess(null)}
      />

      {/* Counts + Outcome Donut */}
      <div className="grid grid-cols-1 lg:grid-cols-5 gap-3">
        <MetricCard label="Accepted" value={allEntriesCount.accepted} subtitle="Cleared all 7 gates" accent="teal" icon={ShieldCheck} />
        <MetricCard label="Needs Clarification" value={allEntriesCount.clarify} subtitle="Ambiguous or ±30d drift" accent="amber" icon={HelpCircle} />
        <MetricCard label="Quarantined" value={allEntriesCount.quarantined} subtitle="Contamination / review hold" accent="violet" icon={ShieldAlert} />
        <MetricCard label="Rejected" value={allEntriesCount.rejected} subtitle="Invalid / unrelated / no proof" accent="rose" icon={XCircle} />
        <div className="bg-[#101929] border border-[#1f2f47] rounded-xl p-3 flex items-center justify-center">
          <ForensicDonutChart
            centerLabel="Total"
            data={[
              { label: "Accepted", value: allEntriesCount.accepted, color: "#14b8a6" },
              { label: "Clarify", value: allEntriesCount.clarify, color: "#f59e0b" },
              { label: "Quarantined", value: allEntriesCount.quarantined, color: "#a78bfa" },
              { label: "Rejected", value: allEntriesCount.rejected, color: "#fb7185" },
            ]}
            emptyMessage="No evaluated entries"
          />
        </div>
      </div>

      {/* Filters */}
      <div className="bg-[#101929] border border-[#1f2f47] rounded-xl p-3.5 flex flex-wrap items-center gap-3 text-xs">
        <div className="flex items-center gap-2">
          <span className="text-[11px] font-semibold text-slate-400 uppercase">Case</span>
          <select
            value={caseFilter}
            onChange={(e) => setCaseFilter(e.target.value)}
            className="px-2.5 py-1.5 text-xs cw-input-dark"
          >
            <option value="all">All Investigations</option>
            {allCases.map((c) => (
              <option key={c.case_id} value={c.case_id}>{c.case_id}: {c.title}</option>
            ))}
          </select>
        </div>

        <div className="flex items-center gap-2">
          <span className="text-[11px] font-semibold text-slate-400 uppercase">Outcome</span>
          <select
            value={outcomeFilter}
            onChange={(e) => setOutcomeFilter(e.target.value)}
            className="px-2.5 py-1.5 text-xs cw-input-dark"
          >
            <option value="all">All Outcomes</option>
            <option value="ACCEPTED">ACCEPTED</option>
            <option value="NEEDS_CLARIFICATION">NEEDS_CLARIFICATION</option>
            <option value="QUARANTINED_FOR_REVIEW">QUARANTINED_FOR_REVIEW</option>
            <option value="REJECTED">REJECTED</option>
          </select>
        </div>

        <div className="flex items-center gap-2">
          <span className="text-[11px] font-semibold text-slate-400 uppercase">Status</span>
          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="px-2.5 py-1.5 text-xs cw-input-dark"
          >
            <option value="all">All Statuses</option>
            <option value="submitted">submitted</option>
            <option value="accepted">accepted</option>
            <option value="awaiting_clarification">awaiting_clarification</option>
            <option value="quarantined_for_review">quarantined_for_review</option>
            <option value="rejected_unrelated">rejected_unrelated</option>
            <option value="incorporated">incorporated</option>
          </select>
        </div>

        <span className="ml-auto text-[11px] font-mono text-slate-400">{entries.length} matching</span>
      </div>

      {/* Queue + 7-Dimension Matrix Inspector */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-4">
        <div className="xl:col-span-5">
          {loading ? (
            <LoadingCard message="Loading validation queue..." />
          ) : (
            <DataTable
              dense
              maxHeightClass="max-h-[620px]"
              rows={entries}
              rowKey={(r) => r.feedback_id}
              onRowClick={(r) => void handleSelectRow(r)}
              emptyTitle="No feedback matches these filters"
              emptyMessage="Adjust filters or submit investigator feedback to inspect the 7-dimension validation report."
              columns={[
                {
                  key: "id",
                  header: "Feedback",
                  render: (r) => (
                    <div className={selected?.feedback_id === r.feedback_id ? "text-cyan-300 font-semibold" : ""}>
                      <div className="font-mono">{r.feedback_id}</div>
                      <div className="text-[10px] text-slate-400">{r.associated_case_id || "Unassigned"}</div>
                    </div>
                  ),
                },
                {
                  key: "outcome",
                  header: "Outcome",
                  render: (r) => (
                    <span className={`px-2 py-0.5 rounded-full border text-[10px] font-semibold ${OUTCOME_BADGE[r.validation_outcome] || "bg-slate-700/40 text-slate-200 border-slate-500/40"}`}>
                      {r.validation_outcome}
                    </span>
                  ),
                },
                {
                  key: "status",
                  header: "Status",
                  render: (r) => <span className="text-[11px] text-slate-300">{r.status}</span>,
                },
              ]}
            />
          )}
        </div>

        <div className="xl:col-span-7 bg-[#101929] border border-[#1f2f47] rounded-2xl p-5 space-y-4">
          {!selected ? (
            <div className="text-center py-12 text-xs text-slate-500">
              Select a feedback record from the queue to inspect its 7-dimension validation matrix and take authorised review action.
            </div>
          ) : (
            <>
              <div className="flex flex-wrap items-start justify-between gap-2 border-b border-[#1f2f47] pb-3">
                <div className="space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <Scale className="w-4 h-4 text-cyan-400" />
                    <span className="font-mono font-bold text-slate-100">{selected.feedback_id}</span>
                    <span className={`px-2.5 py-0.5 rounded-full border text-[10px] font-semibold ${OUTCOME_BADGE[selected.validation_outcome] || "bg-slate-700/40 text-slate-200 border-slate-500/40"}`}>
                      {selected.validation_outcome}
                    </span>
                    <span className="text-[11px] px-2 py-0.5 rounded bg-[#090f1a] border border-[#2d415f] text-slate-300 font-mono">
                      {selected.context_decision}
                    </span>
                  </div>
                  <p className="text-xs text-slate-200">{selected.feedback_text}</p>
                  {selected.referenced_evidence.length > 0 && (
                    <div className="flex flex-wrap gap-1.5 pt-1">
                      {selected.referenced_evidence.map((ref, idx) => (
                        <button
                          key={idx}
                          type="button"
                          onClick={() => onOpenEvidence(ref.evidence_id)}
                          className="font-mono text-[10px] px-2 py-0.5 rounded bg-cyan-500/15 text-cyan-200 border border-cyan-500/35 hover:bg-cyan-500/25"
                        >
                          {ref.evidence_id}{ref.source_location ? `@${ref.source_location}` : ""}
                        </button>
                      ))}
                    </div>
                  )}
                </div>
                {selected.validation_override_reason && (
                  <div className="p-2 rounded-lg bg-amber-500/10 border border-amber-500/35 text-[11px] text-amber-200">
                    Override Justification: {selected.validation_override_reason}
                  </div>
                )}
              </div>

              {/* 7-Dimension Validation Matrix */}
              <div className="space-y-2">
                <h3 className="text-xs font-bold uppercase tracking-wider text-slate-300">7-Dimension Validation Matrix</h3>
                <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5 text-xs">
                  {Object.entries(DIM_LABELS).map(([key, label]) => {
                    const info = (dims[key] || {}) as Record<string, unknown>;
                    const hasInfo = Object.keys(info).length > 0;
                    const passed = Boolean(info.passed ?? info.clean ?? false);
                    const driftWarn = Boolean(info.timezone_drift_warning);
                    const hardFlag = Boolean(info.hard_timeline_mismatch || info.requires_investigator_review);
                    const issues = [
                      ...(Array.isArray(info.issues) ? info.issues : []),
                      ...(Array.isArray(info.reasons) ? info.reasons : []),
                      ...(Array.isArray(info.missing_ids) && info.missing_ids.length > 0 ? [`Missing IDs: ${info.missing_ids.join(", ")}`] : []),
                      ...(Array.isArray(info.wrong_case_ids) && info.wrong_case_ids.length > 0 ? [`Cross-case IDs: ${info.wrong_case_ids.join(", ")}`] : []),
                      ...(Array.isArray(info.location_mismatches) && info.location_mismatches.length > 0 ? [`Location mismatch: ${JSON.stringify(info.location_mismatches)}`] : []),
                    ].map(String);

                    return (
                      <div
                        key={key}
                        className={`p-3 rounded-xl border space-y-1.5 ${
                          !hasInfo
                            ? "bg-[#090f1a] border-[#1f2f47] text-slate-400"
                            : hardFlag || !passed
                              ? "bg-rose-950/30 border-rose-500/35 text-rose-100"
                              : driftWarn
                                ? "bg-amber-950/30 border-amber-500/35 text-amber-100"
                                : "bg-teal-950/25 border-teal-500/35 text-teal-100"
                        }`}
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-semibold text-[11px]">{label}</span>
                          {!hasInfo ? (
                            <span className="text-[10px] font-mono text-slate-500">N/A</span>
                          ) : hardFlag || !passed ? (
                            <span className="inline-flex items-center gap-1 text-[10px] font-semibold text-rose-300">
                              <AlertTriangle className="w-3 h-3" /> FLAGGED
                            </span>
                          ) : driftWarn ? (
                            <span className="inline-flex items-center gap-1 text-[10px] font-semibold text-amber-300">
                              <Clock className="w-3 h-3" /> ±48h DRIFT
                            </span>
                          ) : (
                            <span className="inline-flex items-center gap-1 text-[10px] font-semibold text-teal-300">
                              <CheckCircle2 className="w-3 h-3" /> PASSED
                            </span>
                          )}
                        </div>
                        {typeof info.note === "string" && info.note && (
                          <div className="text-[11px] text-slate-300">{info.note}</div>
                        )}
                        {typeof info.reason === "string" && info.reason && (
                          <div className="text-[11px] text-slate-300">{info.reason}</div>
                        )}
                        {issues.length > 0 && (
                          <ul className="list-disc pl-4 text-[11px] space-y-0.5 text-slate-200">
                            {issues.map((it, idx) => <li key={idx}>{it}</li>)}
                          </ul>
                        )}
                        {key === "E_timeline_consistency" && typeof info.max_delta_hours === "number" && (
                          <div className="text-[10px] font-mono text-slate-400">
                            Max Δ: {info.max_delta_hours.toFixed(1)}h (soft warning: ±48h · hard flag: ±720h / 30d; evidence never auto-rejected)
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              </div>

              {(selected.validation_report?.clarification_questions || []).length > 0 && (
                <div className="p-3 rounded-xl bg-amber-500/10 border border-amber-500/35 text-xs text-amber-200 space-y-1">
                  <div className="font-semibold flex items-center gap-1.5">
                    <HelpCircle className="w-3.5 h-3.5" />
                    Clarification Questions Raised by Gateway
                  </div>
                  <ul className="list-disc pl-5 text-[11px] space-y-0.5">
                    {selected.validation_report.clarification_questions.map((q, i) => <li key={i}>{q}</li>)}
                  </ul>
                </div>
              )}

              {/* Authorised Human Review Panel */}
              <div className="p-4 rounded-xl bg-[#090f1a] border border-[#1f2f47] space-y-3 text-xs">
                <div className="font-semibold text-slate-100">Authorised Investigator Gate Decision</div>
                <input
                  value={reviewNotes}
                  onChange={(e) => setReviewNotes(e.target.value)}
                  placeholder="Optional review note (logged to audit trail & feedback history)"
                  className="w-full px-3 py-2 text-xs cw-input-dark"
                />
                {needsOverride && (
                  <div className="space-y-1">
                    <label className="block text-[11px] font-semibold text-amber-300">
                      Mandatory Override Justification (min 10 characters required to accept/incorporate {selected.validation_outcome})
                    </label>
                    <input
                      value={overrideReason}
                      onChange={(e) => setOverrideReason(e.target.value)}
                      data-testid="validation-override-reason-input"
                      placeholder="Explain specific forensic basis for overriding gateway hold..."
                      className="w-full px-3 py-2 text-xs cw-input-dark border-amber-500/40"
                    />
                    <div className="text-[10px] font-mono text-slate-400">
                      {overrideReason.trim().length}/10 characters minimum
                    </div>
                  </div>
                )}
                <div className="flex flex-wrap gap-2">
                  <button
                    type="button"
                    disabled={busy || (needsOverride && overrideReason.trim().length < 10)}
                    onClick={() => void handleDecision("accept")}
                    className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-blue-600 hover:bg-blue-500 text-white font-semibold disabled:opacity-40"
                  >
                    Accept
                  </button>
                  <button
                    type="button"
                    disabled={busy || (needsOverride && overrideReason.trim().length < 10)}
                    onClick={() => void handleDecision("incorporate")}
                    className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-teal-600 hover:bg-teal-500 text-white font-semibold disabled:opacity-40"
                  >
                    <CheckCircle2 className="w-3.5 h-3.5" />
                    Verify &amp; Incorporate
                  </button>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => void handleDecision("quarantine")}
                    className="px-3 py-1.5 rounded-lg border border-violet-500/40 bg-violet-500/15 hover:bg-violet-500/25 text-violet-200 font-semibold"
                  >
                    Quarantine
                  </button>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => void handleDecision("reject")}
                    className="px-3 py-1.5 rounded-lg border border-rose-500/40 bg-rose-500/15 hover:bg-rose-500/25 text-rose-200 font-semibold"
                  >
                    Reject
                  </button>
                </div>
              </div>

              {/* History */}
              <div className="space-y-1.5">
                <div className="text-[11px] font-semibold text-slate-400 uppercase flex items-center gap-1.5">
                  <History className="w-3.5 h-3.5 text-cyan-400" />
                  Immutable Status History ({history.length})
                </div>
                {history.length === 0 ? (
                  <div className="text-[11px] text-slate-500">No transition records yet.</div>
                ) : (
                  <div className="space-y-1.5 max-h-40 overflow-y-auto pr-1">
                    {history.map((ev) => (
                      <div key={ev.event_id} className="p-2 rounded-lg bg-[#090f1a] border border-[#1f2f47] text-[11px] flex flex-wrap justify-between gap-2">
                        <div>
                          <span className="font-mono text-cyan-300">{ev.from_status ? `${ev.from_status} → ` : ""}{ev.to_status}</span>
                          {ev.reason && <span className="text-slate-300 ml-2">{ev.reason}</span>}
                        </div>
                        <span className="font-mono text-[10px] text-slate-500">{ev.actor}</span>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
};
