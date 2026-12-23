import React, { useEffect, useState } from "react";
import { CheckCircle2, Info, Lock, X } from "lucide-react";
import { api } from "../api";
import type { AuditLogEntry, HealthInfo } from "../types";

interface Props {
  open: boolean;
  caseId?: string | null;
  onClose: () => void;
}

export const SystemToolsDrawer: React.FC<Props> = ({ open, caseId, onClose }) => {
  const [health, setHealth] = useState<HealthInfo | null>(null);
  const [logs, setLogs] = useState<AuditLogEntry[]>([]);

  useEffect(() => {
    if (!open) return;
    api.getHealth().then(setHealth).catch(() => null);
    api.listAuditLogs(caseId || undefined).then(setLogs).catch(() => setLogs([]));
  }, [open, caseId]);

  if (!open) return null;

  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-black/60 backdrop-blur-xs">
      <div className="w-full max-w-lg h-full bg-[#101929] border-l border-[#2d415f] shadow-2xl flex flex-col text-slate-200">
        <div className="px-6 py-4 border-b border-[#1f2f47] flex items-center justify-between bg-[#0c1320]">
          <div className="font-semibold text-slate-100 text-sm">System Status, Privacy &amp; Activity Logs</div>
          <button onClick={onClose} className="p-1 rounded hover:bg-[#1f2f47] text-slate-400 hover:text-slate-100">
            <X className="w-5 h-5" />
          </button>
        </div>

        <div className="flex-1 overflow-y-auto p-6 space-y-5 text-xs">
          <div className="p-3.5 rounded-xl bg-teal-500/10 border border-teal-500/30 text-teal-100 flex gap-2.5">
            <Lock className="w-4 h-4 text-teal-300 shrink-0 mt-0.5" />
            <div>
              <div className="font-semibold">100% Local &amp; Offline-Capable</div>
              <p className="mt-0.5 text-teal-200/85">
                Files remain strictly on this computer (<code className="font-mono">127.0.0.1:8001</code>). No external cloud or AI APIs are used.
              </p>
            </div>
          </div>

          {health && (
            <div className="p-3.5 rounded-xl border border-[#1f2f47] bg-[#0c1320] space-y-1.5">
              <div className="font-semibold text-slate-100">Local AI Runtime &amp; Model Status</div>
              <div className="text-slate-300">
                Active Mode: <b className="text-cyan-300 font-mono">{health.ai_provider || "deterministic"}</b>
                {health.ollama && (
                  <span className="ml-2 text-slate-400">
                    ({health.ollama.available ? `Connected: ${(health.ollama.models || []).join(", ") || "ready"}` : health.ollama.reason})
                  </span>
                )}
              </div>
              {health.database_mode === "staging" && (
                <div className="text-amber-300 font-mono text-[11px]">
                  STAGING DB: {health.database_filename || "staging"}
                </div>
              )}
            </div>
          )}

          {health?.optional_tools && (
            <div className="space-y-2">
              <div className="font-semibold text-slate-300 uppercase tracking-wider text-[10px]">Local Multimodal &amp; OCR Tools Status</div>
              {Object.entries(health.optional_tools).map(([name, info]) => (
                <div key={name} className="p-3 rounded-xl border border-[#1f2f47] bg-[#0c1320] flex items-start justify-between gap-3">
                  <div>
                    <div className="font-semibold text-slate-200 font-mono">{name}</div>
                    <div className="text-slate-400 mt-0.5">{info.purpose}</div>
                    {info.engine && <div className="text-[11px] text-teal-300 mt-0.5">Active engine: {info.engine}</div>}
                    {info.library_installed && !info.model_weights_ready && (
                      <div className="text-[11px] text-amber-300 mt-0.5">Runtime installed; awaiting local Whisper model weights</div>
                    )}
                  </div>
                  {info.available ? (
                    <span className="inline-flex items-center gap-1 text-teal-300 font-medium shrink-0">
                      <CheckCircle2 className="w-3.5 h-3.5" /> Ready
                    </span>
                  ) : (
                    <span className="inline-flex items-center gap-1 text-slate-400 shrink-0">
                      <Info className="w-3.5 h-3.5" /> {info.library_installed ? "Weights Pending" : "Optional"}
                    </span>
                  )}
                </div>
              ))}
            </div>
          )}

          <div className="space-y-2">
            <div className="font-semibold text-slate-300 uppercase tracking-wider text-[10px]">Recent Custody &amp; Analysis Audit Trail</div>
            <div className="border border-[#1f2f47] bg-[#090f1a] rounded-xl divide-y divide-[#1a273d] max-h-80 overflow-y-auto">
              {logs.map((l) => (
                <div key={l.log_id} className="p-2.5 flex items-center justify-between gap-2">
                  <div className="min-w-0">
                    <span className="font-semibold font-mono text-[11px] text-cyan-300">{l.action}</span>
                    <span className="text-slate-400 ml-2 font-mono text-[10px]">{l.evidence_id || l.case_id || ""}</span>
                  </div>
                  <span className="text-slate-500 font-mono text-[10px] shrink-0">
                    {l.created_at ? new Date(l.created_at).toLocaleTimeString() : ""}
                  </span>
                </div>
              ))}
              {logs.length === 0 && <div className="p-4 text-center text-slate-500">No activity recorded yet.</div>}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};
