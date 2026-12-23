import React, { useEffect, useState } from "react";
import { ArrowRight, Download, FileCheck2, FileJson, FilePlus2, RefreshCw, ShieldCheck } from "lucide-react";
import { api } from "../api";
import { INNOVATION_WORKSPACE_LINKS, WorkspaceBanners } from "../components/InnovationPrimitives";
import { formatBytes } from "../components/StatusPill";
import type { CaseRecord, ReportMeta, SectionId } from "../types";

interface Props {
  activeCase: CaseRecord;
  initialNotice?: string | null;
  onClearNotice?: () => void;
  onNavigate?: (sec: SectionId) => void;
}

export const ReportsPage: React.FC<Props> = ({ activeCase, initialNotice, onClearNotice, onNavigate }) => {
  const [reports, setReports] = useState<ReportMeta[]>([]);
  const [latestValidated, setLatestValidated] = useState<Record<string, { page_count?: number; content_sha256?: string }>>({});
  const [loading, setLoading] = useState(true);
  const [generatingFmt, setGeneratingFmt] = useState<"pdf" | "json" | "both" | null>(null);
  const [downloadingName, setDownloadingName] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(initialNotice || null);

  const load = async () => {
    setLoading(true);
    try {
      setReports(await api.listReports(activeCase.case_id));
    } catch (err) {
      setReports([]);
      setError(err instanceof Error ? err.message : "Failed to load report list.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    setError(null);
    setSuccess(initialNotice || null);
    if (initialNotice && onClearNotice) onClearNotice();
    load();
  }, [activeCase.case_id]);

  const handleGenerate = async (fmt: "pdf" | "json" | "both") => {
    setGeneratingFmt(fmt);
    setError(null);
    setSuccess(null);
    try {
      const res = await api.generateReport(activeCase.case_id, fmt);
      if (!res.validated) {
        throw new Error(`Report generation returned unvalidated output for ${res.filename}.`);
      }
      setLatestValidated((prev) => ({
        ...prev,
        [res.filename]: { page_count: res.page_count, content_sha256: res.content_sha256 },
        ...(res.json_filename ? { [res.json_filename]: { content_sha256: res.content_sha256 } } : {}),
      }));
      setSuccess(
        fmt === "both"
          ? `Validated PDF (${res.filename}, ${res.page_count || "?"} pages) and JSON (${res.json_filename || "export"}).`
          : fmt === "pdf"
            ? `Validated PDF report: ${res.filename} (${res.page_count || "?"} pages, ${formatBytes(res.size_bytes)}).`
            : `Validated JSON export: ${res.filename} (${formatBytes(res.size_bytes)}).`
      );
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : `Failed to generate ${fmt.toUpperCase()} report.`);
    } finally {
      setGeneratingFmt(null);
    }
  };

  const handleDownload = async (r: ReportMeta) => {
    setDownloadingName(r.filename);
    setError(null);
    try {
      const dl = await api.downloadReportBlob(r.download_url, r.filename);
      setSuccess(`Downloaded ${r.filename} (${formatBytes(dl.size)}).`);
    } catch (err) {
      setError(err instanceof Error ? err.message : `Failed to download ${r.filename}.`);
    } finally {
      setDownloadingName(null);
    }
  };

  return (
    <div className="space-y-5">
      <div className="bg-[#101929] rounded-2xl border border-[#1f2f47] p-6 flex flex-wrap items-center justify-between gap-4">
        <div className="max-w-xl space-y-1">
          <h1 className="text-xl font-bold text-slate-100">Investigation Reports &amp; Exports</h1>
          <p className="text-xs text-slate-400">
            Generate validated PDF and structured JSON dossiers for <b className="text-slate-200">{activeCase.case_id}</b> containing evidence inventory, SHA-256 digests, timeline, connections, automated anomalies, contradictions, hypotheses, challenges, simulations, AI interpretation reviews, and investigator audit trails.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            onClick={() => handleGenerate("pdf")}
            disabled={generatingFmt !== null}
            className="inline-flex items-center gap-1.5 px-4 py-2.5 rounded-xl text-xs font-semibold bg-[#162236] hover:bg-[#1e2f4b] border border-[#2d415f] text-slate-100 disabled:opacity-50"
          >
            <FilePlus2 className="w-4 h-4" />
            {generatingFmt === "pdf" ? "Generating PDF..." : "Generate PDF"}
          </button>
          <button
            type="button"
            onClick={() => handleGenerate("json")}
            disabled={generatingFmt !== null}
            className="inline-flex items-center gap-1.5 px-4 py-2.5 rounded-xl text-xs font-semibold bg-[#090f1a] hover:bg-[#162236] text-slate-200 border border-[#2d415f] disabled:opacity-50"
          >
            <FileJson className="w-4 h-4" />
            {generatingFmt === "json" ? "Generating JSON..." : "Generate JSON"}
          </button>
          <button
            type="button"
            onClick={() => handleGenerate("both")}
            disabled={generatingFmt !== null}
            className="inline-flex items-center gap-1.5 px-4 py-2.5 rounded-xl text-xs font-semibold bg-cyan-600 hover:bg-cyan-500 text-white disabled:opacity-50"
          >
            <FileCheck2 className="w-4 h-4" />
            {generatingFmt === "both" ? "Generating Both..." : "Generate PDF + JSON"}
          </button>
          <button
            type="button"
            onClick={load}
            disabled={loading}
            className="inline-flex items-center gap-1.5 px-3 py-2.5 rounded-xl text-xs font-medium border border-[#2d415f] bg-[#162236] hover:bg-[#1e2f4b] text-slate-200 disabled:opacity-50"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />
            Refresh
          </button>
        </div>
      </div>

      <WorkspaceBanners error={error} success={success} onDismissError={() => setError(null)} onDismissSuccess={() => setSuccess(null)} />

      <div className="p-4 rounded-xl bg-amber-950/25 border border-amber-500/35 text-xs text-amber-200">
        <b>Classification Notice:</b> Every generated report verifies file readability before confirming success and strictly separates automated findings, AI interpretations, unverified hypotheses, and non-evidentiary simulations from investigator-approved conclusions.
      </div>

      <div className="bg-[#101929] rounded-2xl border border-[#1f2f47] divide-y divide-[#1a273d]">
        {reports.map((r) => {
          const isJson = r.format === "json" || r.filename.toLowerCase().endsWith(".json");
          const meta = latestValidated[r.filename];
          return (
            <div key={r.filename} className="p-4 flex flex-wrap items-center justify-between gap-3">
              <div className="flex items-center gap-3 min-w-0">
                {isJson ? <FileJson className="w-5 h-5 text-cyan-400 shrink-0" /> : <FileCheck2 className="w-5 h-5 text-teal-400 shrink-0" />}
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-mono text-xs font-semibold text-slate-100 break-all">{r.filename}</span>
                    {meta && (
                      <span className="inline-flex items-center gap-1 text-[10px] font-semibold px-2 py-0.5 rounded-full bg-teal-500/15 text-teal-200 border border-teal-500/35">
                        <ShieldCheck className="w-3 h-3" />
                        Validated{meta.page_count ? ` · ${meta.page_count}p` : ""}
                      </span>
                    )}
                  </div>
                  <div className="text-xs text-slate-400">
                    {isJson ? "JSON" : "PDF"} · {formatBytes(r.size_bytes)} · Created {new Date(r.created_at).toLocaleString()}
                    {meta?.content_sha256 && (
                      <span className="ml-2 font-mono text-[10px]">Digest: {meta.content_sha256.slice(0, 12)}…</span>
                    )}
                  </div>
                </div>
              </div>
              <button
                type="button"
                disabled={downloadingName === r.filename}
                onClick={() => handleDownload(r)}
                className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl text-xs font-semibold bg-cyan-600 hover:bg-cyan-500 text-white disabled:opacity-50"
              >
                <Download className="w-4 h-4" />
                {downloadingName === r.filename ? "Downloading..." : isJson ? "Download JSON" : "Download PDF"}
              </button>
            </div>
          );
        })}
        {!loading && reports.length === 0 && (
          <div className="p-8 text-center text-sm text-slate-500">
            No reports generated yet for this case. Click <b>Generate PDF</b>, <b>Generate JSON</b>, or <b>Generate PDF + JSON</b> above.
          </div>
        )}
      </div>

      {onNavigate && (
        <div className="bg-[#101929] rounded-2xl border border-[#1f2f47] p-5 space-y-3">
          <div className="space-y-0.5">
            <h2 className="text-sm font-semibold text-slate-100">Adversarial &amp; Robustness Supplements</h2>
            <p className="text-xs text-slate-400">
              Review competing explanations, contradictions, missing evidence shadows, non-evidentiary simulations, and exportable Markdown/JSON robustness reports.
            </p>
          </div>
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-2.5">
            {INNOVATION_WORKSPACE_LINKS.map((item) => {
              const Icon = item.icon;
              return (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => onNavigate(item.id)}
                  className="p-3 rounded-xl border border-[#1f2f47] bg-[#0c1320] hover:bg-[#162236] hover:border-cyan-500/40 text-left transition flex items-start gap-2.5"
                >
                  <Icon className="w-4 h-4 text-cyan-400 shrink-0 mt-0.5" />
                  <div className="min-w-0">
                    <div className="text-xs font-semibold text-slate-100 flex items-center gap-1">
                      {item.label}
                      <ArrowRight className="w-3 h-3 text-slate-400" />
                    </div>
                    <div className="text-[11px] text-slate-400 mt-0.5">{item.description}</div>
                  </div>
                </button>
              );
            })}
          </div>
        </div>
      )}
    </div>
  );
};
