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
  ACCEPTED: "bg-[#7FB897]/10 text-[#8FC4A5] border-[#7FB897]/35",
  NEEDS_CLARIFICATION: "bg-[#D99844]/12 text-[#E0B46C] border-[#D99844]/35",
  QUARANTINED_FOR_REVIEW: "bg-[#1B1814] text-[#E0B46C] border-dashed border-[#D99844]/45",
  REJECTED: "bg-[#C96862]/12 text-[#E09B97] border-[#C96862]/35",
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
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg text-xs font-medium border border-[#383229] bg-[#1B1814] hover:bg-[#231F1A] text-[#F0ECE3]"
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
        <MetricCard label="Accepted" value={allEntriesCount.accepted} subtitle="Cleared all 7 gates" accent="success" icon={ShieldCheck} />
        <MetricCard label="Needs Clarification" value={allEntriesCount.clarify} subtitle="Ambiguous or ±30d drift" accent="warning" icon={HelpCircle} />
        <MetricCard label="Quarantined" value={allEntriesCount.quarantined} subtitle="Contamination / review hold" accent="neutral" icon={ShieldAlert} />
        <MetricCard label="Rejected" value={allEntriesCount.rejected} subtitle="Invalid / unrelated / no proof" accent="danger" icon={XCircle} />
        <div className="bg-[#141210] border border-[#26221C] rounded-md p-3 flex items-center justify-center">
          <ForensicDonutChart
            centerLabel="Total"
            data={[
              { label: "Accepted", value: allEntriesCount.accepted, color: "#7FB897" },
              { label: "Clarify", value: allEntriesCount.clarify, color: "#D99844" },
              { label: "Quarantined", value: allEntriesCount.quarantined, color: "#918878" },
              { label: "Rejected", value: allEntriesCount.rejected, color: "#C96862" },
            ]}
            emptyMessage="No evaluated entries"
          />
        </div>
      </div>

      {/* Filters */}
      <div className="bg-[#141210] border border-[#26221C] rounded-md p-3.5 flex flex-wrap items-center gap-3 text-xs">
        <div className="flex items-center gap-2">
          <span className="text-xs font-medium text-[#918878]">Case</span>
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
          <span className="text-xs font-medium text-[#918878]">Outcome</span>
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
          <span className="text-xs font-medium text-[#918878]">Status</span>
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

        <span className="ml-auto text-[11px] font-mono text-[#918878]">{entries.length} matching</span>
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
                    <div className={selected?.feedback_id === r.feedback_id ? "text-[#D8BC88] font-semibold" : ""}>
                      <div className="font-mono">{r.feedback_id}</div>
                      <div className="text-[11px] text-[#918878]">{r.associated_case_id || "Unassigned"}</div>
                    </div>
                  ),
                },
                {
                  key: "outcome",
                  header: "Outcome",
                  render: (r) => (
                    <span className={`px-2 py-0.5 rounded border text-[11px] font-semibold ${OUTCOME_BADGE[r.validation_outcome] || "bg-[#1B1814] text-[#F0ECE3] border-[#383229]"}`}>
                      {r.validation_outcome}
                    </span>
                  ),
                },
                {
                  key: "status",
                  header: "Status",
                  render: (r) => <span className="text-[11px] text-[#B8B0A0]">{r.status}</span>,
                },
              ]}
            />
          )}
        </div>

        <div className="xl:col-span-7 bg-[#141210] border border-[#26221C] rounded-lg p-5 space-y-4">
          {!selected ? (
            <div className="text-center py-12 text-xs text-[#7A7164]">
              Select a feedback record from the queue to inspect its 7-dimension validation matrix and take authorised review action.
            </div>
          ) : (
            <>
              <div className="flex flex-wrap items-start justify-between gap-2 border-b border-[#26221C] pb-3">
                <div className="space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <Scale className="w-4 h-4 text-[#C8A972]" />
                    <span className="font-mono font-bold text-[#F0ECE3]">{selected.feedback_id}</span>
                    <span className={`px-2.5 py-0.5 rounded border text-[11px] font-semibold ${OUTCOME_BADGE[selected.validation_outcome] || "bg-[#1B1814] text-[#F0ECE3] border-[#383229]"}`}>
                      {selected.validation_outcome}
                    </span>
                    <span className="text-[11px] px-2 py-0.5 rounded bg-[#090807] border border-[#383229] text-[#B8B0A0] font-mono">
                      {selected.context_decision}
                    </span>
                  </div>
                  <p className="text-xs text-[#F0ECE3]">{selected.feedback_text}</p>
                  {selected.referenced_evidence.length > 0 && (
                    <div className="flex flex-wrap gap-1.5 pt-1">
                      {selected.referenced_evidence.map((ref, idx) => (
                        <button
                          key={idx}
                          type="button"
                          onClick={() => onOpenEvidence(ref.evidence_id)}
                          className="font-mono text-[11px] px-2 py-0.5 rounded bg-[#C8A972]/15 text-[#D8BC88] border border-[#C8A972]/35 hover:bg-[#C8A972]/25"
                        >
                          {ref.evidence_id}{ref.source_location ? `@${ref.source_location}` : ""}
                        </button>
                      ))}
                    </div>
                  )}
                </div>
                {selected.validation_override_reason && (
                  <div className="p-2 rounded-lg bg-[#D99844]/10 border border-[#D99844]/35 text-[11px] text-[#E0B46C]">
                    Override Justification: {selected.validation_override_reason}
                  </div>
                )}
              </div>

              {/* 7-Dimension Validation Matrix */}
              <div className="space-y-2">
                <h3 className="text-xs font-semibold text-[#B8B0A0]">7-Dimension Validation Matrix</h3>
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
                        className={`p-3 rounded-md border space-y-1.5 ${
                          !hasInfo
                            ? "bg-[#090807] border-[#26221C] text-[#918878]"
                            : hardFlag || !passed
                              ? "bg-[#C96862]/12 border-[#C96862]/35 text-[#F0ECE3]"
                              : driftWarn
                                ? "bg-[#D99844]/10 border-[#D99844]/35 text-[#F0ECE3]"
                                : "bg-[#7FB897]/10 border-[#7FB897]/35 text-[#F0ECE3]"
                        }`}
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-semibold text-[11px]">{label}</span>
                          {!hasInfo ? (
                            <span className="text-[11px] font-mono text-[#7A7164]">N/A</span>
                          ) : hardFlag || !passed ? (
                            <span className="inline-flex items-center gap-1 text-[11px] font-semibold text-[#E09B97]">
                              <AlertTriangle className="w-3 h-3" /> FLAGGED
                            </span>
                          ) : driftWarn ? (
                            <span className="inline-flex items-center gap-1 text-[11px] font-semibold text-[#E0B46C]">
                              <Clock className="w-3 h-3" /> ±48h DRIFT
                            </span>
                          ) : (
                            <span className="inline-flex items-center gap-1 text-[11px] font-semibold text-[#8FC4A5]">
                              <CheckCircle2 className="w-3 h-3" /> PASSED
                            </span>
                          )}
                        </div>
                        {typeof info.note === "string" && info.note && (
                          <div className="text-[11px] text-[#B8B0A0]">{info.note}</div>
                        )}
                        {typeof info.reason === "string" && info.reason && (
                          <div className="text-[11px] text-[#B8B0A0]">{info.reason}</div>
                        )}
                        {issues.length > 0 && (
                          <ul className="list-disc pl-4 text-[11px] space-y-0.5 text-[#F0ECE3]">
                            {issues.map((it, idx) => <li key={idx}>{it}</li>)}
                          </ul>
                        )}
                        {key === "E_timeline_consistency" && typeof info.max_delta_hours === "number" && (
                          <div className="text-[11px] font-mono text-[#918878]">
                            Max Δ: {info.max_delta_hours.toFixed(1)}h (soft warning: ±48h · hard flag: ±720h / 30d; evidence never auto-rejected)
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              </div>

              {(selected.validation_report?.clarification_questions || []).length > 0 && (
                <div className="p-3 rounded-md bg-[#D99844]/10 border border-[#D99844]/35 text-xs text-[#E0B46C] space-y-1">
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
              <div className="p-4 rounded-md bg-[#090807] border border-[#26221C] space-y-3 text-xs">
                <div className="font-semibold text-[#F0ECE3]">Authorised Investigator Gate Decision</div>
                <input
                  value={reviewNotes}
                  onChange={(e) => setReviewNotes(e.target.value)}
                  placeholder="Optional review note (logged to audit trail & feedback history)"
                  className="w-full px-3 py-2 text-xs cw-input-dark"
                />
                {needsOverride && (
                  <div className="space-y-1">
                    <label className="block text-[11px] font-semibold text-[#E0B46C]">
                      Mandatory Override Justification (min 10 characters required to accept/incorporate {selected.validation_outcome})
                    </label>
                    <input
                      value={overrideReason}
                      onChange={(e) => setOverrideReason(e.target.value)}
                      data-testid="validation-override-reason-input"
                      placeholder="Explain specific forensic basis for overriding gateway hold..."
                      className="w-full px-3 py-2 text-xs cw-input-dark border-[#D99844]/40"
                    />
                    <div className="text-[11px] font-mono text-[#918878]">
                      {overrideReason.trim().length}/10 characters minimum
                    </div>
                  </div>
                )}
                <div className="flex flex-wrap gap-2">
                  <button
                    type="button"
                    disabled={busy || (needsOverride && overrideReason.trim().length < 10)}
                    onClick={() => void handleDecision("accept")}
                    className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-[#C8A972] hover:bg-[#D6BA86] text-[#120F0B] font-semibold disabled:opacity-40"
                  >
                    Accept
                  </button>
                  <button
                    type="button"
                    disabled={busy || (needsOverride && overrideReason.trim().length < 10)}
                    onClick={() => void handleDecision("incorporate")}
                    className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-[#2E5A44] hover:bg-[#3A6E54] text-[#F0ECE3] font-semibold disabled:opacity-40"
                  >
                    <CheckCircle2 className="w-3.5 h-3.5" />
                    Verify &amp; Incorporate
                  </button>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => void handleDecision("quarantine")}
                    className="px-3 py-1.5 rounded-lg border border-dashed border-[#D99844]/45 bg-[#D99844]/10 hover:bg-[#D99844]/18 text-[#E0B46C] font-semibold"
                  >
                    Quarantine
                  </button>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => void handleDecision("reject")}
                    className="px-3 py-1.5 rounded-lg border border-[#C96862]/40 bg-[#C96862]/12 hover:bg-[#C96862]/20 text-[#E09B97] font-semibold"
                  >
                    Reject
                  </button>
                </div>
              </div>

              {/* History */}
              <div className="space-y-1.5">
                <div className="text-xs font-medium text-[#918878] flex items-center gap-1.5">
                  <History className="w-3.5 h-3.5 text-[#C8A972]" />
                  Immutable Status History ({history.length})
                </div>
                {history.length === 0 ? (
                  <div className="text-[11px] text-[#7A7164]">No transition records yet.</div>
                ) : (
                  <div className="space-y-1.5 max-h-40 overflow-y-auto pr-1">
                    {history.map((ev) => (
                      <div key={ev.event_id} className="p-2 rounded-lg bg-[#090807] border border-[#26221C] text-[11px] flex flex-wrap justify-between gap-2">
                        <div>
                          <span className="font-mono text-[#D8BC88]">{ev.from_status ? `${ev.from_status} → ` : ""}{ev.to_status}</span>
                          {ev.reason && <span className="text-[#B8B0A0] ml-2">{ev.reason}</span>}
                        </div>
                        <span className="font-mono text-[11px] text-[#7A7164]">{ev.actor}</span>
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
