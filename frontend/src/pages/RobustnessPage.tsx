import React, { useCallback, useEffect, useState } from "react";
import { BarChart3, Download, Info, ScrollText } from "lucide-react";
import { api } from "../api";
import {
  EmptyCard,
  EpistemicBadge,
  EvidenceChipList,
  LoadingCard,
  WorkspaceAIInsightPanel,
  WorkspaceBanners,
  WorkspaceHeader,
} from "../components/InnovationPrimitives";
import type { CaseRecord, V1AuditResponse, V1RobustnessReport } from "../types";

interface Props {
  activeCase: CaseRecord;
  onOpenEvidence: (eid: string) => void;
}

export const RobustnessPage: React.FC<Props> = ({ activeCase, onOpenEvidence }) => {
  const [report, setReport] = useState<V1RobustnessReport | null>(null);
  const [audit, setAudit] = useState<V1AuditResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [exportingMd, setExportingMd] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [rpt, aud] = await Promise.all([
        api.getV1RobustnessReport(activeCase.case_id),
        api.getV1Audit(activeCase.case_id),
      ]);
      setReport(rpt);
      setAudit(aud);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load robustness report.");
    } finally {
      setLoading(false);
    }
  }, [activeCase.case_id]);

  useEffect(() => {
    setSuccess(null);
    load();
  }, [load]);

  const triggerDownload = (content: string, filename: string, mime: string) => {
    const blob = new Blob([content], { type: mime });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    a.click();
    URL.revokeObjectURL(url);
  };

  const handleExportMarkdown = async () => {
    setExportingMd(true);
    setError(null);
    try {
      const md = await api.getV1RobustnessReportMarkdown(activeCase.case_id);
      triggerDownload(md, `robustness-${activeCase.case_id}.md`, "text/markdown;charset=utf-8");
      setSuccess(`Exported Markdown robustness report for ${activeCase.case_id}.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to export Markdown report.");
    } finally {
      setExportingMd(false);
    }
  };

  const handleExportJson = () => {
    if (!report) return;
    triggerDownload(JSON.stringify(report, null, 2), `robustness-${activeCase.case_id}.json`, "application/json;charset=utf-8");
    setSuccess(`Exported JSON robustness report for ${activeCase.case_id}.`);
  };

  return (
    <div className="space-y-5">
      <WorkspaceHeader
        activeCase={activeCase}
        title="Robustness Report & Dependency Evaluation"
        subtitle="Structural corroboration coverage and leave-one-out source sensitivity without synthetic universal truth scores."
        onRefresh={load}
        loading={loading}
        rightSlot={
          report && (
            <div className="flex flex-wrap gap-2">
              <button type="button" disabled={exportingMd} onClick={handleExportMarkdown} className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg text-xs font-semibold bg-cyan-600 hover:bg-cyan-500 text-white disabled:opacity-50">
                <Download className="w-3.5 h-3.5" />
                {exportingMd ? "Exporting..." : "Export Markdown"}
              </button>
              <button type="button" onClick={handleExportJson} className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg text-xs font-medium border border-[#2d415f] bg-[#162236] hover:bg-[#1e2f4b] text-slate-200">
                <Download className="w-3.5 h-3.5" />
                Export JSON
              </button>
            </div>
          )
        }
      />

      <WorkspaceBanners error={error} success={success} onDismissError={() => setError(null)} onDismissSuccess={() => setSuccess(null)} />

      <WorkspaceAIInsightPanel caseId={activeCase.case_id} workspace="robustness" title="Robustness Report — Local AI Dependency Synthesis" onOpenEvidence={onOpenEvidence} />

      {loading && !report ? (
        <LoadingCard message="Computing leave-one-out sensitivity metrics..." />
      ) : !report ? (
        <EmptyCard title="Robustness Report Unavailable" detail="Could not compute robustness metrics for this case." />
      ) : (
        <>
          <div className="p-3.5 rounded-xl bg-amber-950/25 border border-amber-500/35 text-xs text-amber-200 flex items-start gap-2">
            <Info className="w-4 h-4 shrink-0 mt-0.5 text-amber-300" />
            <span>
              <b>hasUniversalTruthScore = {String(report.hasUniversalTruthScore)}:</b> {report.universalTruthScoreNote}
            </span>
          </div>

          <div className="bg-[#101929] rounded-2xl border border-[#1f2f47] p-4 text-xs text-slate-300 space-y-1.5">
            <div><b className="text-slate-100">Formula:</b> <code className="text-cyan-300">{report.metricMethodology.formula}</code></div>
            <div><b className="text-slate-100">Assumptions:</b> {report.metricMethodology.assumptions.join(" | ")}</div>
            <div><b className="text-slate-100">Limitations:</b> {report.metricMethodology.limitations.join(" | ")}</div>
          </div>

          <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
            <div className="bg-[#101929] rounded-xl border border-[#1f2f47] p-4">
              <div className="text-xs text-slate-400">Corroborated Findings</div>
              <div className="text-2xl font-bold font-mono text-teal-300 mt-1">
                {report.summaryMetrics.independentlyCorroboratedFindingsCount} / {report.summaryMetrics.totalFindings}
              </div>
              {(report.summaryMetrics.zeroSourceFindingsCount ?? 0) > 0 && (
                <div className="text-[11px] text-slate-400 mt-1">
                  +{report.summaryMetrics.singleSourceFindingsCount} single-source, +{report.summaryMetrics.zeroSourceFindingsCount} case-level (0 direct files)
                </div>
              )}
            </div>
            <div className="bg-[#101929] rounded-xl border border-[#1f2f47] p-4">
              <div className="text-xs text-slate-400">Single-Source Dependencies</div>
              <div className="text-2xl font-bold font-mono text-amber-300 mt-1">{report.summaryMetrics.singleSourceFindingsCount}</div>
            </div>
            <div className="bg-[#101929] rounded-xl border border-[#1f2f47] p-4">
              <div className="text-xs text-slate-400">Corroboration Ratio (Structural)</div>
              <div className="text-2xl font-bold font-mono text-cyan-300 mt-1">{report.summaryMetrics.corroborationCoverageRatio}</div>
            </div>
            <div className="bg-[#101929] rounded-xl border border-[#1f2f47] p-4">
              <div className="text-xs text-slate-400">Unresolved Conflicts / Challenges</div>
              <div className="text-2xl font-bold font-mono text-slate-100 mt-1">
                {report.summaryMetrics.unresolvedContradictionsCount} / {report.summaryMetrics.openChallengesCount}
              </div>
            </div>
          </div>

          <div className="bg-[#101929] rounded-2xl border border-[#1f2f47] p-5 space-y-3">
            <div className="text-sm font-semibold text-slate-100 flex items-center gap-2">
              <BarChart3 className="w-4 h-4 text-cyan-400" />
              Leave-One-Out Source Sensitivity ({report.sourceSensitivity.length})
            </div>
            {report.sourceSensitivity.length === 0 ? (
              <p className="text-xs text-slate-500">No findings currently depend solely or partially on single evidence records.</p>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-xs text-left border-collapse">
                  <thead>
                    <tr className="border-b border-[#1f2f47] text-slate-400">
                      <th className="py-2 pr-3">Evidence</th>
                      <th className="py-2 px-3">Disappeared Findings</th>
                      <th className="py-2 px-3">Weakened Findings</th>
                      <th className="py-2 pl-3">Surviving</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#1a273d]">
                    {report.sourceSensitivity.map((s) => (
                      <tr key={s.evidenceId}>
                        <td className="py-2.5 pr-3 flex flex-wrap items-center gap-2">
                          <EvidenceChipList ids={[s.evidenceId]} onOpenEvidence={onOpenEvidence} />
                          <span className="font-medium text-slate-100">{s.title}</span>
                        </td>
                        <td className="py-2.5 px-3 font-mono font-semibold text-rose-300">{s.disappearedCount}</td>
                        <td className="py-2.5 px-3 font-mono font-semibold text-amber-300">{s.weakenedCount}</td>
                        <td className="py-2.5 pl-3 font-mono text-slate-300">{s.survivingCount}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            <div className="bg-[#101929] rounded-2xl border border-[#1f2f47] p-5 space-y-3">
              <div className="text-sm font-semibold text-slate-100">Single-Source Finding Dependencies ({report.singleSourceDependencies.length})</div>
              {report.singleSourceDependencies.length === 0 ? (
                <p className="text-xs text-slate-500">None identified.</p>
              ) : (
                <div className="space-y-2 max-h-64 overflow-y-auto text-xs">
                  {report.singleSourceDependencies.map((f) => (
                    <div key={f.findingId} className="p-2.5 rounded-xl bg-[#0c1320] border border-[#1f2f47] space-y-1">
                      <div className="font-medium text-slate-100">{f.findingId}: {f.statement}</div>
                      <EvidenceChipList ids={f.soleEvidenceIds} onOpenEvidence={onOpenEvidence} />
                    </div>
                  ))}
                </div>
              )}
              {(report.zeroSourceFindings?.length ?? 0) > 0 && (
                <div className="pt-2 border-t border-[#1f2f47] space-y-1.5 text-xs">
                  <div className="font-semibold text-slate-200">Case-Level / Zero-Source Findings ({report.zeroSourceFindings!.length})</div>
                  <p className="text-[11px] text-slate-400">These findings summarize cross-entity resolution checks rather than a single file citation:</p>
                  {report.zeroSourceFindings!.map((zf) => (
                    <div key={zf.findingId} className="p-2 rounded-lg bg-amber-950/25 border border-amber-500/35 text-amber-100">
                      <span className="font-mono text-[10px] mr-1.5">{zf.findingId}</span>
                      <span className="font-medium">{zf.statement}</span>
                    </div>
                  ))}
                </div>
              )}
            </div>

            <div className="bg-[#101929] rounded-2xl border border-[#1f2f47] p-5 space-y-3">
              <div className="text-sm font-semibold text-slate-100 flex items-center gap-2">
                <ScrollText className="w-4 h-4 text-teal-400" />
                Investigator Approved Decisions ({audit?.reviews.length ?? 0}) &amp; Audit ({audit?.auditLogs.length ?? 0})
              </div>
              {!audit || audit.reviews.length === 0 ? (
                <p className="text-xs text-slate-500">
                  No investigator review decisions recorded yet. Approve, reject, or resolve items in Hypothesis Arena, Devil&apos;s Advocate, or Contradiction Explorer to distinguish human conclusions from machine outputs.
                </p>
              ) : (
                <div className="space-y-2 max-h-64 overflow-y-auto text-xs">
                  {audit.reviews.slice(0, 15).map((r) => (
                    <div key={r.reviewId} className="p-2.5 rounded-xl bg-teal-950/20 border border-teal-500/30 space-y-1">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="font-semibold text-slate-100">{r.targetType} {r.targetId} → <code>{r.action}</code></span>
                        <EpistemicBadge value={r.epistemicClass} />
                      </div>
                      {(r.reason || r.comment) && <div className="text-slate-300">{r.reason || r.comment}</div>}
                      <div className="text-[11px] text-slate-400">{r.reviewer} · {r.createdAt}</div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        </>
      )}
    </div>
  );
};
