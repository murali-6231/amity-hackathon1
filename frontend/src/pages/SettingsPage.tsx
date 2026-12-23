import React, { useCallback, useEffect, useState } from "react";
import { Cpu, Lock, RefreshCw, Save, ShieldCheck, Wrench } from "lucide-react";
import { api } from "../api";
import { DataTable } from "../components/DataTable";
import { WorkspaceBanners } from "../components/InnovationPrimitives";
import { MetricCard } from "../components/MetricCard";
import type { HealthInfo, SovereignAIStatus } from "../types";

interface Props {
  onHealthUpdated?: (h: HealthInfo) => void;
}

export const SettingsPage: React.FC<Props> = ({ onHealthUpdated }) => {
  const [health, setHealth] = useState<HealthInfo | null>(null);
  const [aiStatus, setAiStatus] = useState<SovereignAIStatus | null>(null);
  const [form, setForm] = useState<Record<string, unknown>>({});
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  const loadAll = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [h, cfg] = await Promise.all([api.getHealth(), api.getSettings()]);
      setHealth(h);
      setForm(cfg);
      onHealthUpdated?.(h);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load local settings.");
    } finally {
      setLoading(false);
    }
    api.getSovereignAIStatus().then(setAiStatus).catch(() => null);
  }, [onHealthUpdated]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const setField = (key: string, val: unknown) => {
    setForm((prev) => ({ ...prev, [key]: val }));
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setError(null);
    setSuccess(null);
    try {
      const patch = {
        active_investigator: String(form.active_investigator || "Lead Investigator (Local)"),
        ai_provider: String(form.ai_provider || "deterministic"),
        ollama_enabled: Boolean(form.ollama_enabled),
        ollama_base_url: String(form.ollama_base_url || "http://127.0.0.1:11434"),
        ollama_model: String(form.ollama_model || "qwen2.5:1.5b"),
        llamacpp_base_url: String(form.llamacpp_base_url || "http://127.0.0.1:8080"),
        llamacpp_model: String(form.llamacpp_model || "qwen2.5-3b-instruct-q4_k_m.gguf"),
        max_upload_mb: Number(form.max_upload_mb || 500),
        extraction_timeout_seconds: Number(form.extraction_timeout_seconds || 60),
        archive_max_files: Number(form.archive_max_files || 800),
        video_max_frames_sample: Number(form.video_max_frames_sample || 4),
        privacy_lock_offline: Boolean(form.privacy_lock_offline ?? true),
        cross_case_learning_enabled: Boolean(form.cross_case_learning_enabled ?? true),
      };
      await api.updateSettings(patch);
      setSuccess("Saved local runtime preferences. External APIs remain blocked and automatic model fine-tuning remains disabled.");
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save settings.");
    } finally {
      setSaving(false);
    }
  };

  const hw = aiStatus?.hardware;
  const activeHealth = aiStatus?.providers.active_health;

  return (
    <div className="space-y-5">
      <div className="cw-panel p-5 flex flex-wrap items-start justify-between gap-4">
        <div className="space-y-1 max-w-2xl">
          <div className="text-[10px] font-semibold uppercase tracking-wider text-cyan-300">Platform Configuration</div>
          <h1 className="text-xl font-bold text-slate-100">Settings &amp; Local Sovereignty</h1>
          <p className="text-xs text-slate-400">
            Configure localhost-only AI providers, processing guardrails, and cross-case pattern abstraction. Unavailable models or tools are reported honestly — never silently downloaded or faked as ready.
          </p>
        </div>
        <button
          type="button"
          onClick={() => void loadAll()}
          className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg text-xs font-medium bg-[#162236] hover:bg-[#1e2f4b] border border-[#2d415f] text-slate-200"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />
          Refresh Status
        </button>
      </div>

      <WorkspaceBanners error={error} success={success} onDismissError={() => setError(null)} onDismissSuccess={() => setSuccess(null)} />

      <div className="p-3 rounded-xl bg-amber-950/25 border border-amber-500/35 text-xs text-amber-200">
        <b>Deployment Limitation (Single-Investigator Local Mode):</b> Interactive multi-user login UI is deferred for local workstation demonstrations. Keep CASEWEAVE bound strictly to loopback (<code className="text-amber-100">127.0.0.1</code>) and do not expose this service over a network without full authentication and authorisation controls.
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
        <MetricCard label="Bind Endpoint" value={health ? `${health.bind_host}:${health.bind_port}` : null} emptyLabel="Loading..." accent="cyan" icon={Lock} />
        <MetricCard label="Database Mode" value={health?.database_mode?.toUpperCase() || null} subtitle={health?.database_filename} accent={health?.database_mode === "staging" ? "amber" : "teal"} />
        <MetricCard
          label="Active AI Runtime"
          value={activeHealth?.available ? activeHealth.provider_id : "FALLBACK"}
          subtitle={activeHealth?.reason || "Checking runtime..."}
          accent={activeHealth?.available ? "teal" : "amber"}
          icon={Cpu}
        />
        <MetricCard label="Auto Qwen Fine-Tuning" value="DISABLED" subtitle="Offline sovereignty policy" accent="blue" icon={ShieldCheck} />
      </div>

      <form onSubmit={handleSave} className="grid grid-cols-1 lg:grid-cols-2 gap-4 text-xs">
        <div className="cw-panel p-5 space-y-3">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-300">Local AI Provider (Loopback Only)</h2>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label className="block text-slate-400 mb-1">Provider Mode</label>
              <select value={String(form.ai_provider || "deterministic")} onChange={(e) => setField("ai_provider", e.target.value)} className="w-full px-3 py-2 cw-input-dark">
                <option value="deterministic">Deterministic Local Engine (No LLM)</option>
                <option value="ollama">Local Ollama (127.0.0.1:11434)</option>
                <option value="llamacpp">Local llama.cpp Server (127.0.0.1:8080)</option>
              </select>
            </div>
            <div>
              <label className="block text-slate-400 mb-1">Active Investigator</label>
              <input value={String(form.active_investigator || "")} onChange={(e) => setField("active_investigator", e.target.value)} className="w-full px-3 py-2 cw-input-dark" />
            </div>
            <div>
              <label className="block text-slate-400 mb-1">Ollama Base URL</label>
              <input value={String(form.ollama_base_url || "")} onChange={(e) => setField("ollama_base_url", e.target.value)} className="w-full px-3 py-2 cw-input-dark font-mono" />
            </div>
            <div>
              <label className="block text-slate-400 mb-1">Ollama Model</label>
              <input value={String(form.ollama_model || "")} onChange={(e) => setField("ollama_model", e.target.value)} className="w-full px-3 py-2 cw-input-dark font-mono" />
            </div>
          </div>

          <div className="space-y-2 pt-2 border-t border-[#1f2f47]">
            <label className="flex items-center gap-2 text-slate-200 cursor-pointer">
              <input type="checkbox" checked={Boolean(form.ollama_enabled)} onChange={(e) => setField("ollama_enabled", e.target.checked)} />
              Enable Local Ollama integration (falls back deterministically when unreachable)
            </label>
            <label className="flex items-center gap-2 text-slate-200 cursor-pointer">
              <input type="checkbox" checked={Boolean(form.privacy_lock_offline ?? true)} onChange={(e) => setField("privacy_lock_offline", e.target.checked)} />
              Strict Offline Sovereignty Lock (block all external network endpoints)
            </label>
            <label className="flex items-center gap-2 text-slate-200 cursor-pointer">
              <input type="checkbox" checked={Boolean(form.cross_case_learning_enabled ?? true)} onChange={(e) => setField("cross_case_learning_enabled", e.target.checked)} />
              Allow scrubbed structural cross-case pattern transfer (case PII/facts stay strictly isolated)
            </label>
          </div>
        </div>

        <div className="cw-panel p-5 space-y-3">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-300">Extraction &amp; Safety Limits</h2>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-slate-400 mb-1">Max Upload (MB)</label>
              <input type="number" min={1} max={2048} value={Number(form.max_upload_mb ?? 500)} onChange={(e) => setField("max_upload_mb", Number(e.target.value))} className="w-full px-3 py-2 cw-input-dark font-mono" />
            </div>
            <div>
              <label className="block text-slate-400 mb-1">Extraction Timeout (s)</label>
              <input type="number" min={5} max={600} value={Number(form.extraction_timeout_seconds ?? 60)} onChange={(e) => setField("extraction_timeout_seconds", Number(e.target.value))} className="w-full px-3 py-2 cw-input-dark font-mono" />
            </div>
            <div>
              <label className="block text-slate-400 mb-1">Archive Max Files</label>
              <input type="number" min={10} max={5000} value={Number(form.archive_max_files ?? 800)} onChange={(e) => setField("archive_max_files", Number(e.target.value))} className="w-full px-3 py-2 cw-input-dark font-mono" />
            </div>
            <div>
              <label className="block text-slate-400 mb-1">Video Sample Frames</label>
              <input type="number" min={1} max={12} value={Number(form.video_max_frames_sample ?? 4)} onChange={(e) => setField("video_max_frames_sample", Number(e.target.value))} className="w-full px-3 py-2 cw-input-dark font-mono" />
            </div>
          </div>

          {hw && (
            <div className="p-3 rounded-xl bg-[#090f1a] border border-[#1f2f47] text-[11px] text-slate-300 space-y-1">
              <div className="font-semibold text-slate-200">Host Hardware Telemetry</div>
              <div className="font-mono text-slate-400">
                {hw.os_name} ({hw.architecture}) · {hw.cpu_cores_logical} logical cores · RAM {hw.ram_available_gb}/{hw.ram_total_gb} GB free
              </div>
              <div className="font-mono text-slate-400">
                Disk {hw.disk_free_gb}/{hw.disk_total_gb} GB free · VRAM max {hw.vram_max_gb} GB
              </div>
            </div>
          )}

          <div className="pt-2 flex justify-end">
            <button
              type="submit"
              disabled={saving || loading}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg text-xs font-semibold bg-cyan-600 hover:bg-cyan-500 text-white disabled:opacity-50"
            >
              <Save className="w-3.5 h-3.5" />
              {saving ? "Saving..." : "Save Settings"}
            </button>
          </div>
        </div>
      </form>

      <div className="cw-panel p-5 space-y-3">
        <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-slate-300">
          <Wrench className="w-3.5 h-3.5 text-cyan-400" />
          Local Forensic Tools &amp; Model Readiness (Honest Live Check)
        </div>
        <DataTable
          dense
          rows={Object.entries(health?.optional_tools || {}).map(([name, info]) => ({ name, ...info }))}
          rowKey={(r) => r.name}
          loading={loading}
          emptyTitle="No tool checks returned"
          emptyMessage="Backend /api/health reports local OCR, FFmpeg, FFprobe, and Whisper readiness here."
          columns={[
            { key: "name", header: "Tool", render: (r) => <span className="font-mono text-cyan-300">{r.name}</span> },
            { key: "purpose", header: "Purpose", render: (r) => <span className="text-slate-300">{r.purpose}</span> },
            { key: "engine", header: "Active Engine", render: (r) => <span className="font-mono text-[11px] text-slate-400">{r.engine || "—"}</span> },
            {
              key: "status",
              header: "Status",
              render: (r) =>
                r.available ? (
                  <span className="inline-flex items-center px-2.5 py-0.5 text-[11px] font-medium rounded-full border bg-teal-500/15 text-teal-200 border-teal-500/35">Ready</span>
                ) : r.library_installed ? (
                  <span className="inline-flex items-center px-2.5 py-0.5 text-[11px] font-medium rounded-full border bg-amber-500/15 text-amber-200 border-amber-500/35">Weights pending</span>
                ) : (
                  <span className="inline-flex items-center px-2.5 py-0.5 text-[11px] font-medium rounded-full border bg-slate-700/50 text-slate-300 border-slate-500/40">Optional (Not installed)</span>
                ),
            },
          ]}
        />
      </div>
    </div>
  );
};
