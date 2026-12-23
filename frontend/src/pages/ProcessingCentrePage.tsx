import React, { useCallback, useEffect, useState } from "react";
import { Play, RefreshCw } from "lucide-react";
import { api } from "../api";
import { WorkspaceBanners, WorkspaceHeader } from "../components/InnovationPrimitives";
import { StatusPill, formatBytes } from "../components/StatusPill";
import { ForensicBarChart, ForensicDonutChart } from "../components/SvgCharts";
import { Badge, Button, DataTableView, Panel } from "../components/ui";
import { formatBadgeLabel, formatStructuredTimestamp } from "../formatters";
import { TOKENS } from "../tokens";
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

export const ProcessingCentrePage: React.FC<Props> = ({
  activeCase,
  evidence,
  onRefreshCase,
  onOpenEvidence,
}) => {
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
      const [jobList, h] = await Promise.all([api.listJobs(activeCase.case_id), api.getHealth()]);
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
      setSuccess("Queued analysis for uploaded files awaiting extraction.");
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
      setSuccess("Queued re-analysis across working copies; sealed originals remain untouched.");
      await Promise.all([loadAll(), onRefreshCase()]);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to start re-analysis.");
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
      setSuccess(`Re-analysed ${eid} on its working copy.`);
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

  const toolRows = Object.entries(health?.optional_tools || {}).map(([name, info]) => ({
    name,
    purpose: info.purpose,
    available: info.available,
    library_installed: info.library_installed,
  }));

  return (
    <div className="space-y-6">
      <WorkspaceHeader
        activeCase={activeCase}
        title="Processing"
        subtitle="Track extraction jobs, SHA-256 pre- and post-analysis checks, and local parser readiness."
        onRefresh={() => void Promise.all([loadAll(), onRefreshCase()])}
        loading={loading}
        rightSlot={
          <>
            {pendingEvCount > 0 && (
              <Button
                variant="primary"
                size="sm"
                loading={busy}
                onClick={() => void handleAnalyzePending()}
              >
                {!busy && <Play className="w-3.5 h-3.5" aria-hidden="true" />}
                Analyse ({pendingEvCount})
              </Button>
            )}
            <Button
              variant="secondary"
              size="sm"
              disabled={busy || evidence.length === 0}
              disabledReason="Upload evidence files first to run extraction."
              onClick={() => void handleAnalyzeAll()}
            >
              <RefreshCw className={`w-3.5 h-3.5 ${busy ? "animate-spin" : ""}`} aria-hidden="true" />
              Re-analyse all
            </Button>
          </>
        }
      />

      <WorkspaceBanners
        error={error}
        success={success}
        onDismissError={() => setError(null)}
        onDismissSuccess={() => setSuccess(null)}
      />

      {/* Single summary line replacing 4 identical KPI boxes */}
      <p className="text-cw-14 text-ink">
        <strong className="font-semibold tabular-nums">{evidence.length}</strong>{" "}
        {evidence.length === 1 ? "file" : "files"} in case
        <span className="text-ink-secondary">
          {" · "}
          <span className="tabular-nums font-medium text-ink">{verifiedBoth}</span> verified before and after analysis
          {" · "}
          Jobs: <span className="tabular-nums">{activeJobs.length}</span> active,{" "}
          <span className="tabular-nums">{completedJobs}</span> completed
          {failedJobs > 0 ? (
            <>
              , <span className="text-contradiction font-medium tabular-nums">{failedJobs} failed</span>
            </>
          ) : null}
        </span>
      </p>

      {evidence.length > 0 && (
        <div className={`grid grid-cols-1 ${jobs.length > 0 ? "lg:grid-cols-2" : ""} gap-6`}>
          <Panel title="File extraction outcomes">
            <ForensicBarChart
              data={Object.entries(statusCounts).map(([label, value]) => ({
                label: formatBadgeLabel(label),
                value,
                color: label.toLowerCase().includes("success")
                  ? TOKENS.confirmed
                  : label.toLowerCase().includes("fail") || label.toLowerCase().includes("corrupt")
                    ? TOKENS.contradiction
                    : label.toLowerCase().includes("partial")
                      ? TOKENS.review
                      : TOKENS.inkSecondary,
              }))}
              emptyMessage="No evidence uploaded to this case yet."
            />
          </Panel>

          {jobs.length > 0 && (
            <Panel title="Job status breakdown">
              <ForensicDonutChart
                centerLabel="Jobs"
                data={[
                  { label: "Completed", value: completedJobs, color: TOKENS.confirmed },
                  { label: "Active", value: activeJobs.length, color: TOKENS.accent },
                  { label: "Failed", value: failedJobs, color: TOKENS.contradiction },
                ]}
              />
            </Panel>
          )}
        </div>
      )}

      <Panel
        title={`Per-file extraction status (${evidence.length})`}
        description="Every file is checked against its sealed SHA-256 checksum before and after parsing."
        padded={false}
      >
        <DataTableView
          dense
          flush
          rows={evidence}
          rowKey={(r) => r.evidence_id}
          emptyTitle="No evidence files in this case"
          emptyMessage="Upload files in Evidence to begin extraction."
          columns={[
            {
              key: "file",
              header: "File",
              render: (r) => (
                <div className="space-y-0.5 max-w-[260px]">
                  <div className="font-medium text-ink truncate" title={r.original_filename}>
                    {r.original_filename}
                  </div>
                  <div className="text-cw-13 text-ink-secondary">
                    <span className="font-mono">{r.evidence_id}</span> ·{" "}
                    {r.detected_format.toUpperCase()} · {formatBytes(r.file_size)}
                  </div>
                </div>
              ),
            },
            {
              key: "status",
              header: "Status",
              render: (r) => <StatusPill status={r.status} />,
            },
            {
              key: "method",
              header: "Parser & stage",
              render: (r) => (
                <div className="space-y-0.5 text-cw-13">
                  <div className="text-ink">{formatBadgeLabel(r.extraction_method)}</div>
                  <div className="text-ink-secondary">{r.processing_stage || "—"}</div>
                </div>
              ),
            },
            {
              key: "hash",
              header: "Checksum verification",
              render: (r) =>
                r.pre_hash_verified && r.post_hash_verified ? (
                  <Badge tone="confirmed">Verified before &amp; after</Badge>
                ) : r.pre_hash_verified || r.post_hash_verified ? (
                  <Badge tone="review">Pre-check only</Badge>
                ) : (
                  <Badge tone="neutral">Pending</Badge>
                ),
            },
            {
              key: "actions",
              header: "Actions",
              align: "right",
              render: (r) => (
                <div className="inline-flex items-center justify-end gap-1.5 whitespace-nowrap">
                  <Button
                    variant="secondary"
                    size="sm"
                    onClick={() => onOpenEvidence(r.evidence_id)}
                  >
                    Inspect
                  </Button>
                  <Button
                    variant="secondary"
                    size="sm"
                    loading={reanalyzingId === r.evidence_id}
                    disabled={busy}
                    onClick={() => void handleReanalyzeOne(r.evidence_id)}
                  >
                    Re-run
                  </Button>
                </div>
              ),
            },
          ]}
        />
      </Panel>

      <Panel
        title={`Background jobs (${jobs.length})`}
        actions={
          activeJobs.length > 0 ? (
            <Badge tone="accent">Updating every 1.5 s</Badge>
          ) : undefined
        }
        padded={false}
      >
        <DataTableView
          dense
          flush
          maxHeightClass="max-h-72"
          rows={jobs}
          rowKey={(r) => r.job_id}
          loading={loading && jobs.length === 0}
          emptyTitle="No background jobs recorded yet"
          emptyMessage="Run analysis on uploaded files to record extraction job history here."
          columns={[
            {
              key: "job_id",
              header: "Job ID",
              render: (r) => <span className="font-mono text-ink-secondary">{r.job_id}</span>,
            },
            {
              key: "evidence_id",
              header: "File",
              render: (r) =>
                r.evidence_id ? (
                  <button
                    type="button"
                    onClick={() => onOpenEvidence(r.evidence_id!)}
                    className="font-mono text-accent hover:text-accent-hover hover:underline"
                  >
                    {r.evidence_id}
                  </button>
                ) : (
                  <span className="text-ink-secondary">Case batch</span>
                ),
            },
            {
              key: "status",
              header: "Status",
              render: (r) => <StatusPill status={r.status} />,
            },
            {
              key: "progress",
              header: "Progress",
              render: (r) => (
                <div className="w-28 space-y-1">
                  <div className="text-cw-13 text-ink-secondary tabular-nums">{r.progress}%</div>
                  <svg
                    viewBox="0 0 100 6"
                    preserveAspectRatio="none"
                    className="w-full h-1.5 rounded-sm bg-canvas border border-border overflow-hidden block"
                    aria-hidden="true"
                  >
                    <rect
                      x="0"
                      y="0"
                      width={Math.max(0, Math.min(100, r.progress))}
                      height="6"
                      className="fill-accent"
                    />
                  </svg>
                </div>
              ),
            },
            {
              key: "message",
              header: "Message",
              render: (r) => <span className="text-ink-secondary">{r.message}</span>,
            },
            {
              key: "started",
              header: "Started",
              align: "right",
              render: (r) => (
                <span className="font-mono text-ink-secondary whitespace-nowrap">
                  {formatStructuredTimestamp(r.started_at)}
                </span>
              ),
            },
          ]}
        />
      </Panel>

      {toolRows.length > 0 && (
        <Panel
          title="Local parser tools"
          description="Optional binaries installed on this computer for OCR, media probing, and transcription."
          padded={false}
        >
          <DataTableView
            dense
            flush
            rows={toolRows}
            rowKey={(r) => r.name}
            columns={[
              {
                key: "name",
                header: "Tool",
                render: (r) => <span className="font-mono text-ink">{r.name}</span>,
              },
              {
                key: "purpose",
                header: "Purpose",
                render: (r) => <span className="text-ink-secondary">{r.purpose}</span>,
              },
              {
                key: "status",
                header: "Availability",
                align: "right",
                render: (r) =>
                  r.available ? (
                    <Badge tone="confirmed">Ready</Badge>
                  ) : r.library_installed ? (
                    <Badge tone="review">Weights pending</Badge>
                  ) : (
                    <Badge tone="neutral">Not installed</Badge>
                  ),
              },
            ]}
          />
        </Panel>
      )}
    </div>
  );
};
