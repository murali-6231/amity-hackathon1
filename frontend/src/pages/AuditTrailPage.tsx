import React, { useCallback, useEffect, useState } from "react";
import { GitCommitHorizontal, History, RefreshCw, ScrollText } from "lucide-react";
import { api } from "../api";
import { DataTable } from "../components/DataTable";
import { MetricCard } from "../components/MetricCard";
import { StatusPill } from "../components/StatusPill";
import type { AuditLogEntry, AuditLogsMeta, CaseRecord, CaseReviewRecord, FeedbackEntryRecord, FeedbackStatusEventItem } from "../types";

interface Props {
  activeCaseId: string | null;
  cases: CaseRecord[];
}

export const AuditTrailPage: React.FC<Props> = ({ activeCaseId, cases }) => {
  const [tab, setTab] = useState<"audit" | "reviews" | "feedback-history">("audit");
  const [logs, setLogs] = useState<AuditLogEntry[]>([]);
  const [meta, setMeta] = useState<AuditLogsMeta | null>(null);
  const [reviews, setReviews] = useState<CaseReviewRecord[]>([]);
  const [feedbacks, setFeedbacks] = useState<FeedbackEntryRecord[]>([]);
  const [selectedFeedbackId, setSelectedFeedbackId] = useState<string>("");
  const [fbHistory, setFbHistory] = useState<FeedbackStatusEventItem[]>([]);
  const [selectedLog, setSelectedLog] = useState<AuditLogEntry | null>(null);

  const [caseFilter, setCaseFilter] = useState<string>(activeCaseId || "all");
  const [evidenceFilter, setEvidenceFilter] = useState<string>("");
  const [actionFilter, setActionFilter] = useState<string>("all");
  const [actorFilter, setActorFilter] = useState<string>("");
  const [sinceFilter, setSinceFilter] = useState<string>("");
  const [untilFilter, setUntilFilter] = useState<string>("");
  const [offset, setOffset] = useState<number>(0);
  const limit = 100;

  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadAudit = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [rows, metaRes] = await Promise.all([
        api.listAuditLogs({
          case_id: caseFilter,
          evidence_id: evidenceFilter.trim() || undefined,
          action: actionFilter,
          actor: actorFilter.trim() || undefined,
          since: sinceFilter ? new Date(sinceFilter).toISOString() : undefined,
          until: untilFilter ? new Date(untilFilter).toISOString() : undefined,
          limit,
          offset,
        }),
        api.getAuditLogsMeta(caseFilter),
      ]);
      setLogs(rows);
      setMeta(metaRes);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load audit logs.");
    } finally {
      setLoading(false);
    }
  }, [caseFilter, evidenceFilter, actionFilter, actorFilter, sinceFilter, untilFilter, offset]);

  const loadReviews = useCallback(async () => {
    const cid = caseFilter !== "all" ? caseFilter : activeCaseId;
    if (!cid) {
      setReviews([]);
      return;
    }
    setLoading(true);
    setError(null);
    try {
      setReviews(await api.listCaseReviews(cid));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load investigator reviews.");
    } finally {
      setLoading(false);
    }
  }, [caseFilter, activeCaseId]);

  const loadFeedbackList = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const rows = await api.listFeedbackEntries(caseFilter !== "all" ? { case_id: caseFilter } : {});
      setFeedbacks(rows);
      if (rows.length > 0 && !rows.some((r) => r.feedback_id === selectedFeedbackId)) {
        setSelectedFeedbackId(rows[0].feedback_id);
      } else if (rows.length === 0) {
        setSelectedFeedbackId("");
        setFbHistory([]);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load feedback entries.");
    } finally {
      setLoading(false);
    }
  }, [caseFilter, selectedFeedbackId]);

  useEffect(() => {
    if (tab === "audit") void loadAudit();
    if (tab === "reviews") void loadReviews();
    if (tab === "feedback-history") void loadFeedbackList();
  }, [tab, loadAudit, loadReviews, loadFeedbackList]);

  useEffect(() => {
    if (tab !== "feedback-history" || !selectedFeedbackId) {
      setFbHistory([]);
      return;
    }
    api
      .getFeedbackHistory(selectedFeedbackId)
      .then(setFbHistory)
      .catch(() => setFbHistory([]));
  }, [tab, selectedFeedbackId]);

  return (
    <div className="space-y-5">
      <div className="cw-panel p-5 flex flex-wrap items-start justify-between gap-4">
        <div>
          <div className="text-[10px] font-semibold uppercase tracking-wider text-cyan-300">Traceability &amp; Chain of Custody</div>
          <h1 className="text-xl font-bold text-slate-100 mt-0.5">Audit Trail</h1>
          <p className="text-xs text-slate-400 mt-1">
            Inspect append-only sanitized system audit logs, investigator review decisions, and immutable feedback lifecycle transition events.
          </p>
        </div>
        <button
          type="button"
          onClick={() => (tab === "audit" ? void loadAudit() : tab === "reviews" ? void loadReviews() : void loadFeedbackList())}
          className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg text-xs font-medium bg-[#162236] hover:bg-[#1e2f4b] border border-[#2d415f] text-slate-200"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />
          Refresh
        </button>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
        <MetricCard label="Matching Total Audit Rows" value={meta?.total ?? 0} accent="cyan" icon={ScrollText} />
        <MetricCard label="Distinct Actions" value={meta?.actions.length ?? 0} accent="blue" />
        <MetricCard label="Distinct Actors" value={meta?.actors.length ?? 0} accent="teal" />
      </div>

      <div className="flex flex-wrap gap-2">
        {[
          { id: "audit" as const, label: "System Audit Logs", icon: ScrollText },
          { id: "reviews" as const, label: "Investigator Reviews", icon: History },
          { id: "feedback-history" as const, label: "Feedback Lifecycle History", icon: GitCommitHorizontal },
        ].map((t) => {
          const Icon = t.icon;
          return (
            <button
              key={t.id}
              type="button"
              onClick={() => setTab(t.id)}
              className={`inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg text-xs font-semibold border transition ${
                tab === t.id
                  ? "bg-cyan-500/15 border-cyan-500/35 text-cyan-200"
                  : "bg-[#101929] border-[#1f2f47] text-slate-300 hover:bg-[#162236]"
              }`}
            >
              <Icon className="w-3.5 h-3.5" />
              {t.label}
            </button>
          );
        })}
      </div>

      <div className="cw-panel p-4 space-y-3">
        <div className="flex flex-wrap gap-2 text-xs">
          <select value={caseFilter} onChange={(e) => { setCaseFilter(e.target.value); setOffset(0); }} className="px-3 py-2 cw-input-dark">
            <option value="all">All Investigations</option>
            {cases.map((c) => (
              <option key={c.case_id} value={c.case_id}>
                {c.case_id}: {c.title}{c.case_id === activeCaseId ? " (Active)" : ""}
              </option>
            ))}
          </select>

          {tab === "audit" && (
            <>
              <select value={actionFilter} onChange={(e) => { setActionFilter(e.target.value); setOffset(0); }} className="px-3 py-2 cw-input-dark">
                <option value="all">All Actions</option>
                {(meta?.actions || []).map((a) => (
                  <option key={a} value={a}>{a}</option>
                ))}
              </select>
              <input
                value={actorFilter}
                onChange={(e) => { setActorFilter(e.target.value); setOffset(0); }}
                placeholder="Actor contains..."
                className="px-3 py-2 cw-input-dark w-40"
              />
              <input
                value={evidenceFilter}
                onChange={(e) => { setEvidenceFilter(e.target.value); setOffset(0); }}
                placeholder="Evidence ID (EVD-...)"
                className="px-3 py-2 cw-input-dark w-44"
              />
              <input type="datetime-local" value={sinceFilter} onChange={(e) => { setSinceFilter(e.target.value); setOffset(0); }} className="px-2.5 py-2 cw-input-dark" title="Since timestamp" />
              <input type="datetime-local" value={untilFilter} onChange={(e) => { setUntilFilter(e.target.value); setOffset(0); }} className="px-2.5 py-2 cw-input-dark" title="Until timestamp" />
            </>
          )}
        </div>

        {tab === "audit" && (
          <>
            <DataTable
              dense
              maxHeightClass="max-h-[460px]"
              rows={logs}
              rowKey={(r) => String(r.log_id)}
              loading={loading}
              error={error}
              onRowClick={setSelectedLog}
              emptyTitle="No matching audit events"
              emptyMessage="Adjust filters or perform an investigation action to record append-only audit logs."
              columns={[
                { key: "id", header: "#", render: (r) => <span className="font-mono text-[10px] text-slate-500">{r.log_id}</span> },
                { key: "time", header: "Timestamp", render: (r) => <span className="font-mono text-[11px] text-slate-400 whitespace-nowrap">{r.created_at ? new Date(r.created_at).toLocaleString() : "—"}</span> },
                { key: "action", header: "Action", render: (r) => <span className="font-mono text-[11px] text-cyan-300 font-semibold">{r.action}</span> },
                { key: "actor", header: "Actor", render: (r) => <span className="text-slate-200">{r.actor}</span> },
                { key: "scope", header: "Case / Evidence", render: (r) => <span className="font-mono text-[11px] text-slate-300">{r.case_id || "—"}{r.evidence_id ? ` / ${r.evidence_id}` : ""}</span> },
                { key: "details", header: "Details", render: (r) => <span className="font-mono text-[10px] text-slate-400 line-clamp-2 max-w-sm">{JSON.stringify(r.details)}</span> },
              ]}
            />
            <div className="flex items-center justify-between text-xs text-slate-400 pt-1">
              <span className="font-mono">Offset {offset} · Showing {logs.length} row(s)</span>
              <div className="flex gap-2">
                <button type="button" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - limit))} className="px-3 py-1 rounded border border-[#2d415f] bg-[#162236] disabled:opacity-40">
                  Prev
                </button>
                <button type="button" disabled={logs.length < limit} onClick={() => setOffset(offset + limit)} className="px-3 py-1 rounded border border-[#2d415f] bg-[#162236] disabled:opacity-40">
                  Next
                </button>
              </div>
            </div>
            {selectedLog && (
              <div className="p-3.5 rounded-xl bg-[#090f1a] border border-cyan-500/35 space-y-1.5 text-xs">
                <div className="flex items-center justify-between">
                  <span className="font-mono text-cyan-300 font-semibold">Audit #{selectedLog.log_id} · {selectedLog.action}</span>
                  <button type="button" onClick={() => setSelectedLog(null)} className="text-[11px] text-slate-400 underline">Close</button>
                </div>
                <pre className="font-mono text-[11px] text-slate-200 overflow-x-auto">{JSON.stringify(selectedLog, null, 2)}</pre>
              </div>
            )}
          </>
        )}

        {tab === "reviews" && (
          <DataTable
            dense
            rows={reviews}
            rowKey={(r) => r.review_id}
            loading={loading}
            error={error}
            emptyTitle="No investigator reviews recorded"
            emptyMessage={caseFilter === "all" && !activeCaseId ? "Select a case to inspect human review history." : "Approve, reject, or comment on findings/hypotheses/AI interpretations to record reviews here."}
            columns={[
              { key: "id", header: "Review ID", render: (r) => <span className="font-mono text-[11px] text-cyan-300">{r.review_id}</span> },
              { key: "target", header: "Target", render: (r) => <span className="font-mono text-[11px]">{r.target_type} / {r.target_id}</span> },
              { key: "decision", header: "Decision", render: (r) => <StatusPill status={r.decision} /> },
              { key: "reviewer", header: "Reviewer", render: (r) => <span>{r.reviewer}</span> },
              { key: "notes", header: "Notes", render: (r) => <span className="text-slate-300">{r.notes || "—"}</span> },
              { key: "time", header: "Timestamp", render: (r) => <span className="font-mono text-[10px] text-slate-400 whitespace-nowrap">{r.created_at ? new Date(r.created_at).toLocaleString() : "—"}</span> },
            ]}
          />
        )}

        {tab === "feedback-history" && (
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
            <div className="space-y-2 max-h-[460px] overflow-y-auto pr-1">
              {feedbacks.length === 0 ? (
                <div className="p-4 rounded-xl border border-dashed border-[#2d415f] text-xs text-slate-400 text-center">No feedback entries recorded yet.</div>
              ) : (
                feedbacks.map((fb) => (
                  <button
                    key={fb.feedback_id}
                    type="button"
                    onClick={() => setSelectedFeedbackId(fb.feedback_id)}
                    className={`w-full text-left p-3 rounded-xl border text-xs space-y-1 transition ${
                      selectedFeedbackId === fb.feedback_id
                        ? "bg-cyan-500/15 border-cyan-500/40 text-slate-100"
                        : "bg-[#0c1320] border-[#1f2f47] text-slate-300 hover:bg-[#162236]"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-mono text-cyan-300 font-semibold">{fb.feedback_id}</span>
                      <StatusPill status={fb.validation_outcome} />
                    </div>
                    <div className="text-[11px] line-clamp-2 text-slate-300">{fb.feedback_text}</div>
                  </button>
                ))
              )}
            </div>

            <div className="lg:col-span-2">
              <DataTable
                dense
                rows={fbHistory}
                rowKey={(r) => String(r.event_id)}
                emptyTitle="Select a feedback entry"
                emptyMessage="Immutable lifecycle transitions (submitted → under_validation → outcome → incorporated) render here."
                columns={[
                  { key: "time", header: "Timestamp", render: (r) => <span className="font-mono text-[10px] text-slate-400 whitespace-nowrap">{r.created_at ? new Date(r.created_at).toLocaleString() : "—"}</span> },
                  { key: "transition", header: "Transition", render: (r) => <span className="font-mono text-[11px]"><span className="text-slate-400">{r.from_status || "init"}</span> → <span className="text-cyan-300 font-semibold">{r.to_status}</span></span> },
                  { key: "outcome", header: "Outcome", render: (r) => r.validation_outcome ? <StatusPill status={r.validation_outcome} /> : <span className="text-slate-500">—</span> },
                  { key: "actor", header: "Actor", render: (r) => <span className="text-slate-300">{r.actor}</span> },
                  { key: "reason", header: "Reason", render: (r) => <span className="text-slate-300">{r.reason}</span> },
                ]}
              />
            </div>
          </div>
        )}
      </div>
    </div>
  );
};
