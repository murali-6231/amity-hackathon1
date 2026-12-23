import React, { useEffect, useState } from "react";
import { CheckCircle2, Cpu, Database, Lock, RefreshCw, RotateCcw, ShieldAlert, ShieldCheck, Sliders } from "lucide-react";
import { api } from "../api";
import { DataTable } from "../components/DataTable";
import { LoadingCard, WorkspaceBanners } from "../components/InnovationPrimitives";
import { MetricCard } from "../components/MetricCard";
import { ForensicBarChart } from "../components/SvgCharts";
import type {
  FeedbackEntryRecord,
  LearningDashboardMetrics,
  LearningPolicyVersionItem,
  PolicyBenchmarkComparisonItem,
  ValidatedLearningMemoryItem,
} from "../types";

export const LearningAdminPage: React.FC = () => {
  const [metrics, setMetrics] = useState<LearningDashboardMetrics | null>(null);
  const [feedbackQueue, setFeedbackQueue] = useState<FeedbackEntryRecord[]>([]);
  const [memoryRecords, setMemoryRecords] = useState<ValidatedLearningMemoryItem[]>([]);
  const [policies, setPolicies] = useState<LearningPolicyVersionItem[]>([]);
  const [comparisons, setComparisons] = useState<PolicyBenchmarkComparisonItem[]>([]);
  const [activePolicy, setActivePolicy] = useState<string>("pol-v1.0-baseline");
  const [crossCaseEnabled, setCrossCaseEnabled] = useState<boolean>(true);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [overrideReasons, setOverrideReasons] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  const loadAll = async () => {
    setLoading(true);
    setError(null);
    try {
      const [m, fb, mem, pol] = await Promise.all([
        api.getLearningMetrics(),
        api.listFeedbackEntries(),
        api.listLearningMemory(),
        api.listLearningPolicies(),
      ]);
      setMetrics(m);
      setCrossCaseEnabled(Boolean(m.validated_learning_progress.cross_case_learning_enabled));
      setFeedbackQueue(fb);
      setMemoryRecords(mem);
      setPolicies(pol.policies);
      setComparisons(pol.comparisons);
      setActivePolicy(pol.active_policy_version);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load learning administration data.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadAll();
  }, []);

  const handleToggleCrossCase = async (enabled: boolean) => {
    setError(null);
    try {
      await api.updateSettings({ cross_case_learning_enabled: enabled });
      setCrossCaseEnabled(enabled);
      setSuccess(`Abstracted cross-case pattern learning ${enabled ? "enabled" : "disabled"}. Case PII & case facts remain strictly isolated.`);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not update cross-case learning toggle.");
    }
  };

  const handleReviewFeedback = async (
    fb: FeedbackEntryRecord,
    decision: "accept" | "reject" | "quarantine" | "incorporate"
  ) => {
    const isOverride =
      (decision === "accept" || decision === "incorporate") &&
      (fb.validation_outcome === "REJECTED" || fb.validation_outcome === "QUARANTINED_FOR_REVIEW");
    const overrideReason = (overrideReasons[fb.feedback_id] || "").trim();
    if (isOverride && overrideReason.length < 10) {
      setError("Overriding a REJECTED or QUARANTINED entry requires an explicit written justification (minimum 10 characters).");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const res = await api.reviewFeedback(fb.feedback_id, {
        decision,
        override_reason: isOverride ? overrideReason : undefined,
        notes: overrideReason || undefined,
        associated_case_id: fb.associated_case_id || fb.submitted_case_id || fb.ui_case_id || undefined,
      });
      setSuccess(
        res.learning_record_id
          ? `Feedback ${fb.feedback_id} incorporated into learning record ${res.learning_record_id}.`
          : `Updated feedback ${fb.feedback_id} (${res.feedback.status}).`
      );
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Human review action failed.");
    } finally {
      setBusy(false);
    }
  };

  const handleTrainCandidate = async () => {
    setBusy(true);
    setError(null);
    setSuccess(null);
    try {
      const res = await api.trainLearningPolicy(false, "Authorised offline training run from Learning Admin");
      if (res.trained) {
        setSuccess(
          `Trained candidate Offline Pairwise Preference Linear Scorer (${String((res.policy as LearningPolicyVersionItem)?.policy_version)}) offline without touching Qwen weights.`
        );
      } else {
        setSuccess(String(res.requirement || "Training skipped due to insufficient verified training pairs."));
      }
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Offline scorer training failed.");
    } finally {
      setBusy(false);
    }
  };

  const handlePromotePolicy = async (candidateVersion: string) => {
    setBusy(true);
    setError(null);
    try {
      await api.promoteLearningPolicy(candidateVersion, "Human-approved promotion from Learning Admin");
      setSuccess(`Promoted verified policy ${candidateVersion} as active scorer.`);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Policy promotion blocked.");
    } finally {
      setBusy(false);
    }
  };

  const handleBenchmarkPolicy = async (candidateVersion: string) => {
    setBusy(true);
    setError(null);
    try {
      const comp = await api.benchmarkLearningPolicies(activePolicy, candidateVersion);
      setSuccess(comp.summary);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Policy benchmark failed.");
    } finally {
      setBusy(false);
    }
  };

  const handleRollback = async (targetVersion: string) => {
    setBusy(true);
    setError(null);
    try {
      await api.rollbackLearningPolicy(targetVersion, "Manual rollback from Learning Admin");
      setSuccess(`Active learning policy set to ${targetVersion}.`);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Policy rollback failed.");
    } finally {
      setBusy(false);
    }
  };

  if (loading) return <LoadingCard message="Loading Learning Memory, Policy Registry, and Benchmark Evaluation..." />;

  const trainCount = memoryRecords.filter((r) => r.dataset_split === "train").length;
  const valCount = memoryRecords.filter((r) => r.dataset_split === "validation").length;
  const testCount = memoryRecords.filter((r) => r.dataset_split === "held_out_test").length;
  const leakageFlagged = Boolean(metrics?.validated_learning_progress.split_leakage_detected);

  return (
    <div className="space-y-5">
      <div className="bg-[#101929] rounded-2xl border border-[#1f2f47] p-5 flex flex-wrap items-start justify-between gap-4">
        <div className="space-y-1 max-w-3xl">
          <div className="flex flex-wrap items-center gap-2">
            <span className="px-2.5 py-0.5 rounded-full text-[10px] font-semibold bg-amber-500/15 text-amber-200 border border-amber-500/35">
              OFFLINE PAIRWISE PREFERENCE LINEAR SCORER (NON-RL)
            </span>
            <span className="font-mono text-xs px-2.5 py-0.5 rounded-full bg-cyan-500/15 text-cyan-200 border border-cyan-500/35">
              Active Policy: {activePolicy}
            </span>
          </div>
          <h1 className="text-xl font-bold text-slate-100">Learning Administration, Policy Versions &amp; Safeguards</h1>
          <p className="text-xs text-slate-400">
            Manage validated evidence-selection learning memory, case-disjoint train/validation/held-out datasets, offline <b className="text-slate-200">Offline Pairwise Preference Linear Scorer</b> training, 10-metric benchmark comparisons, human-gated promotion, rollback, and quarantined feedback review. Qwen 2.5 1.5B weights remain unmodified. Genuine reinforcement learning is <b className="text-slate-200">not</b> yet implemented and remains gated on sufficient verified data and independent evaluation.
          </p>
        </div>

        <button
          type="button"
          onClick={() => void loadAll()}
          className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg text-xs font-medium border border-[#2d415f] bg-[#162236] hover:bg-[#1e2f4b] text-slate-200"
        >
          <RefreshCw className="w-3.5 h-3.5" />
          Refresh
        </button>
      </div>

      <WorkspaceBanners error={error} success={success} onDismissError={() => setError(null)} onDismissSuccess={() => setSuccess(null)} />

      {leakageFlagged && (
        <div className="p-3.5 rounded-xl bg-rose-950/50 border border-rose-500/40 text-xs text-rose-200 flex items-center gap-2">
          <ShieldAlert className="w-4 h-4 shrink-0 text-rose-300" />
          <span>Split leakage warning: overlapping case IDs were detected across train/validation/held-out splits. Resolve before training or benchmarking.</span>
        </div>
      )}

      {/* Top KPIs */}
      <div className="grid grid-cols-2 lg:grid-cols-5 gap-3">
        <MetricCard label="Active Policy" value={activePolicy} badge="NON-RL" accent="cyan" icon={Cpu} />
        <MetricCard label="Train Split" value={trainCount} subtitle="Case-disjoint" accent="blue" icon={Database} />
        <MetricCard label="Validation Split" value={valCount} subtitle="Case-disjoint" accent="violet" />
        <MetricCard label="Held-Out Test" value={testCount} subtitle="Independent eval" accent="teal" />
        <MetricCard label="Completed Tasks" value={metrics?.completed_tasks_total ?? 0} subtitle="Telemetry base" accent="amber" />
      </div>

      {/* Controls Grid */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        <div className="bg-[#101929] rounded-2xl border border-[#1f2f47] p-5 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-sm font-semibold text-slate-100 flex items-center gap-2">
              <Lock className="w-4 h-4 text-teal-400" />
              Case Isolation &amp; Transfer
            </h2>
            <label className="inline-flex items-center gap-2 text-[11px] font-medium text-slate-300 cursor-pointer">
              <input
                type="checkbox"
                checked={crossCaseEnabled}
                onChange={(e) => void handleToggleCrossCase(e.target.checked)}
              />
              Cross-Case Abstracted Patterns
            </label>
          </div>
          <p className="text-xs text-slate-400">
            Confidential case facts, identities, phones, IPs, and exact IDs from one investigation are never used as facts in another. Only scrubbed structural patterns are marked transferable when enabled.
          </p>
        </div>

        <div className="bg-[#101929] rounded-2xl border border-[#1f2f47] p-5 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-sm font-semibold text-slate-100 flex items-center gap-2">
              <Cpu className="w-4 h-4 text-cyan-400" />
              Offline Linear Scorer
            </h2>
            <button
              type="button"
              disabled={busy}
              onClick={() => void handleTrainCandidate()}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-semibold bg-cyan-600 hover:bg-cyan-500 text-white disabled:opacity-50"
            >
              <Sliders className="w-3.5 h-3.5" />
              Train Candidate Scorer
            </button>
          </div>
          <p className="text-xs text-slate-400">
            Fits a regularized <b className="text-slate-200">LogisticRegression</b> linear pairwise preference scorer solely on verified, case-disjoint <b className="text-slate-200">train</b> records. This is <b className="text-slate-200">not</b> genuine RL. Automatic promotion is disabled.
          </p>
        </div>

        <div className="bg-[#101929] rounded-2xl border border-[#1f2f47] p-5 space-y-2">
          <h2 className="text-xs font-bold uppercase tracking-wider text-slate-300">Split Distribution</h2>
          <ForensicBarChart
            data={[
              { label: "Train", value: trainCount, color: "#3b82f6" },
              { label: "Validation", value: valCount, color: "#a78bfa" },
              { label: "Held-Out", value: testCount, color: "#14b8a6" },
            ]}
            emptyMessage="No verified records yet."
          />
        </div>
      </div>

      {/* Policy Versions Registry & Rollback */}
      <div className="bg-[#101929] rounded-2xl border border-[#1f2f47] p-5 space-y-3">
        <h2 className="text-sm font-semibold text-slate-100">Learning Policy Versions &amp; Rollback</h2>
        <DataTable
          dense
          rows={policies}
          rowKey={(p) => p.policy_version}
          emptyTitle="No learning policies registered"
          emptyMessage="The baseline deterministic scorer registers automatically on database initialization."
          columns={[
            {
              key: "ver",
              header: "Policy Version",
              render: (p) => <span className="font-mono font-semibold text-cyan-300">{p.policy_version}</span>,
            },
            {
              key: "alg",
              header: "Algorithm",
              render: (p) => (
                <div>
                  <div className="font-medium text-slate-100">{p.algorithm_label || p.algorithm_name}</div>
                  <div className="font-mono text-[10px] text-slate-400">{p.algorithm_name}</div>
                </div>
              ),
            },
            {
              key: "splits",
              header: "Splits (Tr/Va/Te)",
              align: "center",
              render: (p) => (
                <span className="font-mono text-[11px]">
                  {p.train_record_count} / {p.validation_record_count} / {p.heldout_test_record_count}
                </span>
              ),
            },
            {
              key: "status",
              header: "Status",
              render: (p) => (
                <span
                  className={`px-2 py-0.5 rounded-full text-[10px] font-semibold border ${
                    p.is_active
                      ? "bg-teal-500/15 text-teal-200 border-teal-500/40"
                      : p.status === "rejected_regression"
                        ? "bg-rose-500/15 text-rose-200 border-rose-500/40"
                        : "bg-slate-700/40 text-slate-200 border-slate-500/40"
                  }`}
                >
                  {p.is_active ? "ACTIVE" : p.status.toUpperCase()}
                </span>
              ),
            },
            {
              key: "notes",
              header: "Notes",
              render: (p) => <span className="text-slate-400 text-[11px] max-w-xs block truncate">{p.notes}</span>,
            },
            {
              key: "controls",
              header: "Controls",
              align: "right",
              render: (p) => (
                <div className="space-x-1.5 whitespace-nowrap">
                  {!p.is_active && (
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => void handleBenchmarkPolicy(p.policy_version)}
                      className="px-2.5 py-1 rounded-lg border border-[#2d415f] bg-[#162236] hover:bg-[#1e2f4b] text-[11px] font-medium text-slate-200"
                    >
                      Benchmark
                    </button>
                  )}
                  {!p.is_active && p.status === "candidate" && (() => {
                    const latestComp = comparisons.find((c) => c.candidate_policy_version === p.policy_version);
                    const promotable = Boolean(
                      latestComp &&
                        !latestComp.regression_detected &&
                        !["insufficient_ground_truth", "blocked_unmeasured_metrics", "blocked_regression"].includes(latestComp.promotion_decision)
                    );
                    return (
                      <button
                        type="button"
                        disabled={busy || !promotable}
                        title={
                          promotable
                            ? "Promote verified candidate policy"
                            : "Requires held-out benchmark with independent ground truth and zero regression"
                        }
                        onClick={() => void handlePromotePolicy(p.policy_version)}
                        className="px-2.5 py-1 rounded-lg bg-teal-600 hover:bg-teal-500 text-white text-[11px] font-semibold disabled:opacity-40"
                      >
                        Promote
                      </button>
                    );
                  })()}
                  {!p.is_active && p.status !== "rejected_regression" && p.status !== "candidate" && (
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => void handleRollback(p.policy_version)}
                      className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-[#162236] hover:bg-[#1e2f4b] border border-cyan-500/40 text-cyan-200 text-[11px] font-semibold"
                    >
                      <RotateCcw className="w-3 h-3" />
                      Rollback
                    </button>
                  )}
                </div>
              ),
            },
          ]}
        />
      </div>

      {/* 10-Metric Benchmark Comparisons */}
      {comparisons.length > 0 && (
        <div className="bg-[#101929] rounded-2xl border border-[#1f2f47] p-5 space-y-3">
          <h2 className="text-sm font-semibold text-slate-100">Version-by-Version Held-Out Benchmark Comparisons (10 Metrics)</h2>
          <div className="space-y-3">
            {comparisons.slice(0, 4).map((comp) => (
              <div key={comp.comparison_id} className="p-4 rounded-xl border border-[#1f2f47] bg-[#0c1320] space-y-2 text-xs">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="font-semibold text-slate-100">
                    <span className="font-mono">{comp.baseline_policy_version}</span> vs{" "}
                    <span className="font-mono text-cyan-300">{comp.candidate_policy_version}</span>
                  </div>
                  <span
                    className={`inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[10px] font-semibold border ${
                      comp.regression_detected
                        ? "bg-rose-500/15 text-rose-200 border-rose-500/40"
                        : comp.promotion_decision === "insufficient_ground_truth"
                          ? "bg-amber-500/15 text-amber-200 border-amber-500/40"
                          : "bg-teal-500/15 text-teal-200 border-teal-500/40"
                    }`}
                  >
                    {comp.regression_detected ? <ShieldAlert className="w-3.5 h-3.5" /> : <ShieldCheck className="w-3.5 h-3.5" />}
                    {comp.promotion_decision}
                  </span>
                </div>
                <p className="text-slate-400">{comp.summary}</p>
                <div className="grid grid-cols-2 md:grid-cols-5 gap-2 text-[11px]">
                  {Object.entries(comp.deltas).map(([k, delta]) => {
                    const rawCand = comp.candidate_metrics[k];
                    const candNum = typeof rawCand === "number" ? rawCand : null;
                    return (
                      <div key={k} className="p-2 rounded-lg bg-[#090f1a] border border-[#1f2f47]">
                        <div className="text-slate-400 truncate">{k.replace(/_/g, " ")}</div>
                        <div className="font-mono font-semibold text-slate-100">
                          {candNum !== null ? candNum.toFixed(3) : "Unmeasured"}{" "}
                          {delta !== null ? (
                            <span className={delta > 0 ? "text-teal-300" : delta < 0 ? "text-amber-300" : "text-slate-400"}>
                              ({delta >= 0 ? "+" : ""}{delta.toFixed(3)})
                            </span>
                          ) : (
                            <span className="text-slate-500">(—)</span>
                          )}
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Authorised Feedback & Quarantine Review Queue */}
      <div className="bg-[#101929] rounded-2xl border border-[#1f2f47] p-5 space-y-3">
        <h2 className="text-sm font-semibold text-slate-100">
          Authorised Feedback &amp; Quarantine Review Queue ({feedbackQueue.length})
        </h2>
        {feedbackQueue.length === 0 ? (
          <p className="text-xs text-slate-500">No feedback entries submitted yet.</p>
        ) : (
          <div className="space-y-2 max-h-96 overflow-y-auto pr-1">
            {feedbackQueue.map((fb) => (
              <div key={fb.feedback_id} className="p-3 rounded-xl border border-[#1f2f47] bg-[#0c1320] flex flex-wrap items-start justify-between gap-3 text-xs">
                <div className="space-y-1 max-w-2xl">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-mono font-semibold text-cyan-300">{fb.feedback_id}</span>
                    <span className="px-2 py-0.5 rounded-full bg-[#090f1a] border border-[#2d415f] text-[10px] text-slate-200">
                      {fb.validation_outcome}
                    </span>
                    <span className="px-2 py-0.5 rounded-full bg-slate-700/40 text-slate-200 text-[10px]">
                      {fb.context_decision}
                    </span>
                    {fb.associated_case_id && <span className="font-mono text-cyan-300 text-[11px]">{fb.associated_case_id}</span>}
                  </div>
                  <p className="text-slate-200">{fb.feedback_text}</p>
                  {(fb.validation_outcome === "REJECTED" || fb.validation_outcome === "QUARANTINED_FOR_REVIEW") && (
                    <input
                      value={overrideReasons[fb.feedback_id] || ""}
                      onChange={(e) => setOverrideReasons((prev) => ({ ...prev, [fb.feedback_id]: e.target.value }))}
                      placeholder="Explicit override justification (min 10 chars required to accept/incorporate)"
                      className="w-full mt-1 px-2.5 py-1.5 text-[11px] cw-input-dark border-amber-500/40"
                    />
                  )}
                </div>
                <div className="flex flex-wrap gap-1.5">
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => void handleReviewFeedback(fb, "incorporate")}
                    className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-teal-600 hover:bg-teal-500 text-white text-[11px] font-semibold"
                  >
                    <CheckCircle2 className="w-3 h-3" />
                    Verify &amp; Incorporate
                  </button>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => void handleReviewFeedback(fb, "quarantine")}
                    className="px-2.5 py-1 rounded-lg border border-violet-500/40 bg-violet-500/15 text-violet-200 text-[11px]"
                  >
                    Quarantine
                  </button>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => void handleReviewFeedback(fb, "reject")}
                    className="px-2.5 py-1 rounded-lg border border-rose-500/40 bg-rose-500/15 text-rose-200 text-[11px]"
                  >
                    Reject
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Validated Learning Memory Records */}
      <div className="bg-[#101929] rounded-2xl border border-[#1f2f47] p-5 space-y-3">
        <h2 className="text-sm font-semibold text-slate-100 flex items-center gap-2">
          <Database className="w-4 h-4 text-cyan-400" />
          Validated Learning Memory ({memoryRecords.length})
        </h2>
        <DataTable
          dense
          rows={memoryRecords}
          rowKey={(m) => m.learning_id}
          emptyTitle="No verified learning records yet"
          emptyMessage="Only context-confirmed, gateway-accepted feedback enters verified learning memory."
          columns={[
            { key: "id", header: "ID", render: (m) => <span className="font-mono font-semibold text-cyan-300">{m.learning_id}</span> },
            { key: "case", header: "Source Case", render: (m) => <span className="font-mono">{m.source_case_id}</span> },
            {
              key: "split",
              header: "Split",
              render: (m) => (
                <span className="px-2 py-0.5 rounded bg-[#090f1a] border border-[#2d415f] text-[10px] font-semibold uppercase text-slate-200">
                  {m.dataset_split}
                </span>
              ),
            },
            {
              key: "sel",
              header: "Original → Corrected",
              render: (m) => (
                <span className="font-mono text-[11px] text-slate-200">
                  {m.original_selection.join(", ") || "[]"} → {m.corrected_selection.join(", ") || "[]"}
                </span>
              ),
            },
            {
              key: "pat",
              header: "Abstracted Pattern",
              render: (m) => (
                <span className="text-slate-400 max-w-xs block truncate text-[11px]">
                  {String(m.abstracted_pattern.scrubbed_rationale || "")}
                </span>
              ),
            },
            {
              key: "hash",
              header: "Provenance",
              render: (m) => <span className="font-mono text-[10px] text-slate-500">{m.provenance_hash.slice(0, 12)}…</span>,
            },
          ]}
        />
      </div>
    </div>
  );
};
