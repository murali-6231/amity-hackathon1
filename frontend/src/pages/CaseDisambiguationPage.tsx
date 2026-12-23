import React, { useEffect, useState } from "react";
import {
  AlertTriangle,
  ArrowRightLeft,
  CheckCircle2,
  GitBranch,
  MessageSquareWarning,
  Plus,
  ShieldAlert,
} from "lucide-react";
import { api } from "../api";
import { DataTable } from "../components/DataTable";
import { LoadingCard, WorkspaceBanners, WorkspaceHeader } from "../components/InnovationPrimitives";
import { MetricCard } from "../components/MetricCard";
import type { CaseRecord, FeedbackContextSession, FeedbackEntryRecord, SectionId } from "../types";

interface Props {
  activeCase: CaseRecord;
  allCases: CaseRecord[];
  onSwitchActiveCase: (caseId: string) => void;
  onNavigate: (sec: SectionId) => void;
}

const CONTEXT_STATE_STYLES: Record<string, string> = {
  AMBIGUOUS: "bg-[#D99844]/12 text-[#E0B46C] border-[#D99844]/40",
  PROVISIONALLY_IDENTIFIED: "bg-[#1B1814] text-[#F0ECE3] border-[#383229]",
  CONFIRMED: "bg-[#7FB897]/10 text-[#8FC4A5] border-[#7FB897]/40",
  CONTEXT_CONFLICT: "bg-[#C96862]/12 text-[#E09B97] border-[#C96862]/40",
  MULTI_CASE: "bg-[#C8A972]/10 text-[#D8BC88] border-[#C8A972]/35",
  QUARANTINED: "bg-[#1B1814] text-[#E0B46C] border-dashed border-[#D99844]/45",
};

