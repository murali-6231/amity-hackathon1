import React, { useEffect, useState } from "react";
import { Activity, CheckCircle2, Cpu, HardDrive, Lock, Play, Shield, Sparkles } from "lucide-react";
import { api } from "../api";
import { StatusPill } from "../components/StatusPill";
import type { AdvancedSynthSeedResult, BenchmarkRunRecord, GroundTruthCompareResult, SovereignAIStatus, TrainingPrepResponse } from "../types";

interface Props {
  onSeedBenchmarkCase?: () => Promise<void>;
  onOpenCase?: (caseId: string) => void;
}

export const SovereignAIPage: React.FC<Props> = ({ onSeedBenchmarkCase, onOpenCase }) => {
  const [status, setStatus] = useState<SovereignAIStatus | null>(null);
  const [benchmarks, setBenchmarks] = useState<BenchmarkRunRecord[]>([]);
  const [runningBench, setRunningBench] = useState(false);
  const [seedingAdv, setSeedingAdv] = useState(false);
  const [advSeed, setAdvSeed] = useState<AdvancedSynthSeedResult | null>(null);
  const [gtCompare, setGtCompare] = useState<GroundTruthCompareResult | null>(null);
  const [prepResult, setPrepResult] = useState<TrainingPrepResponse | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = async () => {
    const [st, bms] = await Promise.all([api.getSovereignAIStatus(), api.listBenchmarks()]);
    setStatus(st);
    setBenchmarks(bms);
  };

  useEffect(() => {
    load().catch((err) => setError(err instanceof Error ? err.message : "Failed to load Sovereign AI telemetry."));
  }, []);

  const handleSelectProvider = async (providerId: string) => {
    setError(null);
    try {
      await api.updateSettings({ ai_provider: providerId, ollama_enabled: providerId === "ollama" });
      setMsg(`Active local AI provider set to '${providerId}'. External APIs remain blocked.`);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update local AI provider.");
    }
  };

  const handleRunBenchmark = async () => {
    setRunningBench(true);
    setMsg(null);
    setError(null);
    try {
      const res = await api.runBenchmark();
      setMsg(`Benchmark ${res.run_id} finished in ${res.duration_ms} ms (${res.passed ? "PASSED" : "REVIEW"}).`);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Benchmark run failed.");
    } finally {
      setRunningBench(false);
    }
  };

  const handleSeedAdvancedSynth = async () => {
    setSeedingAdv(true);
    setMsg(null);
    setError(null);
    try {
      const res = await api.seedAdvancedSynthetic();
      setAdvSeed(res);
      const cmp = await api.compareGroundTruth(res.case_id);
      setGtCompare(cmp);
      setMsg(`Generated & imported ${res.case_id} (${res.dataset_file_count} synthetic files; entity recall ${(cmp.entity_recall * 100).toFixed(1)}%).`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to seed advanced synthetic case.");
    } finally {
      setSeedingAdv(false);
    }
  };

  const handlePrepareTraining = async () => {
    setError(null);
    try {
      const res = await api.prepareTrainingPreview({
        dataset_ids: [],
        include_synthetic_benchmark_cases: true,
        max_examples_per_category: 10,
      });
      setPrepResult(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to prepare synthetic training preview.");
    }
  };

  const hw = status?.hardware;
  const activeHealth = status?.providers.active_health;

  return (
    <div className="space-y-6">
      <div className="bg-[#101929] rounded-2xl border border-[#1f2f47] p-5 flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-xl font-bold text-slate-100 flex items-center gap-2">
            <Shield className="w-5 h-5 text-cyan-400" />
            Sovereign Local AI, Hardware &amp; Benchmark Console
          </h1>
          <p className="text-xs text-slate-400 mt-0.5">
            100% local control: external AI APIs, silent model downloads, and unapproved training runs are strictly disabled.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <button onClick={handleRunBenchmark} disabled={runningBench} className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl text-xs font-semibold bg-teal-600 hover:bg-teal-500 text-white disabled:opacity-50">
            <Play className="w-3.5 h-3.5" />
            {runningBench ? "Running Benchmark..." : "Run Isolated Benchmark"}
          </button>
          {onSeedBenchmarkCase && (
            <button onClick={onSeedBenchmarkCase} className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl text-xs font-semibold bg-amber-500/15 hover:bg-amber-500/25 text-amber-200 border border-amber-500/35">
              <Sparkles className="w-3.5 h-3.5" />
              Open Synthetic Benchmark Case
            </button>
          )}
          <button onClick={handleSeedAdvancedSynth} disabled={seedingAdv} className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl text-xs font-semibold bg-cyan-600 hover:bg-cyan-500 text-white disabled:opacity-50">
            <Sparkles className="w-3.5 h-3.5" />
            {seedingAdv ? "Building CW-SYNTH-ADVANCED-001..." : "Seed CW-SYNTH-ADVANCED-001"}
          </button>
        </div>
      </div>

      {error && <div className="p-3 rounded-xl bg-rose-950/50 border border-rose-500/40 text-xs text-rose-200">{error}</div>}
      {msg && <div className="p-3 rounded-xl bg-cyan-950/35 border border-cyan-500/35 text-xs text-cyan-100">{msg}</div>}

      {gtCompare && advSeed && (
        <div className="bg-teal-950/25 rounded-2xl border border-teal-500/35 p-4 text-xs space-y-2">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="font-bold text-teal-200">Ground-Truth Verification: {gtCompare.case_id}</div>
            {onOpenCase && (
              <button onClick={() => onOpenCase(gtCompare.case_id)} className="px-3 py-1 rounded-lg bg-teal-600 hover:bg-teal-500 text-white font-semibold">
                Open {gtCompare.case_id}
              </button>
            )}
          </div>
          <div className="flex flex-wrap gap-4 text-teal-100">
            <span>Files: <b>{gtCompare.files_actual}/{gtCompare.files_expected}</b></span>
            <span>Ground-Truth Entities: <b>{gtCompare.entities_matched}/{gtCompare.entities_expected} ({(gtCompare.entity_recall * 100).toFixed(1)}%)</b></span>
            <span>Cross-File Entities: <b>{gtCompare.cross_file_entities_count}</b></span>
            <span>Events: <b>{gtCompare.events_actual}</b> (min expected {gtCompare.events_expected_min})</span>
            <span>Anomalies: <b>{gtCompare.anomalies_actual}</b></span>
          </div>
        </div>
      )}

      {/* Hardware Telemetry */}
      {hw && (
        <div className="grid grid-cols-1 md:grid-cols-3 gap-4 text-xs">
          <div className="bg-[#101929] rounded-2xl border border-[#1f2f47] p-4 space-y-1">
            <div className="font-semibold text-slate-300 flex items-center gap-1.5"><Cpu className="w-4 h-4 text-cyan-400" /> Compute &amp; OS</div>
            <div className="text-slate-100 font-medium">{hw.cpu_model}</div>
            <div className="text-slate-400">{hw.cpu_cores_logical} logical cores · {hw.os_name} ({hw.architecture})</div>
          </div>
          <div className="bg-[#101929] rounded-2xl border border-[#1f2f47] p-4 space-y-1">
            <div className="font-semibold text-slate-300 flex items-center gap-1.5"><Activity className="w-4 h-4 text-blue-400" /> Memory &amp; GPU VRAM</div>
            <div className="text-slate-100 font-medium">RAM: {hw.ram_available_gb} GB free / {hw.ram_total_gb} GB total ({hw.ram_used_pct}% used)</div>
            <div className="text-slate-400">{hw.gpus.map((g) => `${g.name} (${g.vram_gb} GB)`).join(" · ") || "No discrete GPU detected"}</div>
          </div>
          <div className="bg-[#101929] rounded-2xl border border-[#1f2f47] p-4 space-y-1">
            <div className="font-semibold text-slate-300 flex items-center gap-1.5"><HardDrive className="w-4 h-4 text-teal-400" /> Local Storage</div>
            <div className="text-slate-100 font-medium">{hw.disk_free_gb} GB free / {hw.disk_total_gb} GB total</div>
            <div className="text-slate-400">Hardware tier: <b className="text-slate-200">{hw.acceleration_tier}</b></div>
          </div>
        </div>
      )}

      {/* Providers */}
      {status && (
        <div className="bg-[#101929] rounded-2xl border border-[#1f2f47] p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-sm font-bold text-slate-100">Replaceable Local AI Provider Architecture</h2>
              <p className="text-xs text-slate-400">Active: <b className="text-slate-200">{activeHealth?.display_name}</b> — {activeHealth?.reason}</p>
            </div>
            <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full bg-teal-500/15 text-teal-200 border border-teal-500/35 text-xs font-medium">
              <Lock className="w-3.5 h-3.5" /> No External AI Fallback
            </span>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-3 text-xs">
            {Object.values(status.providers.providers).map((p) => {
              const isSelected = status.providers.active_provider_id === p.provider_id;
              return (
                <div key={p.provider_id} className={`p-4 rounded-xl border space-y-2 ${isSelected ? "border-cyan-500/60 bg-cyan-950/25" : "border-[#1f2f47] bg-[#0c1320]"}`}>
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold text-slate-100">{p.display_name}</span>
                    <StatusPill status={p.available ? "Confirmed" : "Requires verification"} />
                  </div>
                  <div className="text-slate-300">{p.reason}</div>
                  <div className="text-[11px] text-slate-400">
                    Endpoint: <code>{p.endpoint || "in-process"}</code> · Binary: {p.binary_installed ? "Detected" : "Not installed"}
                  </div>
                  <button
                    onClick={() => handleSelectProvider(p.provider_id)}
                    className={`w-full py-1.5 rounded-lg font-semibold ${isSelected ? "bg-cyan-600 text-white" : "bg-[#162236] hover:bg-[#1e2f4b] border border-[#2d415f] text-slate-200"}`}
                  >
                    {isSelected ? "Selected Active Provider" : "Select Provider"}
                  </button>
                </div>
              );
            })}
          </div>
        </div>
      )}

      {/* Recommended Local Models */}
      {status && (
        <div className="bg-[#101929] rounded-2xl border border-[#1f2f47] p-5 space-y-3">
          <h2 className="text-sm font-bold text-slate-100">Hardware-Matched Local Open-Weight Model Options (Not Auto-Downloaded)</h2>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-[#142034] text-slate-400 uppercase text-[10px] border-b border-[#1f2f47]">
                <tr>
                  <th className="px-3 py-2">Model</th>
                  <th className="px-3 py-2">Size / Quant</th>
                  <th className="px-3 py-2">Licence</th>
                  <th className="px-3 py-2">Host Fit</th>
                  <th className="px-3 py-2">Notes</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#1a273d]">
                {status.recommended_models.map((m) => (
                  <tr key={m.id}>
                    <td className="px-3 py-2.5 font-semibold text-slate-100">{m.family}<div className="font-mono text-[10px] text-slate-400">{m.id}</div></td>
                    <td className="px-3 py-2.5 text-slate-300">{m.disk_size_gb} GB · {m.quantization}</td>
                    <td className="px-3 py-2.5 text-slate-300">{m.licence}</td>
                    <td className="px-3 py-2.5"><StatusPill status={m.hardware_fit.includes("recommended") ? "Confirmed" : "Requires verification"} /></td>
                    <td className="px-3 py-2.5 text-slate-400">{m.hardware_note}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* Optional Tools */}
      {status?.optional_tools && (
        <div className="bg-[#101929] rounded-2xl border border-[#1f2f47] p-5 space-y-3">
          <h2 className="text-sm font-bold text-slate-100">Local OCR, Audio &amp; Video Tool Readiness</h2>
          <div className="grid grid-cols-1 md:grid-cols-3 gap-3 text-xs">
            {Object.entries(status.optional_tools).map(([k, info]) => {
              const label = info.available
                ? "Ready"
                : info.library_installed && info.model_weights_ready === false
                  ? "Weights pending"
                  : "Not installed";
              const cls = info.available
                ? "bg-teal-500/15 text-teal-200 border-teal-500/35"
                : info.library_installed && info.model_weights_ready === false
                  ? "bg-amber-500/15 text-amber-200 border-amber-500/35"
                  : "bg-slate-700/40 text-slate-300 border-slate-500/40";
              return (
                <div key={k} className="p-3 rounded-xl border border-[#1f2f47] bg-[#0c1320] space-y-1">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold text-slate-100">{k}</span>
                    <span className={`px-2 py-0.5 rounded-full text-[10px] font-semibold border ${cls}`}>{label}</span>
                  </div>
                  <div className="text-slate-400">{info.purpose}</div>
                  <div className="font-mono text-[10px] text-slate-500 truncate">{info.path || "Not installed"}</div>
                </div>
              );
            })}
          </div>
        </div>
      )}

      {/* Benchmarks & Training Prep */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5 text-xs">
        <div className="bg-[#101929] rounded-2xl border border-[#1f2f47] p-5 space-y-3">
          <div className="font-bold text-sm text-slate-100">Measured Benchmark Runs (Isolated from Training)</div>
          {benchmarks.length === 0 ? (
            <p className="text-slate-500">No benchmark runs yet. Click <b>Run Isolated Benchmark</b> above to measure actual extraction, timeline, entity, anomaly, and citation accuracy.</p>
          ) : (
            <div className="space-y-2.5">
              {benchmarks.slice(0, 4).map((b) => (
                <div key={b.run_id} className="p-3 rounded-xl bg-[#0c1320] border border-[#1f2f47] space-y-1">
                  <div className="flex items-center justify-between">
                    <span className="font-mono font-semibold text-cyan-300">{b.run_id} · {b.duration_ms} ms</span>
                    <StatusPill status={b.passed ? "Successfully analysed" : "Requires verification"} />
                  </div>
                  <div className="grid grid-cols-2 gap-1 text-[11px] text-slate-300 pt-1">
                    <span>Extraction rate: <b>{String(b.metrics.extraction_success_rate)}</b></span>
                    <span>Entity recall: <b>{String(b.metrics.entity_ground_truth_recall)}</b></span>
                    <span>Cross-file entities: <b>{String(b.metrics.cross_file_entities_matched)}</b></span>
                    <span>Anomaly recall: <b>{String(b.metrics.anomaly_expected_recall)}</b></span>
                    <span>Edge traceability: <b>{String(b.metrics.edge_source_traceability_rate)}</b></span>
                    <span>Pre/Post Hash OK: <b>{String(b.metrics.pre_post_hash_integrity_ok)}</b></span>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="bg-[#101929] rounded-2xl border border-[#1f2f47] p-5 space-y-3">
          <div className="font-bold text-sm text-slate-100">Training-Data Preparation (Licence-Gated, No Fine-Tuning)</div>
          <p className="text-slate-400">
            Prepares strictly synthetic / licence-approved training examples separated from evaluation benchmarks. Does not download models or start training without approval.
          </p>
          <button onClick={handlePrepareTraining} className="px-4 py-2 rounded-xl bg-[#162236] hover:bg-[#1e2f4b] border border-[#2d415f] text-slate-100 font-semibold">
            Preview Synthetic Training Export
          </button>
          {prepResult && (
            <div className="p-3 rounded-xl bg-teal-950/30 border border-teal-500/35 text-teal-100 space-y-1">
              <div className="font-semibold flex items-center gap-1"><CheckCircle2 className="w-4 h-4 text-teal-300" /> Prepared {prepResult.examples_count} examples (Fine-tuning: {String(prepResult.fine_tuning_started)})</div>
              <div className="font-mono text-[11px] break-all">Saved to: {prepResult.output_path}</div>
              <div>Categories: {prepResult.categories_covered.join(", ")}</div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
