import React, { useEffect, useState } from "react";
import { Loader2, RefreshCw } from "lucide-react";
import { api } from "../api";
import { formatBadgeLabel } from "../formatters";
import { explainLearningAlgorithm } from "../navigation";
import { TOKENS } from "../tokens";
import type { LearningDashboardMetrics, SectionId } from "../types";
import { ForensicBarChart, ForensicDonutChart, ForensicLineChart } from "./SvgCharts";
import { Badge, Button, DataTableView, EmptyState, InlineAlert, Panel } from "./ui";

interface Props {
  activeCaseId: string | null;
  onNavigate: (sec: SectionId) => void;
  expanded?: boolean;
  compact?: boolean;
}

export const LearningPerformancePanel: React.FC<Props> = ({
  activeCaseId,
  onNavigate,
  expanded = false,
  compact = false,
}) => {
  const [scopeAllCases, setScopeAllCases] = useState(true);
  const [metrics, setMetrics] = useState<LearningDashboardMetrics | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadMetrics = async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await api.getLearningMetrics(scopeAllCases ? undefined : activeCaseId || undefined);
      setMetrics(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load saved workspace metrics.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadMetrics();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeCaseId, scopeAllCases]);

  const fmtNum = (val: number | null | undefined, digits = 2) =>
    val === null || val === undefined || !Number.isFinite(val) ? null : val.toFixed(digits);
  const fmtPct = (val: number | null | undefined) =>
    val === null || val === undefined || !Number.isFinite(val) ? null : `${(val * 100).toFixed(1)}%`;

  const dm = metrics?.dashboard_metrics;
  const trend = metrics?.trend_over_time || [];
  const bench = dm?.baseline_vs_improved;

  const hasActivity = Boolean(
    dm &&
      ((dm.cases.total ?? 0) > 0 ||
        (dm.evidence_and_processing.total ?? 0) > 0 ||
        (dm.anomalies_and_reviews.total ?? 0) > 0 ||
        (dm.feedback_submissions.total ?? 0) > 0 ||
        (metrics?.completed_tasks_total ?? 0) > 0 ||
        (dm.verified_corrections_incorporated.verified_learning_records_count ?? 0) > 0)
  );

  if (compact) {
    return (
      <Panel
        title="Workspace status"
        actions={
          <Button
            variant="ghost"
            size="sm"
            loading={loading}
            onClick={() => void loadMetrics()}
            aria-label="Refresh workspace metrics"
          >
            {!loading && <RefreshCw className="w-3.5 h-3.5" aria-hidden="true" />}
          </Button>
        }
      >
        {error ? (
          <InlineAlert tone="contradiction">{error}</InlineAlert>
        ) : loading && !metrics ? (
          <p className="text-cw-13 text-ink-secondary">Checking local database…</p>
        ) : metrics ? (
          <dl className="divide-y divide-border text-cw-13">
            <div className="py-2 flex items-center justify-between gap-3">
              <dt className="text-ink-secondary">Investigations</dt>
              <dd className="font-semibold text-ink tabular-nums">{dm?.cases.total ?? 0}</dd>
            </div>
            <div className="py-2 flex items-center justify-between gap-3">
              <dt className="text-ink-secondary">Evidence files</dt>
              <dd className="font-semibold text-ink tabular-nums">{dm?.evidence_and_processing.total ?? 0}</dd>
            </div>
            <div className="py-2 flex items-center justify-between gap-3">
              <dt className="text-ink-secondary">Findings awaiting review</dt>
              <dd
                className={`font-semibold tabular-nums ${
                  (dm?.anomalies_and_reviews.pending_review ?? 0) > 0 ? "text-review" : "text-ink"
                }`}
              >
                {dm?.anomalies_and_reviews.pending_review ?? 0}
              </dd>
            </div>
            <div className="py-2 flex items-center justify-between gap-3">
              <dt className="text-ink-secondary">Data splits</dt>
              <dd>
                {metrics.validated_learning_progress.split_leakage_detected ? (
                  <Badge tone="contradiction">Overlap flagged</Badge>
                ) : (
                  <Badge tone="confirmed">Separated by case</Badge>
                )}
              </dd>
            </div>
          </dl>
        ) : null}
      </Panel>
    );
  }

  const hasTrendData = trend.some((t) => typeof t.avg_loops === "number" && Number.isFinite(t.avg_loops));
  const hasFeedbackOutcomes = Boolean(
    dm &&
      ((dm.feedback_validation_outcomes.accepted ?? 0) +
        (dm.feedback_validation_outcomes.needs_clarification ?? 0) +
        (dm.feedback_validation_outcomes.quarantined_for_review ?? 0) +
        (dm.feedback_validation_outcomes.rejected ?? 0)) >
        0
  );
  const statusEntries = Object.entries(dm?.evidence_and_processing.by_status || {}).filter(([, v]) => v > 0);
  const hasStatusData = statusEntries.length > 0;
  const stanceEntries = Object.entries(dm?.confidence_and_abstention.stance_distribution || {}).filter(
    ([, v]) => v > 0
  );

  return (
    <section className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="space-y-0.5">
          <h2 className="text-cw-16 font-semibold text-ink">
            {expanded ? "Recorded workspace telemetry" : "Workspace activity summary"}
          </h2>
          <p className="text-cw-13 text-ink-secondary">
            Counts from the local database across cases, file analysis, investigator reviews, and ranking checks.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {activeCaseId && (
            <div
              role="group"
              aria-label="Metrics scope"
              className="inline-flex rounded-control border border-border-control bg-surface p-0.5 text-cw-13"
            >
              <button
                type="button"
                onClick={() => setScopeAllCases(true)}
                className={`px-2.5 py-1 rounded-control transition-colors duration-150 ${
                  scopeAllCases
                    ? "bg-accent-soft text-accent font-semibold"
                    : "text-ink-secondary hover:text-ink font-medium"
                }`}
              >
                All cases
              </button>
              <button
                type="button"
                onClick={() => setScopeAllCases(false)}
                className={`px-2.5 py-1 rounded-control transition-colors duration-150 ${
                  !scopeAllCases
                    ? "bg-accent-soft text-accent font-semibold"
                    : "text-ink-secondary hover:text-ink font-medium"
                }`}
              >
                <span className="font-mono">{activeCaseId}</span> only
              </button>
            </div>
          )}

          <Button variant="secondary" size="sm" loading={loading} onClick={() => void loadMetrics()}>
            {!loading && <RefreshCw className="w-3.5 h-3.5" aria-hidden="true" />}
            Refresh
          </Button>

          {!expanded && (
            <Button variant="secondary" size="sm" onClick={() => onNavigate("intelligence-dashboard")}>
              Open metrics
            </Button>
          )}
        </div>
      </div>

      {error && <InlineAlert tone="contradiction">{error}</InlineAlert>}

      {loading && !metrics ? (
        <div
          role="status"
          className="rounded-panel border border-border bg-surface px-4 py-6 text-cw-13 text-ink-secondary flex items-center gap-2"
        >
          <Loader2 className="w-4 h-4 animate-spin text-accent shrink-0" aria-hidden="true" />
          <span>Loading saved database metrics…</span>
        </div>
      ) : !error && metrics && !hasActivity ? (
        <EmptyState
          title="No activity recorded yet"
          description="Counts, charts, and case benchmarks appear once an investigation has uploaded evidence or completed review steps."
        />
      ) : metrics ? (
        <div className="space-y-6">
          {/* Clean flat summary strip instead of stacked card grids */}
          <div className="bg-surface border border-border rounded-panel divide-y sm:divide-y-0 sm:divide-x divide-border grid grid-cols-2 lg:grid-cols-4">
            <div className="px-5 py-4 space-y-1">
              <div className="text-cw-13 text-ink-secondary">Investigations</div>
              <div className="text-cw-20 font-semibold text-ink tabular-nums">{dm?.cases.total ?? 0}</div>
              <div className="text-cw-13 text-ink-secondary tabular-nums">
                {dm?.cases.active ?? 0} active · {dm?.cases.archived ?? 0} archived
              </div>
            </div>

            <div className="px-5 py-4 space-y-1">
              <div className="text-cw-13 text-ink-secondary">Evidence files</div>
              <div className="text-cw-20 font-semibold text-ink tabular-nums">
                {dm?.evidence_and_processing.total ?? 0}
              </div>
              <div className="text-cw-13 text-ink-secondary tabular-nums">
                {dm?.evidence_and_processing.hash_verified_both ?? 0} hash-verified before and after
              </div>
            </div>

            <div className="px-5 py-4 space-y-1">
              <div className="text-cw-13 text-ink-secondary">Findings &amp; reviews</div>
              <div
                className={`text-cw-20 font-semibold tabular-nums ${
                  (dm?.anomalies_and_reviews.pending_review ?? 0) > 0 ? "text-review" : "text-ink"
                }`}
              >
                {dm?.anomalies_and_reviews.total ?? 0}
              </div>
              <div className="text-cw-13 text-ink-secondary tabular-nums">
                {dm?.anomalies_and_reviews.reviewed ?? 0} reviewed ·{" "}
                {dm?.anomalies_and_reviews.pending_review ?? 0} awaiting review
              </div>
            </div>

            <div className="px-5 py-4 space-y-1">
              <div className="text-cw-13 text-ink-secondary">Feedback records</div>
              <div className="text-cw-20 font-semibold text-ink tabular-nums">
                {dm?.feedback_submissions.total ?? 0}
              </div>
              <div className="text-cw-13 text-ink-secondary tabular-nums">
                {dm?.feedback_validation_outcomes.accepted ?? 0} accepted ·{" "}
                {dm?.feedback_submissions.incorporated_count ?? 0} in training set
              </div>
            </div>
          </div>

          <Panel title="Quality and scorer summary" padded={false}>
            <dl className="divide-y divide-border text-cw-13">
              <div className="px-6 py-3.5 grid grid-cols-1 sm:grid-cols-3 gap-2">
                <dt className="font-medium text-ink">Average revision passes</dt>
                <dd className="sm:col-span-2 text-ink tabular-nums">
                  <span className="font-semibold">
                    {fmtNum(metrics.overall_avg_reasoning_loops, 2) ?? "No tasks run yet"}
                  </span>
                  <span className="text-ink-secondary ml-2">
                    ({metrics.completed_tasks_total ?? 0} completed tasks)
                  </span>
                </dd>
              </div>
              <div className="px-6 py-3.5 grid grid-cols-1 sm:grid-cols-3 gap-2">
                <dt className="font-medium text-ink">Citation validity rate</dt>
                <dd className="sm:col-span-2 text-ink tabular-nums">
                  <span className="font-semibold">
                    {fmtPct(dm?.justification_quality.citation_validity_rate) ?? "No decisions recorded"}
                  </span>
                  <span className="text-ink-secondary ml-2">
                    ({dm?.justification_quality.evidence_selection_decisions ?? 0} ranking checks)
                  </span>
                </dd>
              </div>
              <div className="px-6 py-3.5 grid grid-cols-1 sm:grid-cols-3 gap-2">
                <dt className="font-medium text-ink">Average support score</dt>
                <dd className="sm:col-span-2 text-ink tabular-nums">
                  <span className="font-semibold">
                    {fmtPct(dm?.confidence_and_abstention.avg_confidence) ?? "Not assessed yet"}
                  </span>
                  <span className="text-ink-secondary ml-2">
                    · Abstained: {dm?.confidence_and_abstention.abstained_count ?? 0} (
                    {fmtPct(dm?.confidence_and_abstention.abstention_rate) ?? "—"})
                  </span>
                </dd>
              </div>
              <div className="px-6 py-3.5 grid grid-cols-1 sm:grid-cols-3 gap-2">
                <dt className="font-medium text-ink">Verified training examples</dt>
                <dd className="sm:col-span-2 text-ink tabular-nums">
                  <span className="font-semibold">
                    {dm?.verified_corrections_incorporated.verified_learning_records_count ?? 0}
                  </span>
                  {dm?.verified_corrections_incorporated.dataset_splits && (
                    <span className="text-ink-secondary ml-2">
                      (Train {dm.verified_corrections_incorporated.dataset_splits.train}, validation{" "}
                      {dm.verified_corrections_incorporated.dataset_splits.validation}, held-out test{" "}
                      {dm.verified_corrections_incorporated.dataset_splits.held_out_test})
                    </span>
                  )}
                </dd>
              </div>
              <div className="px-6 py-3.5 grid grid-cols-1 sm:grid-cols-3 gap-2">
                <dt className="font-medium text-ink">Active ranking ruleset</dt>
                <dd className="sm:col-span-2 space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-mono text-ink">
                      {metrics.validated_learning_progress.active_policy_version || "Unavailable"}
                    </span>
                    <Badge
                      tone={
                        metrics.validated_learning_progress.split_leakage_detected
                          ? "contradiction"
                          : "confirmed"
                      }
                    >
                      {metrics.validated_learning_progress.split_leakage_detected
                        ? "Case overlap flagged"
                        : "Separated by case"}
                    </Badge>
                  </div>
                  <p className="text-ink-secondary">
                    {explainLearningAlgorithm(
                      metrics.validated_learning_progress.active_algorithm_label,
                      metrics.validated_learning_progress.active_algorithm
                    )}
                  </p>
                </dd>
              </div>
            </dl>
          </Panel>

          <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
            <Panel
              title="Revision passes over time"
              actions={
                <span className="text-cw-13 text-ink-secondary tabular-nums">{trend.length} dates</span>
              }
            >
              {hasTrendData ? (
                <ForensicLineChart
                  points={trend.map((t) => ({
                    label: t.date.slice(5),
                    value: t.avg_loops,
                    secondary: t.evidence_selection_avg,
                  }))}
                  primaryLabel="Overall average"
                  secondaryLabel="Evidence ranking average"
                />
              ) : (
                <p className="text-cw-13 text-ink-secondary">
                  No completed revision tasks yet. Run Justification or generate a report to record points.
                </p>
              )}
            </Panel>

            <Panel title="Feedback validation outcomes">
              {hasFeedbackOutcomes ? (
                <ForensicDonutChart
                  centerLabel="Checked"
                  data={[
                    {
                      label: "Accepted",
                      value: dm?.feedback_validation_outcomes.accepted ?? 0,
                      color: TOKENS.confirmed,
                    },
                    {
                      label: "Needs clarification",
                      value: dm?.feedback_validation_outcomes.needs_clarification ?? 0,
                      color: TOKENS.review,
                    },
                    {
                      label: "Quarantined",
                      value: dm?.feedback_validation_outcomes.quarantined_for_review ?? 0,
                      color: TOKENS.inkSecondary,
                    },
                    {
                      label: "Rejected",
                      value: dm?.feedback_validation_outcomes.rejected ?? 0,
                      color: TOKENS.contradiction,
                    },
                  ]}
                />
              ) : (
                <p className="text-cw-13 text-ink-secondary">
                  No feedback has been checked yet. Submit and validate feedback to view outcomes.
                </p>
              )}
            </Panel>

            <Panel title="Evidence processing status">
              {hasStatusData ? (
                <ForensicBarChart
                  data={statusEntries.map(([label, value]) => ({
                    label: formatBadgeLabel(label),
                    value,
                    color: label.toLowerCase().includes("success")
                      ? TOKENS.confirmed
                      : label.toLowerCase().includes("fail") || label.toLowerCase().includes("corrupt")
                        ? TOKENS.contradiction
                        : label.toLowerCase().includes("partial")
                          ? TOKENS.review
                          : TOKENS.accent,
                  }))}
                />
              ) : (
                <p className="text-cw-13 text-ink-secondary">
                  No evidence files uploaded yet.
                </p>
              )}
            </Panel>
          </div>

          {expanded && (
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
              <Panel
                title="Evidence support distribution"
                actions={
                  <span className="text-cw-13 text-ink-secondary tabular-nums">
                    {dm?.confidence_and_abstention.assessed_decisions ?? 0} assessed
                  </span>
                }
              >
                {stanceEntries.length > 0 ? (
                  <ForensicBarChart
                    data={stanceEntries.map(([label, value]) => ({
                      label: formatBadgeLabel(label),
                      value,
                      color:
                        label === "sufficient_support"
                          ? TOKENS.confirmed
                          : label === "insufficient_evidence"
                            ? TOKENS.contradiction
                            : label === "conflicting_evidence"
                              ? TOKENS.review
                              : TOKENS.accent,
                    }))}
                  />
                ) : (
                  <p className="text-cw-13 text-ink-secondary">No support assessments saved yet.</p>
                )}
              </Panel>

              <Panel
                title="Ruleset comparison on held-out cases"
                actions={
                  <Button variant="secondary" size="sm" onClick={() => onNavigate("learning-admin")}>
                    Learning &amp; policy
                  </Button>
                }
              >
                {!bench || !bench.available ? (
                  <p className="text-cw-13 text-ink-secondary">
                    {bench?.message || "No held-out comparison has been run yet."}
                  </p>
                ) : (
                  <div className="space-y-3 text-cw-13">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-mono text-ink">
                        {bench.baseline_policy_version} → {bench.candidate_policy_version}
                      </span>
                      <Badge
                        tone={
                          bench.regression_detected
                            ? "contradiction"
                            : bench.promotion_decision === "insufficient_ground_truth"
                              ? "review"
                              : "confirmed"
                        }
                      >
                        {formatBadgeLabel(bench.promotion_decision)}
                      </Badge>
                    </div>
                    <p className="text-ink-secondary">{bench.message}</p>
                    <dl className="grid grid-cols-2 sm:grid-cols-3 gap-3 pt-1">
                      {Object.entries(bench.deltas || {}).map(([k, d]) => (
                        <div key={k} className="border-l-2 border-border pl-3">
                          <dt className="text-ink-secondary truncate">{formatBadgeLabel(k)}</dt>
                          <dd className="font-semibold text-ink tabular-nums">
                            {d === null ? "Not measured" : `${d >= 0 ? "+" : ""}${d.toFixed(3)}`}
                          </dd>
                        </div>
                      ))}
                    </dl>
                  </div>
                )}
              </Panel>
            </div>
          )}

          {(expanded || (metrics.case_wise_averages || []).length > 0) && (
            <Panel
              title="Average revision passes by case"
              padded={false}
              actions={
                <Button variant="secondary" size="sm" onClick={() => onNavigate("learning-admin")}>
                  Learning &amp; policy
                </Button>
              }
            >
              <DataTableView
                dense
                flush
                rows={metrics.case_wise_averages || []}
                rowKey={(r) => r.case_id}
                emptyTitle="No completed revision tasks yet"
                emptyMessage="Run Justification or generate a report inside a case to record per-case counts."
                columns={[
                  {
                    key: "case_id",
                    header: "Case ID",
                    render: (r) => <span className="font-mono text-ink">{r.case_id}</span>,
                  },
                  {
                    key: "completed_tasks",
                    header: "Tasks",
                    align: "right",
                    render: (r) => <span className="tabular-nums">{r.completed_tasks}</span>,
                  },
                  {
                    key: "ev_avg",
                    header: "Ranking average",
                    align: "right",
                    render: (r) => (
                      <span className="tabular-nums">{fmtNum(r.evidence_selection_avg_loops) ?? "—"}</span>
                    ),
                  },
                  {
                    key: "rp_avg",
                    header: "Report average",
                    align: "right",
                    render: (r) => (
                      <span className="tabular-nums">{fmtNum(r.report_generation_avg_loops) ?? "—"}</span>
                    ),
                  },
                  {
                    key: "overall",
                    header: "Overall",
                    align: "right",
                    render: (r) => (
                      <span className="font-semibold text-ink tabular-nums">
                        {r.avg_reasoning_loops.toFixed(2)}
                      </span>
                    ),
                  },
                ]}
              />
            </Panel>
          )}
        </div>
      ) : null}
    </section>
  );
};