export const CaseDisambiguationPage: React.FC<Props> = ({
  activeCase,
  allCases,
  onSwitchActiveCase,
  onNavigate,
}) => {
  const [contexts, setContexts] = useState<FeedbackContextSession[]>([]);
  const [selectedContextId, setSelectedContextId] = useState<string>("");
  const [scopeAll, setScopeAll] = useState(true);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);

  // Resolution state
  const [targetCaseId, setTargetCaseId] = useState("");
  const [multiCaseSelection, setMultiCaseSelection] = useState<string[]>([]);
  const [clarificationNote, setClarificationNote] = useState("");

  // New context launcher
  const [newContextCaseId, setNewContextCaseId] = useState(activeCase.case_id);
  const [newContextReason, setNewContextReason] = useState("");

  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  const loadContexts = async () => {
    setLoading(true);
    setError(null);
    try {
      const list = await api.listFeedbackContexts(scopeAll ? undefined : activeCase.case_id);
      setContexts(list);
      if (selectedContextId && list.some((c) => c.context_id === selectedContextId)) {
        // Keep selection
      } else {
        setSelectedContextId(list[0]?.context_id || "");
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load case disambiguation sessions.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    setNewContextCaseId(activeCase.case_id);
    void loadContexts();
  }, [activeCase.case_id, scopeAll]);

  const activeSession = contexts.find((c) => c.context_id === selectedContextId) || null;
  const latestEntry: FeedbackEntryRecord | null =
    activeSession && activeSession.entries && activeSession.entries.length > 0
      ? activeSession.entries[activeSession.entries.length - 1]
      : null;

  const handleClarify = async (
    action: "confirm_case" | "switch_case" | "confirm_multi_case" | "quarantine" | "clarify_text"
  ) => {
    if (!latestEntry) return;
    if ((action === "confirm_case" || action === "switch_case") && !targetCaseId) {
      setError("Please select a target investigation case first.");
      return;
    }
    if (action === "confirm_multi_case" && multiCaseSelection.length < 2) {
      setError("Select at least 2 investigation cases for a multi-case observation.");
      return;
    }
    setBusy(true);
    setError(null);
    setSuccess(null);
    try {
      const res = await api.clarifyFeedback(latestEntry.feedback_id, {
        action,
        intended_case_id: action === "confirm_case" || action === "switch_case" ? targetCaseId : undefined,
        multi_case_ids: action === "confirm_multi_case" ? multiCaseSelection : undefined,
        clarification_note: clarificationNote.trim() || undefined,
      });
      setClarificationNote("");
      setSuccess(
        `Resolved ${latestEntry.feedback_id}: context state is now ${res.context_session.context_state}${
          res.previous_context_preserved ? ` (previous context ${res.previous_context_preserved} preserved immutably)` : ""
        }. Validation outcome: ${res.feedback.validation_outcome}.`
      );
      await loadContexts();
      setSelectedContextId(res.context_session.context_id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Context disambiguation action failed.");
    } finally {
      setBusy(false);
    }
  };

  const handleOpenNewContext = async () => {
    if (!newContextCaseId) return;
    setBusy(true);
    setError(null);
    setSuccess(null);
    try {
      const ctx = await api.switchFeedbackContext(
        newContextCaseId,
        newContextReason.trim() || "Manual case-scoped context opened from Case Disambiguation."
      );
      setNewContextReason("");
      setSuccess(`Opened isolated feedback context ${ctx.context_id} scoped to ${newContextCaseId}.`);
      await loadContexts();
      setSelectedContextId(ctx.context_id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to open new case-scoped context.");
    } finally {
      setBusy(false);
    }
  };

  const stateCounts = {
    total: contexts.length,
    ambiguous: contexts.filter((c) => c.context_state === "AMBIGUOUS" || c.context_state === "PROVISIONALLY_IDENTIFIED").length,
    conflicts: contexts.filter((c) => c.context_state === "CONTEXT_CONFLICT").length,
    multiCase: contexts.filter((c) => c.context_state === "MULTI_CASE").length,
    confirmed: contexts.filter((c) => c.context_state === "CONFIRMED").length,
  };

  // Build C(t) before vs after comparison for latest entry
  const beforeMap = new Map((latestEntry?.candidate_cases_before || []).map((c) => [c.case_id, c]));
  const afterCandidates = latestEntry?.candidate_cases_after || activeSession?.candidate_cases || [];

  return (
    <div className="space-y-5">
      <WorkspaceHeader
        activeCase={activeCase}
        title="Progressive Case Disambiguation"
        subtitle="Track multi-turn case identity scores C(t), detect context conflicts and cross-case references, and require explicit investigator resolution before assigning ambiguous records."
        onRefresh={() => void loadContexts()}
        loading={loading}
        rightSlot={
          <button
            type="button"
            onClick={() => onNavigate("feedback")}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg text-xs font-medium border border-[#383229] bg-[#1B1814] hover:bg-[#231F1A] text-[#F0ECE3]"
          >
            Submit Feedback
          </button>
        }
      />

      <WorkspaceBanners
        error={error}
        success={success}
        onDismissError={() => setError(null)}
        onDismissSuccess={() => setSuccess(null)}
      />

      {/* Metrics */}
      <div className="grid grid-cols-2 lg:grid-cols-5 gap-3">
        <MetricCard label="Context Sessions" value={stateCounts.total} subtitle={scopeAll ? "All investigations" : activeCase.case_id} accent="brass" icon={GitBranch} />
        <MetricCard label="Ambiguous / Provisional" value={stateCounts.ambiguous} subtitle="Clarification needed" accent="warning" icon={MessageSquareWarning} />
        <MetricCard label="Context Conflicts" value={stateCounts.conflicts} subtitle="Strict separation active" accent="danger" icon={AlertTriangle} />
        <MetricCard label="Multi-Case Sessions" value={stateCounts.multiCase} subtitle="Cross-case validated" accent="neutral" icon={ArrowRightLeft} />
        <MetricCard label="Confirmed Contexts" value={stateCounts.confirmed} subtitle="Locked to single case" accent="success" icon={CheckCircle2} />
      </div>

      {/* Start Isolated Case-Scoped Context */}
      <div className="bg-[#141210] border border-[#26221C] rounded-md p-4 flex flex-wrap items-center gap-3 text-xs">
        <span className="font-semibold text-[#F0ECE3] flex items-center gap-1.5">
          <Plus className="w-3.5 h-3.5 text-[#C8A972]" />
          Open New Case-Scoped Context:
        </span>
        <select
          value={newContextCaseId}
          onChange={(e) => setNewContextCaseId(e.target.value)}
          className="px-2.5 py-1.5 text-xs cw-input-dark"
        >
          {allCases.map((c) => (
            <option key={c.case_id} value={c.case_id}>
              {c.case_id} ({c.status}): {c.title}
            </option>
          ))}
        </select>
        <input
          value={newContextReason}
          onChange={(e) => setNewContextReason(e.target.value)}
          placeholder="Optional reason for switching context..."
          className="px-3 py-1.5 text-xs cw-input-dark flex-1 min-w-[200px]"
        />
        <button
          type="button"
          disabled={busy}
          onClick={() => void handleOpenNewContext()}
          className="px-3.5 py-1.5 rounded-lg bg-[#C8A972] hover:bg-[#D6BA86] text-[#120F0B] font-semibold disabled:opacity-50"
        >
          Open Isolated Context
        </button>

        <div className="ml-auto inline-flex rounded-lg border border-[#26221C] bg-[#090807] p-0.5 text-[11px]">
          <button
            type="button"
            onClick={() => setScopeAll(true)}
            className={`px-2.5 py-1 rounded-md ${scopeAll ? "bg-[#1B1814] text-[#D8BC88] border border-[#C8A972]/30" : "text-[#918878]"}`}
          >
            All
          </button>
          <button
            type="button"
            onClick={() => setScopeAll(false)}
            className={`px-2.5 py-1 rounded-md ${!scopeAll ? "bg-[#1B1814] text-[#D8BC88] border border-[#C8A972]/30" : "text-[#918878]"}`}
          >
            {activeCase.case_id}
          </button>
        </div>
      </div>

      <div className="grid grid-cols-1 xl:grid-cols-12 gap-4">
        {/* Session List */}
        <div className="xl:col-span-4">
          {loading ? (
            <LoadingCard message="Loading disambiguation contexts..." />
          ) : (
            <DataTable
              dense
              maxHeightClass="max-h-[650px]"
              rows={contexts}
              rowKey={(r) => r.context_id}
              onRowClick={(r) => {
                setSelectedContextId(r.context_id);
                setTargetCaseId("");
                setMultiCaseSelection(r.explicit_multi_case_ids || []);
              }}
              emptyTitle="No disambiguation sessions yet"
              emptyMessage="Submit feedback without an explicit case ID or open a new case-scoped context above."
              columns={[
                {
                  key: "ctx",
                  header: "Context ID",
                  render: (r) => (
                    <div className={selectedContextId === r.context_id ? "text-[#D8BC88] font-semibold" : ""}>
                      <div className="font-mono text-[11px]">{r.context_id}</div>
                      <div className="text-[11px] text-[#918878]">seq #{r.sequence_count} · {r.confirmed_case_id || r.ui_active_case_id || "unassigned"}</div>
                    </div>
                  ),
                },
                {
                  key: "state",
                  header: "State",
                  render: (r) => (
                    <span className={`px-2 py-0.5 rounded border text-[11px] font-semibold ${CONTEXT_STATE_STYLES[r.context_state] || "bg-[#1B1814] text-[#F0ECE3] border-[#383229]"}`}>
                      {r.context_state}
                    </span>
                  ),
                },
              ]}
            />
          )}
        </div>

        {/* Active Session Detail */}
        <div className="xl:col-span-8 bg-[#141210] border border-[#26221C] rounded-lg p-5 space-y-4">
          {!activeSession ? (
            <div className="text-center py-12 text-xs text-[#7A7164]">
              Select a context session to inspect candidate case scores C(t) and resolve ambiguous references.
            </div>
          ) : (
            <>
              <div className="flex flex-wrap items-start justify-between gap-2 border-b border-[#26221C] pb-3">
                <div className="space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-mono font-bold text-[#F0ECE3]">{activeSession.context_id}</span>
                    <span className={`px-2.5 py-0.5 rounded border text-[11px] font-semibold ${CONTEXT_STATE_STYLES[activeSession.context_state] || "bg-[#1B1814] text-[#F0ECE3] border-[#383229]"}`}>
                      {activeSession.context_state}
                    </span>
                    <span className="text-[11px] font-mono text-[#918878]">
                      turns: {activeSession.sequence_count}
                    </span>
                  </div>
                  <p className="text-xs text-[#B8B0A0]">{activeSession.status_reason || "Strict separation between investigation contexts is enforced."}</p>
                  {activeSession.explicit_multi_case_ids.length > 0 && (
                    <div className="text-[11px] text-[#D8BC88] font-mono">
                      Scoped Multi-Case IDs: {activeSession.explicit_multi_case_ids.join(", ")}
                    </div>
                  )}
                </div>

                {activeSession.confirmed_case_id && activeSession.confirmed_case_id !== activeCase.case_id && (
                  <button
                    type="button"
                    onClick={() => onSwitchActiveCase(activeSession.confirmed_case_id!)}
                    className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-[#1B1814] hover:bg-[#231F1A] border border-[#C8A972]/45 text-xs text-[#D8BC88]"
                  >
                    Switch UI to {activeSession.confirmed_case_id}
                  </button>
                )}
              </div>

              {activeSession.clarification_prompt && (
                <div className="p-3.5 rounded-md bg-[#D99844]/10 border border-[#D99844]/35 text-xs text-[#F0ECE3] flex items-start gap-2.5">
                  <MessageSquareWarning className="w-4 h-4 text-[#E0B46C] shrink-0 mt-0.5" />
                  <span>{activeSession.clarification_prompt}</span>
                </div>
              )}

              {/* Candidate Cases C(t) Tier 1-4 Comparison Table */}
              <div className="space-y-2">
                <h3 className="text-xs font-semibold text-[#B8B0A0]">
                  Candidate Cases C(t) — Turn-by-Turn Tier 1–4 Score Matrix
                </h3>
                <DataTable
                  dense
                  rows={afterCandidates}
                  rowKey={(c) => c.case_id}
                  emptyTitle="No candidate case scores recorded"
                  emptyMessage="Scores are computed automatically whenever feedback is submitted through the gateway."
                  columns={[
                    {
                      key: "case",
                      header: "Investigation",
                      render: (c) => (
                        <div>
                          <div className="font-mono font-semibold text-[#D8BC88]">{c.case_id}</div>
                          <div className="text-[11px] text-[#918878]">{c.title} ({c.case_status})</div>
                          {c.plausible && (
                            <span className="inline-block mt-0.5 px-1.5 py-0.5 rounded bg-[#7FB897]/10 text-[#8FC4A5] border border-[#7FB897]/30 text-[11px] font-semibold">
                              PLAUSIBLE
                            </span>
                          )}
                          {c.excluded_by_evidence && (
                            <span className="inline-block mt-0.5 ml-1 px-1.5 py-0.5 rounded bg-[#1B1814] text-[#B8B0A0] text-[11px]">
                              REDUCED
                            </span>
                          )}
                        </div>
                      ),
                    },
                    {
                      key: "before_after",
                      header: "Before → After",
                      align: "right",
                      render: (c) => {
                        const prev = beforeMap.get(c.case_id);
                        return (
                          <div className="font-mono text-[11px]">
                            <span className="text-[#918878]">{prev ? prev.cumulative_score.toFixed(2) : "—"}</span>
                            <span className="text-[#7A7164] mx-1">→</span>
                            <span className="text-[#D8BC88] font-semibold">{c.cumulative_score.toFixed(2)}</span>
                            <div className="text-[11px] text-[#7A7164]">Δ step {c.step_score >= 0 ? "+" : ""}{c.step_score.toFixed(2)}</div>
                          </div>
                        );
                      },
                    },
                    {
                      key: "tiers",
                      header: "Tier 1 / 2 / 3 / 4",
                      align: "center",
                      render: (c) => (
                        <div className="font-mono text-[11px] text-[#B8B0A0]">
                          {c.tier1_explicit.toFixed(1)} / {c.tier2_entities.toFixed(1)} / {c.tier3_temporal.toFixed(1)} / {c.tier4_semantic.toFixed(1)}
                        </div>
                      ),
                    },
                    {
                      key: "signals",
                      header: "Signals & Conflicts",
                      render: (c) => (
                        <div className="text-[11px] space-y-0.5 max-w-xs">
                          {c.supporting_signals.length > 0 && (
                            <div className="text-[#8FC4A5]">+ {c.supporting_signals.slice(0, 2).join("; ")}</div>
                          )}
                          {c.conflicting_signals.length > 0 && (
                            <div className="text-[#E09B97]">! {c.conflicting_signals.slice(0, 2).join("; ")}</div>
                          )}
                          {c.matched_entities.length > 0 && (
                            <div className="text-[#918878]">Entities: {c.matched_entities.slice(0, 4).join(", ")}</div>
                          )}
                        </div>
                      ),
                    },
                  ]}
                />
              </div>

              {/* Explicit Investigator Resolution */}
              {latestEntry ? (
                <div className="p-4 rounded-md bg-[#090807] border border-[#26221C] space-y-3 text-xs">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-semibold text-[#F0ECE3]">
                      Explicit Resolution for Latest Turn ({latestEntry.feedback_id})
                    </span>
                    <span className="text-[11px] font-mono text-[#918878]">outcome: {latestEntry.validation_outcome}</span>
                  </div>

                  <p className="text-[11px] text-[#B8B0A0] bg-[#100F0D] p-2.5 rounded-lg border border-[#26221C]">
                    {latestEntry.feedback_text}
                  </p>

                  <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
                    <select
                      value={targetCaseId}
                      onChange={(e) => setTargetCaseId(e.target.value)}
                      className="px-3 py-2 text-xs cw-input-dark"
                    >
                      <option value="">Select target case to confirm or switch...</option>
                      {allCases.map((c) => (
                        <option key={c.case_id} value={c.case_id}>
                          {c.case_id} ({c.status}): {c.title}
                        </option>
                      ))}
                    </select>
                    <input
                      value={clarificationNote}
                      onChange={(e) => setClarificationNote(e.target.value)}
                      placeholder="Optional clarification note..."
                      className="px-3 py-2 text-xs cw-input-dark"
                    />
                  </div>

                  <div className="flex flex-wrap gap-2">
                    <button
                      type="button"
                      disabled={busy || !targetCaseId}
                      onClick={() => void handleClarify("confirm_case")}
                      className="px-3 py-1.5 rounded-lg bg-[#2E5A44] hover:bg-[#3A6E54] text-[#F0ECE3] font-semibold disabled:opacity-40"
                    >
                      Confirm Case
                    </button>
                    <button
                      type="button"
                      disabled={busy || !targetCaseId}
                      onClick={() => void handleClarify("switch_case")}
                      className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-[#C8A972] hover:bg-[#D6BA86] text-[#120F0B] font-semibold disabled:opacity-40"
                    >
                      <ArrowRightLeft className="w-3.5 h-3.5" />
                      Switch Case (New Context)
                    </button>
                    <button
                      type="button"
                      disabled={busy || !clarificationNote.trim()}
                      onClick={() => void handleClarify("clarify_text")}
                      className="px-3 py-1.5 rounded-lg border border-[#383229] bg-[#1B1814] hover:bg-[#231F1A] text-[#F0ECE3] font-medium disabled:opacity-40"
                    >
                      Add Clarification Note
                    </button>
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => void handleClarify("quarantine")}
                      className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg border border-dashed border-[#D99844]/45 bg-[#D99844]/10 hover:bg-[#D99844]/18 text-[#E0B46C] font-semibold"
                    >
                      <ShieldAlert className="w-3.5 h-3.5" />
                      Quarantine
                    </button>
                  </div>

                  {/* Multi-Case Observation Selector — ALL cases shown without truncation */}
                  {allCases.length >= 2 && (
                    <div className="pt-2 border-t border-[#26221C] space-y-2">
                      <div className="text-[11px] font-semibold text-[#D8BC88]">
                        Multi-Case Observation (ALL {allCases.length} Cases Shown — validated through gateway across every selected case):
                      </div>
                      <div className="flex flex-wrap gap-2 max-h-36 overflow-y-auto p-2 rounded-lg bg-[#100F0D] border border-[#26221C]">
                        {allCases.map((c) => {
                          const checked = multiCaseSelection.includes(c.case_id);
                          return (
                            <label
                              key={c.case_id}
                              className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg border text-[11px] cursor-pointer ${
                                checked
                                  ? "bg-[#C8A972]/15 border-[#C8A972]/55 text-[#F0ECE3]"
                                  : "bg-[#141210] border-[#383229] text-[#B8B0A0]"
                              }`}
                            >
                              <input
                                type="checkbox"
                                checked={checked}
                                onChange={(e) =>
                                  setMultiCaseSelection((prev) =>
                                    e.target.checked ? [...prev, c.case_id] : prev.filter((x) => x !== c.case_id)
                                  )
                                }
                              />
                              <span className="font-mono">{c.case_id}</span>
                              <span className="text-[#918878] text-[11px] truncate max-w-[140px]">{c.title}</span>
                            </label>
                          );
                        })}
                      </div>
                      <button
                        type="button"
                        disabled={busy || multiCaseSelection.length < 2}
                        onClick={() => void handleClarify("confirm_multi_case")}
                        className="px-3 py-1.5 rounded-lg bg-[#C8A972] hover:bg-[#D6BA86] text-[#120F0B] font-semibold disabled:opacity-40"
                      >
                        Confirm Multi-Case ({multiCaseSelection.length} selected)
                      </button>
                    </div>
                  )}
                </div>
              ) : (
                <div className="p-4 rounded-md bg-[#090807] border border-dashed border-[#383229] text-xs text-[#918878]">
                  No feedback turns have been submitted in this isolated context session yet.
                </div>
              )}

              {/* Context Turn Log */}
              {activeSession.entries.length > 0 && (
                <div className="space-y-1.5">
                  <div className="text-xs font-medium text-[#918878]">
                    Session Turn History ({activeSession.entries.length})
                  </div>
                  <div className="space-y-1.5 max-h-48 overflow-y-auto pr-1">
                    {activeSession.entries.map((entry) => (
                      <div key={entry.feedback_id} className="p-2.5 rounded-lg bg-[#090807] border border-[#26221C] text-[11px] space-y-0.5">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <span className="font-mono text-[#D8BC88]">
                            Turn #{entry.sequence_number} · {entry.feedback_id}
                          </span>
                          <span className="font-mono text-[11px] text-[#918878]">
                            {entry.context_decision} · {entry.validation_outcome}
                          </span>
                        </div>
                        <div className="text-[#B8B0A0]">{entry.feedback_text}</div>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </>
          )}
        </div>
      </div>
    </div>
  );
};
