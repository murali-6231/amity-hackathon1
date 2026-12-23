import React, { useEffect, useState } from "react";
import { AlertTriangle, CheckCircle2, Lock, ShieldAlert, SlidersHorizontal } from "lucide-react";
import { api } from "../api";
import { LearningPerformancePanel } from "../components/LearningPerformancePanel";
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

  const hasSeverityData = Object.values(ar?.by_severity || {}).some((v) => v > 0);

  return (
    <div className="space-y-6">
      <header className="pb-5 border-b border-[#26221C] flex flex-wrap items-start justify-between gap-4">
        <div className="space-y-2 max-w-3xl">
          <div className="text-xs text-[#918878]">
            10 persisted metrics · Offline pairwise preference linear scorer (non-RL)
          </div>
          <h1 className="text-2xl font-semibold tracking-[-0.015em] text-[#F0ECE3] leading-snug">
            Intelligence &amp; Learning Dashboard
          </h1>
          <p className="text-xs text-[#918878] leading-relaxed">
            Persisted SQLite metrics covering cases, evidence processing, anomalies and reviews, feedback validation, justification quality, reasoning loops, confidence and abstention, verified learning records, and baseline vs improved benchmarks. Unmeasured indicators display explicitly.
          </p>
        </div>

        <button
          type="button"
          onClick={() => onNavigate("learning-admin")}
          className="cw-btn-secondary px-3 py-2 text-xs"
        >
          <SlidersHorizontal className="w-3.5 h-3.5" />
          Learning &amp; policy admin
        </button>
      </header>

      {error && (
        <div role="alert" className="p-3 rounded-md bg-[#C96862]/12 border border-[#C96862]/40 text-xs text-[#E09B97]">
          {error}
        </div>
      )}

      <LearningPerformancePanel activeCaseId={activeCase?.case_id || null} onNavigate={onNavigate} expanded />

      {/* Justification Quality Breakdown */}
      <section className="cw-panel overflow-hidden">
        <div className="px-5 py-3 border-b border-[#26221C] bg-[#100F0D] flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-sm font-semibold text-[#F0ECE3]">Evidence justification quality</h2>
            <p className="text-xs text-[#918878]">
              Computed strictly from persisted EvidenceSelectionDecision rows.
            </p>
          </div>
          <span className="text-xs font-mono text-[#918878]">
            {jq?.decisions_total ?? 0} total decision(s)
          </span>
        </div>

        {loading ? (
          <div className="p-5 text-xs text-[#918878]">Loading justification metrics…</div>
        ) : (jq?.decisions_total ?? 0) === 0 ? (
          <div className="p-5 text-xs text-[#918878] leading-relaxed">
            No evidence selection decisions recorded yet. Run an examination in Evidence Justification to populate selection counts, provenance completeness, and epistemic separation metrics.
          </div>
        ) : (
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 divide-y sm:divide-y-0 sm:divide-x divide-[#1E1B16]">
            <div className="p-4 space-y-1">
              <div className="text-xs text-[#918878]">Avg selected evidence</div>
              <div className="font-mono text-lg font-semibold text-[#F0ECE3] tabular-nums">
                {fmtNum(jq?.avg_selected_evidence) ?? "Unmeasured"}
              </div>
              <div className="text-[11px] text-[#7A7164]">Per examination</div>
            </div>
            <div className="p-4 space-y-1">
              <div className="text-xs text-[#918878]">Avg rejected alternatives</div>
              <div className="font-mono text-lg font-semibold text-[#F0ECE3] tabular-nums">
                {fmtNum(jq?.avg_rejected_alternatives) ?? "Unmeasured"}
              </div>
              <div className="text-[11px] text-[#7A7164]">Explicitly explained</div>
            </div>
            <div className="p-4 space-y-1">
              <div className="text-xs text-[#918878]">Provenance completeness</div>
              <div className="font-mono text-lg font-semibold text-[#F0ECE3] tabular-nums">
                {fmtPct(jq?.provenance_completeness_avg) ?? "Unmeasured"}
              </div>
              <div className="text-[11px] text-[#7A7164]">Hash + source ref + TS</div>
            </div>
            <div className="p-4 space-y-1">
              <div className="text-xs text-[#918878]">Epistemic separation</div>
              <div className="font-mono text-lg font-semibold text-[#F0ECE3] tabular-nums">
                {fmtPct(jq?.epistemic_separation_coverage) ?? "Unmeasured"}
              </div>
              <div className="text-[11px] text-[#7A7164]">4-tier coverage</div>
            </div>
            <div className="p-4 space-y-1">
              <div className="text-xs text-[#918878]">Revised decisions</div>
              <div className="font-mono text-lg font-semibold text-[#F0ECE3] tabular-nums">
                {jq?.revised_decisions_count ?? 0}
              </div>
              <div className="text-[11px] text-[#7A7164]">Post-feedback updates</div>
            </div>
          </div>
        )}
      </section>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="cw-panel p-5 space-y-4">
          <div className="flex items-center justify-between gap-2">
            <h2 className="text-sm font-semibold text-[#F0ECE3] flex items-center gap-2">
              <AlertTriangle className="w-4 h-4 text-[#D99844]" />
              Anomalies &amp; findings by severity
            </h2>
            <span className="text-xs font-mono text-[#918878]">
              {ar?.investigator_reviews_total ?? 0} review(s)
            </span>
          </div>
          {hasSeverityData ? (
            <ForensicBarChart
              data={Object.entries(ar?.by_severity || {}).map(([label, value]) => ({
                label,
                value,
                color: label.toLowerCase().includes("high")
                  ? "#C96862"
                  : label.toLowerCase().includes("medium")
                    ? "#D99844"
                    : label.toLowerCase().includes("low")
                      ? "#918878"
                      : "#C8A972",
              }))}
            />
          ) : (
            <p className="text-xs text-[#918878] leading-relaxed">
              No anomalies or findings detected yet. Upload and analyse evidence files to populate severity counts.
            </p>
          )}
          <div className="flex flex-wrap gap-2 text-xs text-[#B8B0A0] pt-2 border-t border-[#1E1B16]">
            <span className="px-2 py-0.5 rounded bg-[#090807] border border-[#26221C]">Confirmed: <b className="text-[#F0ECE3]">{ar?.confirmed ?? 0}</b></span>
            <span className="px-2 py-0.5 rounded bg-[#090807] border border-[#26221C]">Rejected: <b className="text-[#F0ECE3]">{ar?.rejected ?? 0}</b></span>
            <span className="px-2 py-0.5 rounded bg-[#090807] border border-[#26221C]">Further exam: <b className="text-[#F0ECE3]">{ar?.requires_further_exam ?? 0}</b></span>
            <span className="px-2 py-0.5 rounded bg-[#090807] border border-[#26221C]">Pending: <b className="text-[#F0ECE3]">{ar?.pending_review ?? 0}</b></span>
          </div>
        </div>

        <div className="cw-panel p-5 space-y-4">
          <div className="flex items-center justify-between gap-2">
            <h2 className="text-sm font-semibold text-[#F0ECE3] flex items-center gap-2">
              <Lock className="w-4 h-4 text-[#918878]" />
              Verified learning split &amp; leakage guard
            </h2>
            {vc?.split_leakage_detected ? (
              <span className="cw-badge bg-[#C96862]/12 border-[#C96862]/40 text-[#E09B97]">
                <ShieldAlert className="w-3 h-3" /> Leakage detected
              </span>
            ) : (
              <span className="cw-badge bg-[#7FB897]/10 border-[#7FB897]/35 text-[#8FC4A5]">
                <CheckCircle2 className="w-3 h-3" /> Case-disjoint
              </span>
            )}
          </div>

          <div className="grid grid-cols-3 divide-x divide-[#1E1B16] rounded-md border border-[#26221C] bg-[#100F0D]">
            <div className="p-3 space-y-1">
              <div className="text-xs text-[#918878]">Train split</div>
              <div className="font-mono text-lg font-semibold text-[#F0ECE3] tabular-nums">{vc?.dataset_splits.train ?? 0}</div>
            </div>
            <div className="p-3 space-y-1">
              <div className="text-xs text-[#918878]">Validation split</div>
              <div className="font-mono text-lg font-semibold text-[#F0ECE3] tabular-nums">{vc?.dataset_splits.validation ?? 0}</div>
            </div>
            <div className="p-3 space-y-1">
              <div className="text-xs text-[#918878]">Held-out test</div>
              <div className="font-mono text-lg font-semibold text-[#F0ECE3] tabular-nums">{vc?.dataset_splits.held_out_test ?? 0}</div>
            </div>
          </div>

          <div className="p-3 rounded-md bg-[#090807] border border-[#26221C] text-xs text-[#B8B0A0] space-y-2 leading-relaxed">
            <div>
              <b className="text-[#F0ECE3]">Cross-case abstracted pattern transfer:</b>{" "}
              {metrics?.validated_learning_progress.cross_case_learning_enabled ? "Enabled (PII scrubbed)" : "Disabled"}
            </div>
            <div>
              <b className="text-[#F0ECE3]">Reinforcement learning status:</b> Not implemented. Active scorer is{" "}
              <span className="font-mono text-[#D8BC88]">
                {metrics?.validated_learning_progress.active_algorithm_label || "Deterministic Baseline Scorer"}
              </span>{" "}
              with Qwen 2.5 1.5B weights frozen.
            </div>
            <div>
              <b className="text-[#F0ECE3]">Automatic policy promotion:</b> Disabled (human-gated promotion requires independent ground truth and zero regression).
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};
