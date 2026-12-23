import React, { useCallback, useEffect, useState } from "react";
import { Activity, CheckCircle2, Eye, Play, RefreshCw, ShieldAlert, Wrench } from "lucide-react";
import { api } from "../api";
import { DataTable } from "../components/DataTable";
import { WorkspaceBanners, WorkspaceHeader } from "../components/InnovationPrimitives";
import { MetricCard } from "../components/MetricCard";
import { StatusPill, formatBytes } from "../components/StatusPill";
import { ForensicBarChart, ForensicDonutChart } from "../components/SvgCharts";
import type { CaseRecord, EvidenceItem, HealthInfo } from "../types";

interface Props {
  activeCase: CaseRecord;
  evidence: EvidenceItem[];
  onRefreshCase: () => Promise<EvidenceItem[] | null>;
  onOpenEvidence: (eid: string) => void;
}

type JobRow = {
  job_id: string;
  evidence_id: string | null;
  status: string;
  progress: number;
  message: string;
  started_at?: string | null;
  finished_at?: string | null;
};

export const ProcessingCentrePage: React.FC<Props> = ({ activeCase, evidence, onRefreshCase, onOpenEvidence }) => {
  const [jobs, setJobs] = useState<JobRow[]>([]);
  const [health, setHealth] = useState<HealthInfo | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [reanalyzingId, setReanalyzingId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  const loadAll = useCallback(async () => {
    setError(null);
    try {
      const [jobList, h] = await Promise.all([
        api.listJobs(activeCase.case_id),
        api.getHealth(),
      ]);
      setJobs(jobList);
      setHealth(h);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load processing jobs.");
    } finally {
      setLoading(false);
    }
  }, [activeCase.case_id]);

  useEffect(() => {
    setLoading(true);
    void loadAll();
  }, [loadAll]);

  const activeJobs = jobs.filter((j) => j.status === "queued" || j.status === "running");

  useEffect(() => {
    if (activeJobs.length === 0) return;
    const timer = window.setInterval(() => {
      void loadAll();
      void onRefreshCase();
    }, 1500);
    return () => window.clearInterval(timer);
  }, [activeJobs.length, loadAll, onRefreshCase]);

  const handleAnalyzePending = async () => {
    setBusy(true);
    setError(null);
    setSuccess(null);
    try {
      await api.analyzePending(activeCase.case_id);
      setSuccess("Queued analysis for pending uploaded evidence files.");
      await Promise.all([loadAll(), onRefreshCase()]);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to queue pending analysis.");
    } finally {
      setBusy(false);
    }
  };

  const handleAnalyzeAll = async () => {
    setBusy(true);
    setError(null);
    setSuccess(null);
    try {
      await api.analyzeAll(activeCase.case_id);
      setSuccess("Queued full case evidence re-analysis on isolated working copies.");
      await Promise.all([loadAll(), onRefreshCase()]);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to trigger re-analysis.");
    } finally {
      setBusy(false);
    }
  };

  const handleReanalyzeOne = async (eid: string) => {
    setReanalyzingId(eid);
    setError(null);
    setSuccess(null);
    try {
      await api.analyzeSingleEvidence(eid);
      setSuccess(`Re-analysed ${eid} safely on its working copy; vault original untouched.`);
      await Promise.all([loadAll(), onRefreshCase()]);
    } catch (err) {
      setError(err instanceof Error ? err.message : `Failed to re-analyse ${eid}.`);
    } finally {
      setReanalyzingId(null);
    }
  };

  const statusCounts = evidence.reduce<Record<string, number>>((acc, ef) => {
    acc[ef.status] = (acc[ef.status] || 0) + 1;
    return acc;
  }, {});
  const completedJobs = jobs.filter((j) => j.status === "completed").length;
  const failedJobs = jobs.filter((j) => j.status === "failed").length;
  const pendingEvCount = evidence.filter((e) => ["Uploaded", "Identified"].includes(e.status)).length;
  const verifiedBoth = evidence.filter((e) => e.pre_hash_verified && e.post_hash_verified).length;

  return (
    <div className="space-y-5">
      <WorkspaceHeader
        activeCase={activeCase}
        title="Processing Centre"
        subtitle="Monitor real extraction jobs, progress, hash verification, processing outcomes, and local extractor tool availability."
        onRefresh={() => void Promise.all([loadAll(), onRefreshCase()])}
        loading={loading}
        rightSlot={
          <>
            {pendingEvCount > 0 && (
              <button
                type="button"
                disabled={busy}
                onClick={() => void handleAnalyzePending()}
                className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg text-xs font-semibold bg-teal-600 hover:bg-teal-500 text-white disabled:opacity-50"
              >
                <Play className="w-3.5 h-3.5" />
                Analyse Pending ({pendingEvCount})
              </button>
            )}
            <button
              type="button"
              disabled={busy || evidence.length === 0}
              onClick={() => void handleAnalyzeAll()}
              className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg text-xs font-semibold bg-cyan-600 hover:bg-cyan-500 text-white disabled:opacity-50"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${busy ? "animate-spin" : ""}`} />
              Re-analyse All
            </button>
          </>
        }
      />

      <WorkspaceBanners error={error} success={success} onDismissError={() => setError(null)} onDismissSuccess={() => setSuccess(null)} />

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
        <MetricCard label="Active Jobs" value={activeJobs.length} subtitle="Queued or running now" accent={activeJobs.length > 0 ? "cyan" : "neutral"} icon={Activity} />
        <MetricCard label="Completed Jobs" value={completedJobs} subtitle={`Of ${jobs.length} total recorded job(s)`} accent="teal" icon={CheckCircle2} />
        <MetricCard label="Failed Jobs" value={failedJobs} subtitle="Check message column for details" accent={failedJobs > 0 ? "rose" : "neutral"} icon={ShieldAlert} />
        <MetricCard label="Hash Verified (Pre & Post)" value={`${verifiedBoth} / ${evidence.length}`} subtitle="Vault originals verified read-only" accent="blue" />
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="cw-panel p-4 space-y-3">
          <div className="text-xs font-semibold text-slate-100">Evidence Processing Status</div>
          <ForensicBarChart
            data={Object.entries(statusCounts).map(([label, value]) => ({
              label,
              value,
              color: label.toLowerCase().includes("success")
                ? "#14b8a6"
                : label.toLowerCase().includes("fail") || label.toLowerCase().includes("corrupt")
                  ? "#fb7185"
                  : label.toLowerCase().includes("partial")
                    ? "#f59e0b"
                    : "#3b82f6",
            }))}
            emptyMessage="No evidence uploaded to this case yet."
          />
        </div>

        <div className="cw-panel p-4 space-y-3">
          <div className="text-xs font-semibold text-slate-100">Job Outcome Distribution</div>
          <ForensicDonutChart
            centerLabel="Jobs"
            data={[
              { label: "Completed", value: completedJobs, color: "#14b8a6" },
              { label: "Active (Queued/Running)", value: activeJobs.length, color: "#22d3ee" },
              { label: "Failed", value: failedJobs, color: "#fb7185" },
            ]}
            emptyMessage="No background processing jobs recorded for this case yet."
          />
        </div>
      </div>

      <div className="cw-panel p-4 space-y-3">
        <div className="flex items-center justify-between">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-300">Background Processing Jobs ({jobs.length})</h2>
          {activeJobs.length > 0 && <span className="text-[11px] font-mono text-cyan-300">Auto-refreshing every 1.5s</span>}
        </div>
        <DataTable
          dense
          maxHeightClass="max-h-72"
          rows={jobs}
          rowKey={(r) => r.job_id}
          loading={loading}
          emptyTitle="No processing jobs recorded"
          emptyMessage="Upload evidence or trigger analysis to monitor real extraction job progress."
          columns={[
            { key: "job_id", header: "Job ID", render: (r) => <span className="font-mono text-[11px] text-cyan-300">{r.job_id}</span> },
            {
              key: "evidence_id",
              header: "Evidence",
              render: (r) =>
                r.evidence_id ? (
                  <button type="button" onClick={() => onOpenEvidence(r.evidence_id!)} className="font-mono text-[11px] text-cyan-200 hover:underline">
                    {r.evidence_id}
                  </button>
                ) : (
                  <span className="text-slate-500">case batch</span>
                ),
            },
            { key: "status", header: "Status", render: (r) => <StatusPill status={r.status} /> },
            {
              key: "progress",
              header: "Progress",
              render: (r) => (
                <div className="w-28 space-y-1">
                  <div className="text-[10px] font-mono text-slate-300">{r.progress}%</div>
                  <div className="h-1.5 rounded-full bg-[#090f1a] border border-[#1f2f47] overflow-hidden">
                    <div className="h-full bg-cyan-400" style={{ width: `${Math.max(0, Math.min(100, r.progress))}%` }} />
                  </div>
                </div>
              ),
            },
            { key: "message", header: "Outcome / Message", render: (r) => <span className="text-[11px] text-slate-300">{r.message}</span> },
            {
              key: "started",
              header: "Started",
              render: (r) => <span className="font-mono text-[10px] text-slate-400 whitespace-nowrap">{r.started_at ? new Date(r.started_at).toLocaleTimeString() : "—"}</span>,
            },
          ]}
        />
      </div>

      <div className="cw-panel p-4 space-y-3">
        <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-300">Per-Evidence Extraction Status ({evidence.length})</h2>
        <DataTable
          dense
          rows={evidence}
          rowKey={(r) => r.evidence_id}
          emptyTitle="No evidence files in this investigation"
          emptyMessage="Upload files in the Evidence Vault to start extraction."
          columns={[
            {
              key: "file",
              header: "Evidence File",
              render: (r) => (
                <div>
                  <div className="font-medium text-slate-100">{r.original_filename}</div>
                  <div className="font-mono text-[10px] text-slate-400">{r.evidence_id} · {r.detected_format.toUpperCase()} · {formatBytes(r.file_size)}</div>
                </div>
              ),
            },
            { key: "status", header: "Status", render: (r) => <StatusPill status={r.status} /> },
            { key: "method", header: "Method / Stage", render: (r) => <span className="font-mono text-[11px] text-slate-300">{r.extraction_method} · {r.processing_stage}</span> },
            {
              key: "hash",
              header: "Integrity",
              render: (r) => (
                <span className={`text-[11px] font-mono ${r.pre_hash_verified && r.post_hash_verified ? "text-teal-300" : "text-amber-300"}`}>
                  {r.pre_hash_verified && r.post_hash_verified ? "Pre+Post OK" : r.pre_hash_verified || r.post_hash_verified ? "Partial" : "Pending"}
                </span>
              ),
            },
            {
              key: "actions",
              header: "Actions",
              align: "right",
              render: (r) => (
                <div className="inline-flex gap-1.5 whitespace-nowrap">
                  <button type="button" onClick={() => onOpenEvidence(r.evidence_id)} className="inline-flex items-center gap-1 px-2 py-1 rounded bg-[#162236] hover:bg-[#1e2f4b] border border-[#2d415f] text-[11px] text-slate-200">
                    <Eye className="w-3 h-3" /> Inspect
                  </button>
                  <button
                    type="button"
                    disabled={reanalyzingId === r.evidence_id || busy}
                    onClick={() => void handleReanalyzeOne(r.evidence_id)}
                    className="inline-flex items-center gap-1 px-2 py-1 rounded bg-cyan-600/80 hover:bg-cyan-500 text-[11px] text-white disabled:opacity-40"
                  >
                    <RefreshCw className={`w-3 h-3 ${reanalyzingId === r.evidence_id ? "animate-spin" : ""}`} /> Run
                  </button>
                </div>
              ),
            },
          ]}
        />
      </div>

      {health?.optional_tools && (
        <div className="cw-panel p-4 space-y-2.5">
          <div className="text-xs font-semibold uppercase tracking-wider text-slate-300 flex items-center gap-1.5">
            <Wrench className="w-3.5 h-3.5 text-cyan-400" />
            Local Extractor Runtime Readiness
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2.5 text-xs">
            {Object.entries(health.optional_tools).map(([name, info]) => (
              <div key={name} className="p-3 rounded-xl bg-[#0c1320] border border-[#1f2f47] flex items-start justify-between gap-2">
                <div>
                  <div className="font-mono text-cyan-300 font-semibold">{name}</div>
                  <div className="text-[11px] text-slate-400 mt-0.5">{info.purpose}</div>
                </div>
                <span className={`text-[10px] font-semibold px-2 py-0.5 rounded-full border shrink-0 ${
                  info.available
                    ? "bg-teal-500/15 text-teal-200 border-teal-500/35"
                    : info.library_installed
                      ? "bg-amber-500/15 text-amber-200 border-amber-500/35"
                      : "bg-slate-800 text-slate-300 border-slate-600/60"
                }`}>
                  {info.available ? "Ready" : info.library_installed ? "Weights pending" : "Unavailable"}
                </span>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
};
