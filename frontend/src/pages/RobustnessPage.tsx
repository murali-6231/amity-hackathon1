import React, { useCallback, useEffect, useState } from "react";
import { Download } from "lucide-react";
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
import { Button, DataTableView, InlineAlert, Panel } from "../components/ui";
import { formatBadgeLabel, formatStructuredTimestamp } from "../formatters";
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
      setError(err instanceof Error ? err.message : "Failed to load robustness evaluation.");
    } finally {
      setLoading(false);
    }
  }, [activeCase.case_id]);

  useEffect(() => {
    setSuccess(null);
    void load();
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
      triggerDownload(
        md,
        `robustness-${activeCase.case_id}.md`,
        "text/markdown;charset=utf-8"
      );
      setSuccess(`Exported Markdown robustness summary for ${activeCase.case_id}.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to export Markdown summary.");
    } finally {
      setExportingMd(false);
    }
  };

  const handleExportJson = () => {
    if (!report) return;
    triggerDownload(
      JSON.stringify(report, null, 2),
      `robustness-${activeCase.case_id}.json`,
      "application/json;charset=utf-8"
    );
    setSuccess(`Exported JSON robustness data for ${activeCase.case_id}.`);
  };

  return (
    <div className="space-y-6">
      <WorkspaceHeader
        activeCase={activeCase}
        title="Robustness"
        subtitle="Check corroboration coverage and leave-one-out source sensitivity across case findings."
        onRefresh={() => void load()}
        loading={loading}
        rightSlot={
          report ? (
            <>
              <Button
                variant="primary"
                size="sm"
                loading={exportingMd}
                onClick={() => void handleExportMarkdown()}
              >
                {!exportingMd && <Download className="w-3.5 h-3.5" aria-hidden="true" />}
                {exportingMd ? "Exporting…" : "Export Markdown"}
              </Button>
              <Button variant="secondary" size="sm" onClick={handleExportJson}>
                <Download className="w-3.5 h-3.5" aria-hidden="true" />
                Export JSON
              </Button>
            </>
          ) : undefined
        }
      />

      <WorkspaceBanners
        error={error}
        success={success}
        onDismissError={() => setError(null)}
        onDismissSuccess={() => setSuccess(null)}
      />

      <WorkspaceAIInsightPanel
        caseId={activeCase.case_id}
        workspace="robustness"
        title="Dependency summary"
        onOpenEvidence={onOpenEvidence}
      />

      {loading && !report ? (
        <LoadingCard message="Evaluating leave-one-out source sensitivity…" />
      ) : !report ? (
        <EmptyCard
          title="Robustness evaluation unavailable"
          detail="Could not compute source dependency metrics for this case."
        />
      ) : (
        <div className="space-y-6">
          <InlineAlert tone="info" title="No single universal truth score is computed">
            {report.universalTruthScoreNote}
          </InlineAlert>

          {/* Single summary strip replacing 4 KPI boxes */}
          <div className="bg-surface border border-border rounded-panel grid grid-cols-2 lg:grid-cols-4 divide-y lg:divide-y-0 sm:divide-x divide-border">
            <div className="px-5 py-4 space-y-1">
              <div className="text-cw-13 text-ink-secondary">Multi-source findings</div>
              <div className="text-cw-20 font-semibold text-confirmed tabular-nums">
                {report.summaryMetrics.independentlyCorroboratedFindingsCount} /{" "}
                {report.summaryMetrics.totalFindings}
              </div>
              {(report.summaryMetrics.zeroSourceFindingsCount ?? 0) > 0 && (
                <div className="text-cw-13 text-ink-secondary tabular-nums">
                  {report.summaryMetrics.zeroSourceFindingsCount} case-level checks
                </div>
              )}
            </div>

            <div className="px-5 py-4 space-y-1">
              <div className="text-cw-13 text-ink-secondary">Single-source findings</div>
              <div className="text-cw-20 font-semibold text-review tabular-nums">
                {report.summaryMetrics.singleSourceFindingsCount}
              </div>
              <div className="text-cw-13 text-ink-secondary">Rely on one file only</div>
            </div>

            <div className="px-5 py-4 space-y-1">
              <div className="text-cw-13 text-ink-secondary">Corroboration coverage</div>
              <div className="text-cw-20 font-semibold text-ink tabular-nums">
                {(report.summaryMetrics.corroborationCoverageRatio * 100).toFixed(1)}%
              </div>
              <div className="text-cw-13 text-ink-secondary">Independently supported share</div>
            </div>

            <div className="px-5 py-4 space-y-1">
              <div className="text-cw-13 text-ink-secondary">Open conflicts / challenges</div>
              <div className="text-cw-20 font-semibold text-ink tabular-nums">
                {report.summaryMetrics.unresolvedContradictionsCount} /{" "}
                {report.summaryMetrics.openChallengesCount}
              </div>
              <div className="text-cw-13 text-ink-secondary">Awaiting investigator review</div>
            </div>
          </div>

          <Panel
            title={`Leave-one-out file sensitivity (${report.sourceSensitivity.length})`}
            description="Shows how many findings drop or lose corroboration when each individual file is withheld."
            padded={false}
          >
            <DataTableView
              dense
              flush
              rows={report.sourceSensitivity}
              rowKey={(s) => s.evidenceId}
              emptyTitle="No single-file sensitivities detected"
              emptyMessage="No findings currently drop or weaken when a single evidence file is withheld."
              columns={[
                {
                  key: "evidence",
                  header: "Source file",
                  render: (s) => (
                    <div className="flex flex-wrap items-center gap-2">
                      <EvidenceChipList
                        ids={[s.evidenceId]}
                        onOpenEvidence={onOpenEvidence}
                      />
                      <span className="font-medium text-ink">{s.title}</span>
                    </div>
                  ),
                },
                {
                  key: "dropped",
                  header: "Dropped findings",
                  align: "right",
                  render: (s) => (
                    <span
                      className={`font-semibold tabular-nums ${
                        s.disappearedCount > 0 ? "text-contradiction" : "text-ink-secondary"
                      }`}
                    >
                      {s.disappearedCount}
                    </span>
                  ),
                },
                {
                  key: "weakened",
                  header: "Weakened findings",
                  align: "right",
                  render: (s) => (
                    <span
                      className={`font-semibold tabular-nums ${
                        s.weakenedCount > 0 ? "text-review" : "text-ink-secondary"
                      }`}
                    >
                      {s.weakenedCount}
                    </span>
                  ),
                },
                {
                  key: "surviving",
                  header: "Unchanged",
                  align: "right",
                  render: (s) => (
                    <span className="text-ink-secondary tabular-nums">{s.survivingCount}</span>
                  ),
                },
              ]}
            />
          </Panel>

          <Panel title="Single-source findings and recorded reviews" padded={false}>
            <div className="grid grid-cols-1 lg:grid-cols-2 divide-y lg:divide-y-0 lg:divide-x divide-border text-cw-13">
              <div className="p-5 space-y-3">
                <div className="font-semibold text-ink">
                  Single-source finding dependencies ({report.singleSourceDependencies.length})
                </div>
                {report.singleSourceDependencies.length === 0 ? (
                  <p className="text-ink-secondary">None identified.</p>
                ) : (
                  <div className="divide-y divide-border max-h-64 overflow-y-auto">
                    {report.singleSourceDependencies.map((f) => (
                      <div key={f.findingId} className="py-2.5 first:pt-0 last:pb-0 space-y-1.5">
                        <div className="text-ink">
                          <span className="font-mono text-ink-secondary mr-1.5">
                            {f.findingId}
                          </span>
                          <span className="font-medium">{f.statement}</span>
                        </div>
                        <EvidenceChipList
                          ids={f.soleEvidenceIds}
                          onOpenEvidence={onOpenEvidence}
                        />
                      </div>
                    ))}
                  </div>
                )}

                {(report.zeroSourceFindings?.length ?? 0) > 0 && (
                  <div className="pt-3 border-t border-border space-y-2">
                    <div className="font-semibold text-ink">
                      Case-wide checks ({report.zeroSourceFindings!.length})
                    </div>
                    <div className="divide-y divide-border">
                      {report.zeroSourceFindings!.map((zf) => (
                        <div key={zf.findingId} className="py-2 first:pt-0 last:pb-0 text-ink">
                          <span className="font-mono text-ink-secondary mr-1.5">
                            {zf.findingId}
                          </span>
                          <span>{zf.statement}</span>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </div>

              <div className="p-5 space-y-3">
                <div className="font-semibold text-ink">
                  Investigator review decisions ({audit?.reviews.length ?? 0})
                </div>
                {!audit || audit.reviews.length === 0 ? (
                  <p className="text-ink-secondary">
                    No investigator decisions recorded yet. Review items in Anomalies, Contradictions, Hypotheses, or Challenges to record human verification.
                  </p>
                ) : (
                  <div className="divide-y divide-border max-h-64 overflow-y-auto">
                    {audit.reviews.slice(0, 15).map((r) => (
                      <div key={r.reviewId} className="py-2.5 first:pt-0 last:pb-0 space-y-1">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <span className="font-medium text-ink">
                            {formatBadgeLabel(r.targetType)}{" "}
                            <span className="font-mono text-ink-secondary">{r.targetId}</span> →{" "}
                            {formatBadgeLabel(r.action)}
                          </span>
                          <EpistemicBadge value={r.epistemicClass} />
                        </div>
                        {(r.reason || r.comment) && (
                          <p className="text-ink-secondary">{r.reason || r.comment}</p>
                        )}
                        <div className="text-ink-secondary">
                          {r.reviewer} ·{" "}
                          <span className="font-mono">
                            {formatStructuredTimestamp(r.createdAt)}
                          </span>
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>
          </Panel>

          <Panel title="Calculation notes">
            <dl className="space-y-2 text-cw-13">
              <div>
                <dt className="font-medium text-ink inline">Assumptions: </dt>
                <dd className="text-ink-secondary inline">
                  {report.metricMethodology.assumptions.join(" · ")}
                </dd>
              </div>
              <div>
                <dt className="font-medium text-ink inline">Limitations: </dt>
                <dd className="text-ink-secondary inline">
                  {report.metricMethodology.limitations.join(" · ")}
                </dd>
              </div>
            </dl>
          </Panel>
        </div>
      )}
    </div>
  );
};
