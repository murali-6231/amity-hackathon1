import React from "react";
import { AlertTriangle, ArrowRight, FileCheck2, FilePlus2, FlaskConical, Link2, Play, Sparkles } from "lucide-react";
import { InfoTip } from "../components/InfoTip";
import { Approach3OverviewCard, INNOVATION_WORKSPACE_LINKS } from "../components/InnovationPrimitives";
import { LearningPerformancePanel } from "../components/LearningPerformancePanel";
import { StatusPill } from "../components/StatusPill";
import type { CaseRecord, CaseSummary, SectionId } from "../types";

interface Props {
  activeCase: CaseRecord;
  summary: CaseSummary | null;
  analyzing: boolean;
  onAnalyze: () => Promise<void>;
  onNavigate: (sec: SectionId) => void;
  onOpenEvidence: (eid: string) => void;
  onGenerateReport: () => Promise<void>;
}

export const OverviewPage: React.FC<Props> = ({
  activeCase,
  summary,
  analyzing,
  onAnalyze,
  onNavigate,
  onOpenEvidence,
  onGenerateReport,
}) => {
  const counts = summary?.counts;
  const hasPending = (counts?.files_pending ?? 0) > 0;
  const isEmpty = (counts?.files_total ?? 0) === 0;

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="bg-[#101929] rounded-2xl border border-[#1f2f47] p-6 flex flex-wrap items-start justify-between gap-4">
        <div className="space-y-1 max-w-2xl">
          <div className="flex items-center gap-2 flex-wrap">
            <span className="font-mono text-xs px-2.5 py-0.5 rounded-full bg-cyan-500/15 text-cyan-200 border border-cyan-500/35">
              {activeCase.case_id}
            </span>
            {activeCase.case_reference && (
              <span className="text-xs text-slate-400">Ref: {activeCase.case_reference}</span>
            )}
            {activeCase.is_demo && (
              <span className="text-[11px] font-semibold px-2.5 py-0.5 rounded-full bg-amber-500/15 text-amber-200 border border-amber-500/35">
                SYNTHETIC DEMO DATA
              </span>
            )}
          </div>
          <h1 className="text-2xl font-bold text-slate-100">{activeCase.title}</h1>
          <p className="text-sm text-slate-400">
            {activeCase.description || "Upload digital evidence files to reconstruct timelines, extract identifiers, and spot inconsistencies."}
          </p>
          {summary?.time_span.earliest && (
            <p
              className="text-xs text-slate-400 pt-1"
              title={`Raw source bounds: ${summary.time_span.earliest_original || summary.time_span.earliest} → ${summary.time_span.latest_original || summary.time_span.latest}`}
            >
              Recorded activity window:{" "}
              <b className="text-slate-200">{summary.time_span.earliest}</b>
              {summary.time_span.earliest_tz === "UNKNOWN" ? " (TZ:UNKNOWN)" : ""}{" "}
              to{" "}
              <b className="text-slate-200">{summary.time_span.latest}</b>
              {summary.time_span.latest_tz === "UNKNOWN" ? " (TZ:UNKNOWN)" : ""}
            </p>
          )}
        </div>

        <div className="flex flex-wrap gap-2.5">
          {hasPending && (
            <button
              onClick={onAnalyze}
              disabled={analyzing}
              className="inline-flex items-center gap-2 px-4 py-2.5 rounded-xl text-sm font-semibold bg-teal-600 hover:bg-teal-500 text-white disabled:opacity-50"
            >
              <Play className="w-4 h-4" />
              {analyzing ? "Analysing..." : `Analyse ${counts?.files_pending} Uploaded File(s)`}
            </button>
          )}
          <button
            onClick={() => onNavigate("evidence")}
            className="inline-flex items-center gap-2 px-4 py-2.5 rounded-xl text-sm font-semibold bg-cyan-600 hover:bg-cyan-500 text-white"
          >
            <FilePlus2 className="w-4 h-4" />
            Upload Evidence
          </button>
          {!isEmpty && (
            <button
              onClick={onGenerateReport}
              className="inline-flex items-center gap-2 px-4 py-2.5 rounded-xl text-sm font-semibold bg-[#162236] hover:bg-[#1e2f4b] border border-[#2d415f] text-slate-100"
            >
              <FileCheck2 className="w-4 h-4" />
              Generate Investigation Report
            </button>
          )}
        </div>
      </div>

      {/* Approach 3 — Investigator Intelligence Overview Card */}
      <Approach3OverviewCard activeCaseId={activeCase.case_id} onNavigate={onNavigate} />

      {/* CASEWEAVE Intelligence Dashboard Summary (Real Persisted Task Telemetry) */}
      <LearningPerformancePanel activeCaseId={activeCase.case_id} onNavigate={onNavigate} />

      {/* Guided Empty State or Summary Cards */}
      {isEmpty ? (
        <div className="bg-[#101929] rounded-2xl border-2 border-dashed border-[#2d415f] p-10 text-center space-y-3">
          <Sparkles className="w-10 h-10 text-cyan-400 mx-auto" />
          <h2 className="text-lg font-semibold text-slate-100">Ready for Your Evidence Files</h2>
          <p className="text-sm text-slate-400 max-w-lg mx-auto">
            This case has no uploaded files yet. Add chat exports, call records, GPS logs, photos, PDFs, Office documents, emails, archives, or unknown files to begin.
          </p>
          <button
            onClick={() => onNavigate("evidence")}
            className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl text-sm font-semibold bg-cyan-600 hover:bg-cyan-500 text-white"
          >
            Go to Evidence Vault
            <ArrowRight className="w-4 h-4" />
          </button>
        </div>
      ) : (
        <>
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
            <button
              onClick={() => onNavigate("evidence")}
              className="bg-[#101929] rounded-xl border border-[#1f2f47] p-4 text-left hover:border-cyan-500/50 transition"
            >
              <div className="text-xs text-slate-400 font-medium">Evidence Files</div>
              <div className="text-2xl font-bold font-mono text-slate-100 mt-1">{counts?.files_total ?? 0}</div>
              <div className="text-xs text-slate-400 mt-1">
                {counts?.files_analysed ?? 0} full · {counts?.files_partial ?? 0} partial
                {(counts?.files_attention ?? 0) > 0 ? ` · ${counts?.files_attention} limited` : ""}
              </div>
            </button>

            <button
              onClick={() => onNavigate("timeline")}
              className="bg-[#101929] rounded-xl border border-[#1f2f47] p-4 text-left hover:border-cyan-500/50 transition"
            >
              <div className="text-xs text-slate-400 font-medium">Timeline Events</div>
              <div className="text-2xl font-bold font-mono text-cyan-300 mt-1">{counts?.events_total ?? 0}</div>
              <div className="text-xs text-slate-400 mt-1">Arranged chronologically</div>
            </button>

            <button
              onClick={() => onNavigate("connections")}
              className="bg-[#101929] rounded-xl border border-[#1f2f47] p-4 text-left hover:border-cyan-500/50 transition"
            >
              <div className="text-xs text-slate-400 font-medium">
                People, Entities &amp; Links
                <InfoTip text="Distinct people, phone numbers, vehicles, devices, and locations found and connected across your files." />
              </div>
              <div className="text-2xl font-bold font-mono text-blue-300 mt-1">{counts?.entities_total ?? 0}</div>
              <div className="text-xs text-slate-400 mt-1">{counts?.connections_total ?? 0} connections mapped</div>
            </button>

            <button
              onClick={() => onNavigate("anomalies")}
              className="bg-[#101929] rounded-xl border border-[#1f2f47] p-4 text-left hover:border-amber-500/50 transition"
            >
              <div className="text-xs text-slate-400 font-medium">Anomalies &amp; Findings</div>
              <div className="text-2xl font-bold font-mono text-amber-300 mt-1">{counts?.anomalies_total ?? 0}</div>
              <div className="text-xs text-slate-400 mt-1">
                {counts?.high_priority_anomalies ?? 0} high priority · {counts?.needs_review ?? 0} awaiting review
              </div>
            </button>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
            {/* Cross-Evidence Highlights */}
            <div className="bg-[#101929] rounded-2xl border border-[#1f2f47] p-5 space-y-3">
              <div className="flex items-center justify-between">
                <h2 className="text-sm font-semibold text-slate-100 flex items-center gap-2">
                  <Link2 className="w-4 h-4 text-cyan-400" />
                  Items Appearing Across Multiple Files
                </h2>
                <button onClick={() => onNavigate("entities")} className="text-xs text-cyan-300 hover:underline">
                  View all
                </button>
              </div>
              {summary?.cross_evidence_highlights.length ? (
                <div className="space-y-2">
                  {summary.cross_evidence_highlights.map((item) => (
                    <div key={item.entity_id} className="p-3 rounded-xl bg-[#0c1320] border border-[#1f2f47] flex items-center justify-between gap-2">
                      <div>
                        <span className="text-[10px] uppercase font-semibold text-cyan-300 mr-2">{item.entity_type}</span>
                        <span className="text-sm font-semibold text-slate-100">{item.label}</span>
                        <div className="text-xs text-slate-400 mt-0.5">
                          Found in {item.file_count} separate files ({item.mention_count} total mentions)
                        </div>
                      </div>
                      <div className="flex flex-wrap gap-1 justify-end">
                        {item.evidence_ids.slice(0, 3).map((eid) => (
                          <button
                            key={eid}
                            onClick={() => onOpenEvidence(eid)}
                            className="font-mono text-[11px] px-2 py-0.5 rounded bg-[#090f1a] border border-[#2d415f] hover:border-cyan-500/50 text-cyan-200"
                          >
                            {eid}
                          </button>
                        ))}
                      </div>
                    </div>
                  ))}
                </div>
              ) : (
                <p className="text-xs text-slate-500 py-4">
                  Upload and analyse multiple related files to automatically surface shared identifiers across them.
                </p>
              )}
            </div>

            {/* Key Findings */}
            <div className="bg-[#101929] rounded-2xl border border-[#1f2f47] p-5 space-y-3">
              <div className="flex items-center justify-between">
                <h2 className="text-sm font-semibold text-slate-100 flex items-center gap-2">
                  <AlertTriangle className="w-4 h-4 text-amber-400" />
                  Key Automated Findings (Review Needed)
                </h2>
                <button onClick={() => onNavigate("anomalies")} className="text-xs text-cyan-300 hover:underline">
                  Review all
                </button>
              </div>
              {summary?.top_findings.length ? (
                <div className="space-y-2">
                  {summary.top_findings.map((f) => (
                    <div key={f.finding_id} className="p-3 rounded-xl bg-amber-950/20 border border-amber-500/30 space-y-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <StatusPill status={f.severity} />
                        {f.verification_status && <StatusPill status={f.verification_status} />}
                        <span className="text-xs font-semibold text-slate-100">{f.title}</span>
                      </div>
                      <p className="text-xs text-slate-300 line-clamp-2">{f.description}</p>
                    </div>
                  ))}
                </div>
              ) : (
                <p className="text-xs text-slate-500 py-4">No high or medium priority anomalies flagged right now.</p>
              )}
            </div>
          </div>

          {/* Adversarial & Crash Test Workspaces */}
          <div className="bg-[#101929] rounded-2xl border border-[#1f2f47] p-5 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-sm font-semibold text-slate-100 flex items-center gap-2">
                <FlaskConical className="w-4 h-4 text-violet-400" />
                Adversarial Lab &amp; Crash Test Workspaces
              </h2>
              <span className="text-[11px] text-slate-400">Stress-test findings without modifying original evidence</span>
            </div>
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
              {INNOVATION_WORKSPACE_LINKS.map((item) => {
                const Icon = item.icon;
                return (
                  <button
                    key={item.id}
                    type="button"
                    onClick={() => onNavigate(item.id)}
                    className="p-3.5 rounded-xl border border-[#1f2f47] bg-[#0c1320] hover:bg-[#162236] hover:border-cyan-500/40 text-left transition flex items-start gap-3"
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
        </>
      )}
    </div>
  );
};
