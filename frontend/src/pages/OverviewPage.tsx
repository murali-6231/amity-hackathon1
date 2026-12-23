import React from "react";
import { FileCheck2, FilePlus2, Play } from "lucide-react";
import { InfoTip } from "../components/InfoTip";
import { EvidenceChipList } from "../components/InnovationPrimitives";
import { StatusPill } from "../components/StatusPill";
import { Badge, Button, EmptyState, PageHeader, Panel, ProvenanceBlock, type ProvenanceKind } from "../components/ui";
import { formatBadgeLabel, formatStructuredTimestamp } from "../formatters";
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

function findingProvenance(f: { severity: string; verification_status?: string }): ProvenanceKind {
  if (f.verification_status === "Confirmed") return "confirmed";
  if (f.verification_status === "Rejected") return "rejected";
  if (f.severity.toLowerCase().includes("high")) return "contradiction";
  return "automated_review";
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
  const isEmpty = (counts?.files_total ?? activeCase.evidence_count ?? 0) === 0;

  const earliestFormatted = summary?.time_span.earliest
    ? formatStructuredTimestamp(
        summary.time_span.earliest_original || summary.time_span.earliest,
        summary.time_span.earliest_tz
      )
    : null;
  const latestFormatted = summary?.time_span.latest
    ? formatStructuredTimestamp(
        summary.time_span.latest_original || summary.time_span.latest,
        summary.time_span.latest_tz
      )
    : null;

  return (
    <div className="space-y-6">
      <PageHeader
        meta={
          <>
            <span className="font-mono text-ink-secondary">{activeCase.case_id}</span>
            {activeCase.case_reference && (
              <span className="text-ink-secondary">Ref: {activeCase.case_reference}</span>
            )}
            {activeCase.is_demo && <Badge tone="review">Synthetic demo</Badge>}
          </>
        }
        title={activeCase.title}
        description={
          activeCase.description ||
          "Summary of sealed evidence, extracted timeline events, linked identifiers, and findings awaiting review."
        }
        actions={
          <>
            {hasPending && (
              <Button variant="primary" size="sm" loading={analyzing} onClick={() => void onAnalyze()}>
                {!analyzing && <Play className="w-3.5 h-3.5" aria-hidden="true" />}
                {analyzing ? "Analysing…" : `Analyse (${counts?.files_pending})`}
              </Button>
            )}
            <Button
              variant={hasPending ? "secondary" : "primary"}
              size="sm"
              onClick={() => onNavigate("evidence")}
            >
              <FilePlus2 className="w-3.5 h-3.5" aria-hidden="true" />
              Upload evidence
            </Button>
            {!isEmpty && (
              <Button variant="secondary" size="sm" onClick={() => void onGenerateReport()}>
                <FileCheck2 className="w-3.5 h-3.5" aria-hidden="true" />
                Generate report
              </Button>
            )}
          </>
        }
      />

      {earliestFormatted && latestFormatted && (
        <div className="text-cw-13 text-ink-secondary">
          Recorded activity window:{" "}
          <span className="font-mono text-ink">{earliestFormatted}</span>
          {summary?.time_span.earliest_tz === "UNKNOWN" ? " (timezone unknown)" : ""} to{" "}
          <span className="font-mono text-ink">{latestFormatted}</span>
          {summary?.time_span.latest_tz === "UNKNOWN" ? " (timezone unknown)" : ""}
        </div>
      )}

      {isEmpty ? (
        <EmptyState
          title="No evidence uploaded yet"
          description="Add chat exports, call records, GPS logs, documents, photos, audio, video, or archives in Evidence. Originals stay sealed with SHA-256 checksums."
          action={
            <Button variant="secondary" size="sm" onClick={() => onNavigate("evidence")}>
              Go to Evidence
            </Button>
          }
        />
      ) : (
        <div className="space-y-6">
          {/* Unified clickable snapshot strip */}
          <div className="bg-surface border border-border rounded-panel grid grid-cols-2 lg:grid-cols-4 divide-y lg:divide-y-0 sm:divide-x divide-border">
            <button
              type="button"
              onClick={() => onNavigate("evidence")}
              className="px-5 py-4 text-left hover:bg-canvas transition-colors duration-150 space-y-1"
            >
              <div className="text-cw-13 text-ink-secondary">Evidence files</div>
              <div className="text-cw-20 font-semibold tabular-nums text-ink">
                {counts?.files_total ?? activeCase.evidence_count}
              </div>
              <div className="text-cw-13 text-ink-secondary tabular-nums">
                {counts?.files_analysed ?? 0} analysed · {counts?.files_partial ?? 0} partial
              </div>
            </button>

            <button
              type="button"
              onClick={() => onNavigate("timeline")}
              className="px-5 py-4 text-left hover:bg-canvas transition-colors duration-150 space-y-1"
            >
              <div className="text-cw-13 text-ink-secondary">Timeline events</div>
              <div className="text-cw-20 font-semibold tabular-nums text-ink">
                {counts?.events_total ?? activeCase.event_count}
              </div>
              <div className="text-cw-13 text-ink-secondary">Chronological records</div>
            </button>

            <button
              type="button"
              onClick={() => onNavigate("connections")}
              className="px-5 py-4 text-left hover:bg-canvas transition-colors duration-150 space-y-1"
            >
              <div className="text-cw-13 text-ink-secondary flex items-center">
                <span>Entities &amp; links</span>
                <InfoTip text="Distinct people, phone numbers, vehicles, devices, and locations extracted across your case files." />
              </div>
              <div className="text-cw-20 font-semibold tabular-nums text-ink">
                {counts?.entities_total ?? activeCase.entity_count}
              </div>
              <div className="text-cw-13 text-ink-secondary tabular-nums">
                {counts?.connections_total ?? 0} mapped links
              </div>
            </button>

            <button
              type="button"
              onClick={() => onNavigate("anomalies")}
              className="px-5 py-4 text-left hover:bg-canvas transition-colors duration-150 space-y-1"
            >
              <div className="text-cw-13 text-ink-secondary">Findings to review</div>
              <div
                className={`text-cw-20 font-semibold tabular-nums ${
                  (counts?.high_priority_anomalies ?? 0) > 0 || (counts?.needs_review ?? 0) > 0
                    ? "text-review"
                    : "text-ink"
                }`}
              >
                {counts?.anomalies_total ?? activeCase.anomaly_count}
              </div>
              <div className="text-cw-13 text-ink-secondary tabular-nums">
                {counts?.high_priority_anomalies ?? 0} high · {counts?.needs_review ?? 0} awaiting review
              </div>
            </button>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
            <div className="lg:col-span-7">
              <Panel
                title="Findings requiring review"
                description="Automated rule checks stay distinct from investigator-confirmed conclusions."
                actions={
                  <Button variant="secondary" size="sm" onClick={() => onNavigate("anomalies")}>
                    Review all
                  </Button>
                }
                padded={false}
              >
                {summary?.top_findings.length ? (
                  <div className="divide-y divide-border">
                    {summary.top_findings.map((f) => (
                      <div key={f.finding_id} className="p-5">
                        <ProvenanceBlock
                          kind={findingProvenance(f)}
                          sourceLabel="Rule-based check"
                          meta={
                            <>
                              <StatusPill status={f.severity} />
                              {f.verification_status && (
                                <StatusPill status={f.verification_status} />
                              )}
                            </>
                          }
                        >
                          <div className="font-medium text-ink">{f.title}</div>
                          <p className="text-cw-13 text-ink-secondary line-clamp-2 mt-0.5 leading-relaxed">
                            {f.description}
                          </p>
                        </ProvenanceBlock>
                      </div>
                    ))}
                  </div>
                ) : (
                  <div className="px-6 py-8 text-cw-13 text-ink-secondary">
                    No high or medium priority findings flagged right now.
                  </div>
                )}
              </Panel>
            </div>

            <div className="lg:col-span-5">
              <Panel
                title="Shared identifiers across files"
                description="People, numbers, vehicles, or devices appearing in more than one source."
                actions={
                  <Button variant="secondary" size="sm" onClick={() => onNavigate("entities")}>
                    View people
                  </Button>
                }
                padded={false}
              >
                {summary?.cross_evidence_highlights.length ? (
                  <div className="divide-y divide-border">
                    {summary.cross_evidence_highlights.map((item) => (
                      <div key={item.entity_id} className="px-5 py-3.5 space-y-2">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="flex items-center gap-2 min-w-0">
                            <Badge tone="neutral">{formatBadgeLabel(item.entity_type)}</Badge>
                            <span className="font-medium text-ink truncate" title={item.label}>
                              {item.label}
                            </span>
                          </div>
                          <span className="text-cw-13 text-ink-secondary tabular-nums">
                            {item.file_count} files · {item.mention_count} mentions
                          </span>
                        </div>
                        <EvidenceChipList
                          ids={item.evidence_ids.slice(0, 4)}
                          onOpenEvidence={onOpenEvidence}
                        />
                      </div>
                    ))}
                  </div>
                ) : (
                  <div className="px-6 py-8 text-cw-13 text-ink-secondary">
                    Upload and analyse multiple related files to surface shared identifiers.
                  </div>
                )}
              </Panel>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
