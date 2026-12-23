import React, { useEffect, useState } from "react";
import {
  Activity,
  AlertTriangle,
  ArrowRight,
  BrainCircuit,
  CheckCircle2,
  FolderKanban,
  HardDrive,
  MessageSquareText,
  RefreshCw,
  Scale,
  ShieldCheck,
  TrendingDown,
} from "lucide-react";
import { api } from "../api";
import type { LearningDashboardMetrics, SectionId } from "../types";
import { DataTable } from "./DataTable";
import { MetricCard } from "./MetricCard";
import { ForensicBarChart, ForensicDonutChart, ForensicLineChart } from "./SvgCharts";

interface Props {
  activeCaseId: string | null;
  onNavigate: (sec: SectionId) => void;
  expanded?: boolean;
}

export const LearningPerformancePanel: React.FC<Props> = ({ activeCaseId, onNavigate, expanded = false }) => {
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
      setError(err instanceof Error ? err.message : "Failed to load persisted telemetry metrics.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadMetrics();
  }, [activeCaseId, scopeAllCases]);

  const fmtNum = (val: number | null | undefined, digits = 2) =>
    val === null || val === undefined || !Number.isFinite(val) ? null : val.toFixed(digits);
  const fmtPct = (val: number | null | undefined) =>
    val === null || val === undefined || !Number.isFinite(val) ? null : `${(val * 100).toFixed(1)}%`;

  const dm = metrics?.dashboard_metrics;
  const trend = metrics?.trend_over_time || [];
  const bench = dm?.baseline_vs_improved;

  return (
    <section className="bg-[#101929] rounded-2xl border border-[#1f2f47] p-5 space-y-5 text-slate-200">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-sm font-bold tracking-wide text-slate-100 flex items-center gap-2 uppercase">
            <BrainCircuit className="w-4 h-4 text-cyan-400" />
            {expanded ? "Intelligence Dashboard — Live Telemetry" : "CASEWEAVE Intelligence & Adaptive Reasoning"}
          </h2>
          <p className="text-xs text-slate-400 mt-0.5">
            Real persisted SQLite telemetry across all 10 measurable indicators. Missing values display explicitly as unavailable.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {activeCaseId && (
            <div className="inline-flex rounded-lg border border-[#1f2f47] bg-[#090f1a] p-0.5 text-[11px]">
              <button
                type="button"
                onClick={() => setScopeAllCases(true)}
                className={`px-2.5 py-1 rounded-md font-medium transition ${
                  scopeAllCases ? "bg-[#162236] text-cyan-200 border border-cyan-500/30" : "text-slate-400 hover:text-slate-200"
                }`}
              >
                All Investigations
              </button>
              <button
                type="button"
                onClick={() => setScopeAllCases(false)}
                className={`px-2.5 py-1 rounded-md font-medium transition ${
                  !scopeAllCases ? "bg-[#162236] text-cyan-200 border border-cyan-500/30" : "text-slate-400 hover:text-slate-200"
                }`}
              >
                {activeCaseId} Only
              </button>
            </div>
          )}

          <button
            type="button"
            onClick={() => void loadMetrics()}
            disabled={loading}
            className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border border-[#2d415f] bg-[#162236] hover:bg-[#1e2f4b] text-[11px] font-medium text-slate-200 disabled:opacity-50"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />
            Refresh
          </button>

          {!expanded && (
            <button
              type="button"
              onClick={() => onNavigate("intelligence-dashboard")}
              className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-cyan-600 hover:bg-cyan-500 text-white text-[11px] font-semibold"
            >
              Open Dashboard
              <ArrowRight className="w-3 h-3" />
            </button>
          )}
        </div>
      </div>

      {error && (
        <div className="p-3 rounded-xl bg-rose-950/50 border border-rose-500/40 text-xs text-rose-200">{error}</div>
      )}

      {/* Primary KPI Strip (always real counts, explicit emptyLabel when null) */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3">
        <MetricCard
          label="Investigation Cases"
          value={dm?.cases.total ?? 0}
          subtitle={`${dm?.cases.active ?? 0} active · ${dm?.cases.archived ?? 0} archived`}
          accent="blue"
          icon={FolderKanban}
          loading={loading && !metrics}
        />
        <MetricCard
          label="Evidence Files"
          value={dm?.evidence_and_processing.total ?? 0}
          subtitle={`${dm?.evidence_and_processing.hash_verified_both ?? 0} hash-verified`}
          accent="teal"
          icon={HardDrive}
          loading={loading && !metrics}
        />
        <MetricCard
          label="Anomalies & Reviews"
          value={dm?.anomalies_and_reviews.total ?? 0}
          subtitle={`${dm?.anomalies_and_reviews.reviewed ?? 0} reviewed · ${dm?.anomalies_and_reviews.pending_review ?? 0} pending`}
          accent="amber"
          icon={AlertTriangle}
          loading={loading && !metrics}
        />
        <MetricCard
          label="Feedback Submissions"
          value={dm?.feedback_submissions.total ?? 0}
          subtitle={`${dm?.feedback_validation_outcomes.accepted ?? 0} accepted · ${dm?.feedback_submissions.incorporated_count ?? 0} incorporated`}
          accent="cyan"
          icon={MessageSquareText}
          loading={loading && !metrics}
        />
        <MetricCard
          label="Avg Reasoning Loops"
          value={fmtNum(metrics?.overall_avg_reasoning_loops, 2)}
          emptyLabel="No tasks yet"
          subtitle={`${metrics?.completed_tasks_total ?? 0} completed task(s)`}
          accent="violet"
          icon={Activity}
          loading={loading && !metrics}
        />
      </div>

      {/* Secondary Approach 3 Quality & Confidence Row */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
        <MetricCard
          label="Justification Citation Validity"
          value={fmtPct(dm?.justification_quality.citation_validity_rate)}
          emptyLabel="No decisions"
          subtitle={`${dm?.justification_quality.evidence_selection_decisions ?? 0} selection decision(s)`}
          accent="teal"
          icon={ShieldCheck}
          loading={loading && !metrics}
        />
        <MetricCard
          label="Avg Calibrated Confidence"
          value={fmtPct(dm?.confidence_and_abstention.avg_confidence)}
          emptyLabel="Unassessed"
          subtitle={`Abstained: ${dm?.confidence_and_abstention.abstained_count ?? 0} (${fmtPct(dm?.confidence_and_abstention.abstention_rate) ?? "—"})`}
          accent="cyan"
          icon={Scale}
          loading={loading && !metrics}
        />
        <MetricCard
          label="Verified Learning Records"
          value={dm?.verified_corrections_incorporated.verified_learning_records_count ?? 0}
          subtitle={
            dm?.verified_corrections_incorporated.dataset_splits
              ? `Tr ${dm.verified_corrections_incorporated.dataset_splits.train} / Va ${dm.verified_corrections_incorporated.dataset_splits.validation} / Te ${dm.verified_corrections_incorporated.dataset_splits.held_out_test}`
              : "Awaiting verified records"
          }
          accent="teal"
          icon={CheckCircle2}
          loading={loading && !metrics}
        />
        <MetricCard
          label="Active Scorer Policy"
          value={metrics?.validated_learning_progress.active_policy_version || "pol-v1.0-baseline"}
          subtitle={metrics?.validated_learning_progress.active_algorithm_label || "Deterministic Baseline Scorer"}
          badge="NON-RL"
          accent="blue"
          loading={loading && !metrics}
        />
      </div>

      {/* Charts Grid */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        <div className="rounded-xl border border-[#1f2f47] bg-[#0c1320] p-4 space-y-3">
          <div className="flex items-center justify-between">
            <div className="text-xs font-semibold text-slate-100 flex items-center gap-1.5">
              <TrendingDown className="w-4 h-4 text-cyan-400" />
              Reasoning Loops Trend
            </div>
            <span className="text-[10px] font-mono text-slate-400">{trend.length} date(s)</span>
          </div>
          <ForensicLineChart
            points={trend.map((t) => ({
              label: t.date.slice(5),
              value: t.avg_loops,
              secondary: t.evidence_selection_avg,
            }))}
            primaryLabel="Overall Avg Loops"
            secondaryLabel="Evidence Selection Avg"
            emptyMessage="No completed reasoning tasks recorded yet. Run Evidence Justification or generate a report."
          />
        </div>

        <div className="rounded-xl border border-[#1f2f47] bg-[#0c1320] p-4 space-y-3">
          <div className="text-xs font-semibold text-slate-100">Feedback Validation Outcomes</div>
          <ForensicDonutChart
            centerLabel="Evaluated"
            data={[
              { label: "Accepted", value: dm?.feedback_validation_outcomes.accepted ?? 0, color: "#14b8a6" },
              { label: "Needs Clarification", value: dm?.feedback_validation_outcomes.needs_clarification ?? 0, color: "#f59e0b" },
              { label: "Quarantined", value: dm?.feedback_validation_outcomes.quarantined_for_review ?? 0, color: "#a78bfa" },
              { label: "Rejected", value: dm?.feedback_validation_outcomes.rejected ?? 0, color: "#fb7185" },
            ]}
            emptyMessage="No investigator feedback validated yet."
          />
        </div>

        <div className="rounded-xl border border-[#1f2f47] bg-[#0c1320] p-4 space-y-3">
          <div className="text-xs font-semibold text-slate-100">Evidence Processing Status</div>
          <ForensicBarChart
            data={Object.entries(dm?.evidence_and_processing.by_status || {}).map(([label, value]) => ({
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
            emptyMessage="No evidence files ingested yet."
          />
        </div>
      </div>

      {/* Expanded Intelligence Dashboard Panels */}
      {expanded && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          <div className="rounded-xl border border-[#1f2f47] bg-[#0c1320] p-4 space-y-3">
            <div className="flex items-center justify-between">
              <div className="text-xs font-semibold text-slate-100">Confidence Stance Distribution</div>
              <span className="text-[10px] font-mono text-slate-400">
                {dm?.confidence_and_abstention.assessed_decisions ?? 0} assessed
              </span>
            </div>
            <ForensicBarChart
              data={Object.entries(dm?.confidence_and_abstention.stance_distribution || {}).map(([label, value]) => ({
                label: label.replace(/_/g, " "),
                value,
                color: label === "sufficient_support"
                  ? "#14b8a6"
                  : label === "insufficient_evidence"
                    ? "#fb7185"
                    : label === "conflicting_evidence"
                      ? "#f59e0b"
                      : "#22d3ee",
              }))}
              emptyMessage="No confidence assessments persisted yet."
            />
          </div>

          <div className="rounded-xl border border-[#1f2f47] bg-[#0c1320] p-4 space-y-3">
            <div className="flex items-center justify-between">
              <div className="text-xs font-semibold text-slate-100">Baseline vs Improved Benchmark</div>
              <button
                type="button"
                onClick={() => onNavigate("learning-admin")}
                className="text-[11px] text-cyan-300 hover:underline"
              >
                Policy Admin
              </button>
            </div>
            {!bench || !bench.available ? (
              <div className="rounded-lg border border-dashed border-[#2d415f] bg-[#090f1a]/70 p-4 text-[11px] text-slate-400">
                {bench?.message || "No held-out policy benchmark comparison has been executed yet."}
              </div>
            ) : (
              <div className="space-y-2 text-[11px]">
                <div className="flex flex-wrap items-center justify-between gap-2 text-slate-300">
                  <span className="font-mono">
                    {bench.baseline_policy_version} → <span className="text-cyan-300">{bench.candidate_policy_version}</span>
                  </span>
                  <span className={`px-2 py-0.5 rounded-full border text-[10px] font-semibold ${
                    bench.regression_detected
                      ? "bg-rose-500/15 text-rose-200 border-rose-500/35"
                      : bench.promotion_decision === "insufficient_ground_truth"
                        ? "bg-amber-500/15 text-amber-200 border-amber-500/35"
                        : "bg-teal-500/15 text-teal-200 border-teal-500/35"
                  }`}>
                    {bench.promotion_decision}
                  </span>
                </div>
                <p className="text-slate-400">{bench.message}</p>
                <div className="grid grid-cols-2 sm:grid-cols-3 gap-2">
                  {Object.entries(bench.deltas || {}).map(([k, d]) => (
                    <div key={k} className="p-2 rounded bg-[#090f1a] border border-[#1f2f47]">
                      <div className="text-[10px] text-slate-400 truncate">{k.replace(/_/g, " ")}</div>
                      <div className="font-mono text-xs text-slate-200">
                        {d === null ? "Unmeasured" : `${d >= 0 ? "+" : ""}${d.toFixed(3)}`}
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        </div>
      )}

      {/* Case-Wise Reasoning Table */}
      <div className="space-y-2">
        <div className="flex items-center justify-between">
          <div className="text-xs font-semibold text-slate-200">Case-Wise Average Reasoning Loops</div>
          <button
            type="button"
            onClick={() => onNavigate("learning-admin")}
            className="text-[11px] text-cyan-300 hover:underline"
          >
            Policy &amp; Memory Admin
          </button>
        </div>
        <DataTable
          dense
          rows={metrics?.case_wise_averages || []}
          rowKey={(r) => r.case_id}
          loading={loading && !metrics}
          emptyTitle="No completed reasoning tasks recorded yet"
          emptyMessage="Run an evidence examination in Evidence Justification or generate an investigation report to log real reasoning-loop telemetry."
          columns={[
            { key: "case_id", header: "Case ID", render: (r) => <span className="font-mono text-cyan-300">{r.case_id}</span> },
            { key: "completed_tasks", header: "Tasks", align: "right", render: (r) => <span className="font-mono">{r.completed_tasks}</span> },
            { key: "ev_avg", header: "Evidence Avg", align: "right", render: (r) => <span className="font-mono">{fmtNum(r.evidence_selection_avg_loops) ?? "—"}</span> },
            { key: "rp_avg", header: "Report Avg", align: "right", render: (r) => <span className="font-mono">{fmtNum(r.report_generation_avg_loops) ?? "—"}</span> },
            { key: "overall", header: "Overall", align: "right", render: (r) => <span className="font-mono font-semibold text-cyan-200">{r.avg_reasoning_loops.toFixed(2)}</span> },
          ]}
        />
      </div>

      <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-[#1f2f47] text-[11px] text-slate-400">
        <span>{metrics?.metric_methodology_note || "All telemetry reflects actual persisted SQLite records."}</span>
        <span className="font-mono">
          Splits clean: {metrics?.validated_learning_progress.split_leakage_detected ? "LEAKAGE FLAGGED" : "YES"} · Policies:{" "}
          {metrics?.validated_learning_progress.policy_versions_count ?? 1}
        </span>
      </div>
    </section>
  );
};
