import React, { useEffect, useState } from "react";
import { AlertTriangle, CheckCircle2, Lock, ShieldAlert, ShieldCheck, SlidersHorizontal } from "lucide-react";
import { api } from "../api";
import { LearningPerformancePanel } from "../components/LearningPerformancePanel";
import { MetricCard } from "../components/MetricCard";
import { ForensicBarChart } from "../components/SvgCharts";
import type { CaseRecord, LearningDashboardMetrics, SectionId } from "../types";

interface Props {
  activeCase: CaseRecord | null;
  onNavigate: (sec: SectionId) => void;
}

export const IntelligenceDashboardPage: React.FC<Props> = ({ activeCase, onNavigate }) => {
  const [metrics, setMetrics] = useState<LearningDashboardMetrics | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setLoading(true);
    setError(null);
    api
      .getLearningMetrics()
      .then(setMetrics)
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load persisted intelligence metrics."))
      .finally(() => setLoading(false));
  }, [activeCase?.case_id]);

  const dm = metrics?.dashboard_metrics;
  const jq = dm?.justification_quality;
  const ar = dm?.anomalies_and_reviews;
  const vc = dm?.verified_corrections_incorporated;
  const fmtPct = (v: number | null | undefined) =>
    v === null || v === undefined || !Number.isFinite(v) ? null : `${(v * 100).toFixed(1)}%`;
  const fmtNum = (v: number | null | undefined, d = 2) =>
    v === null || v === undefined || !Number.isFinite(v) ? null : v.toFixed(d);

  return (
    <div className="space-y-5">
      <div className="bg-[#101929] border border-[#1f2f47] rounded-2xl p-5 flex flex-wrap items-start justify-between gap-4">
        <div className="space-y-1 max-w-3xl">
          <div className="flex flex-wrap items-center gap-2">
            <span className="px-2.5 py-0.5 rounded-full text-[10px] font-semibold border bg-cyan-500/15 text-cyan-200 border-cyan-500/35">
              10 MEASURABLE METRICS
            </span>
            <span className="px-2.5 py-0.5 rounded-full text-[10px] font-semibold border bg-amber-500/15 text-amber-200 border-amber-500/35">
              OFFLINE PAIRWISE PREFERENCE LINEAR SCORER (NON-RL)
            </span>
          </div>
          <h1 className="text-xl font-bold text-slate-100">Intelligence &amp; Learning Dashboard</h1>
          <p className="text-xs text-slate-400">
            Persisted SQLite metrics covering cases, evidence processing, anomalies/reviews, feedback validation, justification quality, genuine reasoning loops, confidence/abstention, verified learning records, and baseline vs improved benchmarks. Unmeasured indicators display explicitly.
          </p>
        </div>

        <button
          type="button"
          onClick={() => onNavigate("learning-admin")}
          className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg text-xs font-semibold bg-[#162236] hover:bg-[#1e2f4b] border border-[#2d415f] text-cyan-200"
        >
          <SlidersHorizontal className="w-3.5 h-3.5" />
          Learning &amp; Policy Admin
        </button>
      </div>

      {error && (
        <div className="p-3.5 rounded-xl bg-rose-950/50 border border-rose-500/40 text-xs text-rose-200">{error}</div>
      )}

      {/* Primary 10-Metric Expanded Telemetry Panel */}
      <LearningPerformancePanel activeCaseId={activeCase?.case_id || null} onNavigate={onNavigate} expanded />

      {/* Justification Quality Breakdown */}
      <section className="bg-[#101929] border border-[#1f2f47] rounded-2xl p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-xs font-bold uppercase tracking-wider text-slate-200">
              Evidence Justification Quality Breakdown
            </h2>
            <p className="text-[11px] text-slate-400 mt-0.5">
              Computed strictly from persisted EvidenceSelectionDecision rows.
            </p>
          </div>
          <span className="text-[11px] font-mono text-slate-400">
            {jq?.decisions_total ?? 0} total decision(s)
          </span>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3">
          <MetricCard
            label="Avg Selected Evidence"
            value={fmtNum(jq?.avg_selected_evidence)}
            emptyLabel="Unmeasured"
            subtitle="Per examination"
            accent="cyan"
            loading={loading}
          />
          <MetricCard
            label="Avg Rejected Alternatives"
            value={fmtNum(jq?.avg_rejected_alternatives)}
            emptyLabel="Unmeasured"
            subtitle="Explicitly explained"
            accent="blue"
            loading={loading}
          />
          <MetricCard
            label="Provenance Completeness"
            value={fmtPct(jq?.provenance_completeness_avg)}
            emptyLabel="Unmeasured"
            subtitle="Hash + source ref + TS"
            accent="teal"
            icon={ShieldCheck}
            loading={loading}
          />
          <MetricCard
            label="Epistemic Separation"
            value={fmtPct(jq?.epistemic_separation_coverage)}
            emptyLabel="Unmeasured"
            subtitle="4-tier coverage"
            accent="violet"
            loading={loading}
          />
          <MetricCard
            label="Revised Decisions"
            value={jq?.revised_decisions_count ?? 0}
            subtitle="Genuine post-feedback updates"
            accent="amber"
            loading={loading}
          />
        </div>
      </section>

      {/* Anomalies Severity + Verified Learning Split Integrity */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="bg-[#101929] border border-[#1f2f47] rounded-2xl p-5 space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-xs font-bold uppercase tracking-wider text-slate-200 flex items-center gap-1.5">
              <AlertTriangle className="w-4 h-4 text-amber-400" />
              Anomalies &amp; Findings by Severity
            </h2>
            <span className="text-[11px] font-mono text-slate-400">
              {ar?.investigator_reviews_total ?? 0} review(s)
            </span>
          </div>
          <ForensicBarChart
            data={Object.entries(ar?.by_severity || {}).map(([label, value]) => ({
              label,
              value,
              color: label.toLowerCase().includes("high")
                ? "#fb7185"
                : label.toLowerCase().includes("medium")
                  ? "#f59e0b"
                  : label.toLowerCase().includes("low")
                    ? "#3b82f6"
                    : "#22d3ee",
            }))}
            emptyMessage="No anomalies or findings detected yet."
          />
          <div className="flex flex-wrap gap-2 text-[11px] text-slate-300 pt-1">
            <span className="px-2 py-0.5 rounded bg-[#090f1a] border border-[#1f2f47]">Confirmed: <b>{ar?.confirmed ?? 0}</b></span>
            <span className="px-2 py-0.5 rounded bg-[#090f1a] border border-[#1f2f47]">Rejected: <b>{ar?.rejected ?? 0}</b></span>
            <span className="px-2 py-0.5 rounded bg-[#090f1a] border border-[#1f2f47]">Further Exam: <b>{ar?.requires_further_exam ?? 0}</b></span>
            <span className="px-2 py-0.5 rounded bg-[#090f1a] border border-[#1f2f47]">Pending: <b>{ar?.pending_review ?? 0}</b></span>
          </div>
        </div>

        <div className="bg-[#101929] border border-[#1f2f47] rounded-2xl p-5 space-y-4">
          <div className="flex items-center justify-between">
            <h2 className="text-xs font-bold uppercase tracking-wider text-slate-200 flex items-center gap-1.5">
              <Lock className="w-4 h-4 text-teal-400" />
              Verified Learning Split &amp; Leakage Guard
            </h2>
            {vc?.split_leakage_detected ? (
              <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full bg-rose-500/15 border border-rose-500/40 text-[10px] font-semibold text-rose-200">
                <ShieldAlert className="w-3 h-3" /> LEAKAGE DETECTED
              </span>
            ) : (
              <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full bg-teal-500/15 border border-teal-500/40 text-[10px] font-semibold text-teal-200">
                <CheckCircle2 className="w-3 h-3" /> CASE-DISJOINT
              </span>
            )}
          </div>

          <div className="grid grid-cols-3 gap-3">
            <MetricCard label="Train Split" value={vc?.dataset_splits.train ?? 0} accent="blue" />
            <MetricCard label="Validation Split" value={vc?.dataset_splits.validation ?? 0} accent="cyan" />
            <MetricCard label="Held-Out Test" value={vc?.dataset_splits.held_out_test ?? 0} accent="teal" />
          </div>

          <div className="p-3 rounded-xl bg-[#090f1a] border border-[#1f2f47] text-[11px] text-slate-300 space-y-1">
            <div>
              <b>Cross-Case Abstracted Pattern Transfer:</b>{" "}
              {metrics?.validated_learning_progress.cross_case_learning_enabled ? "Enabled (PII scrubbed)" : "Disabled"}
            </div>
            <div>
              <b>Genuine RL Status:</b> Not implemented yet. Active model is{" "}
              <span className="font-mono text-cyan-300">
                {metrics?.validated_learning_progress.active_algorithm_label || "Deterministic Baseline Scorer"}
              </span>{" "}
              with Qwen 2.5 1.5B weights frozen.
            </div>
            <div>
              <b>Automatic Policy Promotion:</b> Disabled (human-gated promotion requires independent ground truth and zero regression).
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};
