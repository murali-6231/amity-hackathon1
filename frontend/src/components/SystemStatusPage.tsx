import React, { useCallback, useEffect, useState } from "react";
import { RefreshCw } from "lucide-react";
import { api } from "../api";
import { formatBadgeLabel, formatStructuredTimestamp } from "../formatters";
import { explainLearningAlgorithm } from "../navigation";
import type { AuditLogEntry, HealthInfo, LearningDashboardMetrics, SectionId } from "../types";
import { Badge, Button, DataTableView, InlineAlert, PageHeader, Panel } from "./ui";

interface Props {
  activeCaseId: string | null;
  onNavigate: (section: SectionId) => void;
  onHealthUpdated?: (h: HealthInfo) => void;
}

interface ToolRow {
  name: string;
  purpose: string;
  engine: string | null;
  available: boolean;
  library_installed?: boolean;
}

export const SystemStatusPage: React.FC<Props> = ({
  activeCaseId,
  onNavigate,
  onHealthUpdated,
}) => {
  const [health, setHealth] = useState<HealthInfo | null>(null);
  const [metrics, setMetrics] = useState<LearningDashboardMetrics | null>(null);
  const [logs, setLogs] = useState<AuditLogEntry[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    const [hRes, mRes, lRes] = await Promise.allSettled([
      api.getHealth(),
      api.getLearningMetrics(),
      api.listAuditLogs({ case_id: activeCaseId || undefined, limit: 10 }),
    ]);

    if (hRes.status === "fulfilled") {
      setHealth(hRes.value);
      onHealthUpdated?.(hRes.value);
    } else {
      setError("Could not reach the local backend to check runtime status.");
    }
    if (mRes.status === "fulfilled") setMetrics(mRes.value);
    if (lRes.status === "fulfilled") setLogs(lRes.value);
    setLoading(false);
  }, [activeCaseId, onHealthUpdated]);

  useEffect(() => {
    void load();
  }, [load]);

  const toolRows: ToolRow[] = Object.entries(health?.optional_tools || {}).map(([name, info]) => ({
    name,
    purpose: info.purpose,
    engine: info.engine || null,
    available: info.available,
    library_installed: info.library_installed,
  }));

  const learningProgress = metrics?.validated_learning_progress;
  const splits = learningProgress?.dataset_splits;

  return (
    <div className="space-y-6">
      <PageHeader
        title="System status"
        description="Local runtime health, privacy boundaries, ranking scorer details, and available analysis tools."
        actions={
          <Button variant="secondary" size="sm" loading={loading} onClick={() => void load()}>
            {!loading && <RefreshCw className="w-3.5 h-3.5" aria-hidden="true" />}
            Refresh
          </Button>
        }
      />

      {error && <InlineAlert tone="contradiction">{error}</InlineAlert>}

      <InlineAlert tone="success" title="Offline and stored on this computer">
        CaseWeave runs on{" "}
        <span className="font-mono">
          {health?.bind_host || "127.0.0.1"}:{health?.bind_port || 8001}
        </span>{" "}
        with no cloud services, remote fonts, or analytics. Database mode:{" "}
        <span className="font-medium">{health?.database_mode || "checking"}</span>
        {health?.database_filename ? (
          <>
            {" ("}
            <span className="font-mono">{health.database_filename}</span>
            {")"}
          </>
        ) : null}
        .
      </InlineAlert>

      <Panel
        title="Evidence ranking and learning details"
        description="Plain-language summary of how CaseWeave orders evidence and evaluates verified feedback."
        actions={
          <Button variant="secondary" size="sm" onClick={() => onNavigate("learning-admin")}>
            Open learning &amp; policy
          </Button>
        }
        padded={false}
      >
        <dl className="divide-y divide-border text-cw-14">
          <div className="px-6 py-4 grid grid-cols-1 md:grid-cols-12 gap-2">
            <dt className="md:col-span-4 font-medium text-ink">Scorer version</dt>
            <dd className="md:col-span-8 space-y-1">
              <div className="font-mono text-cw-13 text-ink">
                {learningProgress?.active_policy_version || "Unavailable"}
              </div>
              <p className="text-cw-13 text-ink-secondary">
                The active version of the ranking rules used to prioritise which evidence records are surfaced first.
              </p>
            </dd>
          </div>

          <div className="px-6 py-4 grid grid-cols-1 md:grid-cols-12 gap-2">
            <dt className="md:col-span-4 font-medium text-ink">Learning method</dt>
            <dd className="md:col-span-8 space-y-1">
              <div className="text-ink">
                {learningProgress?.active_algorithm_label || "Linear scorer (does not use reinforcement learning)"}
              </div>
              <p className="text-cw-13 text-ink-secondary">
                {explainLearningAlgorithm(
                  learningProgress?.active_algorithm_label,
                  learningProgress?.active_algorithm
                )}
              </p>
            </dd>
          </div>

          <div className="px-6 py-4 grid grid-cols-1 md:grid-cols-12 gap-2">
            <dt className="md:col-span-4 font-medium text-ink">Data splits</dt>
            <dd className="md:col-span-8 space-y-1">
              <div className="flex flex-wrap items-center gap-2">
                {learningProgress?.split_leakage_detected ? (
                  <Badge tone="contradiction">Overlap flagged</Badge>
                ) : (
                  <Badge tone="confirmed">Separated by case</Badge>
                )}
                {splits && (
                  <span className="text-cw-13 text-ink-secondary tabular-nums">
                    Train {splits.train}, validation {splits.validation}, held-out test {splits.held_out_test}
                  </span>
                )}
              </div>
              <p className="text-cw-13 text-ink-secondary">
                Records from the same investigation stay in a single split (case-disjoint), so test checks measure performance on unseen cases rather than memorised records.
              </p>
            </dd>
          </div>

          <div className="px-6 py-4 grid grid-cols-1 md:grid-cols-12 gap-2">
            <dt className="md:col-span-4 font-medium text-ink">Local AI runtime</dt>
            <dd className="md:col-span-8 space-y-1">
              <div className="text-ink">
                <span className="font-mono text-cw-13">{health?.ai_provider || "deterministic"}</span>
                {health?.ollama && (
                  <span className="text-cw-13 text-ink-secondary ml-2">
                    {health.ollama.available
                      ? `Connected (${(health.ollama.models || []).join(", ") || "ready"})`
                      : health.ollama.reason}
                  </span>
                )}
              </div>
              <p className="text-cw-13 text-ink-secondary">
                When no local language model is enabled, CaseWeave runs deterministic rules only.
              </p>
            </dd>
          </div>
        </dl>
      </Panel>

      <Panel
        title="Local analysis tools"
        description="Optional tools installed on this machine for OCR, media metadata, and transcription."
        padded={false}
      >
        <DataTableView
          dense
          flush
          rows={toolRows}
          rowKey={(r) => r.name}
          loading={loading && !health}
          emptyTitle="No tool diagnostics returned"
          emptyMessage="Start the local backend and click Refresh to inspect installed tools."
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
              key: "engine",
              header: "Active engine",
              render: (r) => <span className="font-mono text-ink-secondary">{r.engine || "—"}</span>,
            },
            {
              key: "status",
              header: "Availability",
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

      <Panel
        title="Recent activity"
        description={activeCaseId ? `Latest audit records for ${activeCaseId}.` : "Latest local audit records."}
        actions={
          <Button variant="secondary" size="sm" onClick={() => onNavigate("audit")}>
            Open audit trail
          </Button>
        }
        padded={false}
      >
        <DataTableView
          dense
          flush
          rows={logs}
          rowKey={(l) => String(l.log_id)}
          loading={loading && logs.length === 0}
          emptyTitle="No activity recorded yet"
          emptyMessage="Actions such as creating a case, uploading evidence, or reviewing findings will be logged here."
          columns={[
            {
              key: "action",
              header: "Action",
              render: (l) => <span className="font-medium text-ink">{formatBadgeLabel(l.action)}</span>,
            },
            {
              key: "scope",
              header: "Case / file",
              render: (l) => (
                <span className="font-mono text-ink-secondary">
                  {l.evidence_id || l.case_id || "—"}
                </span>
              ),
            },
            {
              key: "actor",
              header: "Actor",
              render: (l) => <span className="text-ink-secondary">{l.actor}</span>,
            },
            {
              key: "time",
              header: "Time",
              align: "right",
              render: (l) => (
                <span className="font-mono text-ink-secondary whitespace-nowrap">
                  {formatStructuredTimestamp(l.created_at)}
                </span>
              ),
            },
          ]}
        />
      </Panel>
    </div>
  );
};
