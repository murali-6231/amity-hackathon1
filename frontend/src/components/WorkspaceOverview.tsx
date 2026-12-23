import React, { useEffect, useState } from "react";
import { api } from "../api";
import type { CaseRecord, CaseSummary, SectionId } from "../types";
import {
  Badge,
  Button,
  DataTableView,
  EmptyState,
  InlineAlert,
  PageHeader,
  ProvenanceBlock,
  type TableColumn,
} from "./ui";

interface Props {
  cases: CaseRecord[];
  casesLoading: boolean;
  seedingDemo: boolean;
  onCreateInvestigation: () => void;
  onOpenDemoCase: () => void;
  onOpenCase: (caseId: string, targetSection?: SectionId) => void;
  onViewAllCases: () => void;
}

function formatDate(raw: string | null): string {
  if (!raw) return "—";
  const d = new Date(raw);
  if (Number.isNaN(d.getTime())) return raw;
  return d.toLocaleDateString(undefined, {
    day: "2-digit",
    month: "short",
    year: "numeric",
  });
}

const RECENT_LIMIT = 8;

export const WorkspaceOverview: React.FC<Props> = ({
  cases,
  casesLoading,
  seedingDemo,
  onCreateInvestigation,
  onOpenDemoCase,
  onOpenCase,
  onViewAllCases,
}) => {
  const [summaries, setSummaries] = useState<Record<string, CaseSummary | null>>({});
  const [summariesLoading, setSummariesLoading] = useState(false);
  const [summaryError, setSummaryError] = useState(false);

  const recentCases = [...cases]
    .sort((a, b) => {
      const ta = new Date(a.updated_at || a.created_at || 0).getTime();
      const tb = new Date(b.updated_at || b.created_at || 0).getTime();
      return tb - ta;
    })
    .slice(0, RECENT_LIMIT);

  const recentIdsKey = recentCases.map((c) => c.case_id).join("|");

  useEffect(() => {
    if (recentCases.length === 0) {
      setSummaries({});
      setSummaryError(false);
      return;
    }
    let cancelled = false;
    setSummariesLoading(true);
    setSummaryError(false);

    Promise.allSettled(recentCases.map((c) => api.getSummary(c.case_id))).then((results) => {
      if (cancelled) return;
      const next: Record<string, CaseSummary | null> = {};
      let hadError = false;
      recentCases.forEach((c, idx) => {
        const res = results[idx];
        if (res.status === "fulfilled") {
          next[c.case_id] = res.value;
        } else {
          next[c.case_id] = null;
          hadError = true;
        }
      });
      setSummaries(next);
      setSummaryError(hadError);
      setSummariesLoading(false);
    });

    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [recentIdsKey]);

  /* No-cases Overview: calm, direct, zero clutter. */
  if (!casesLoading && cases.length === 0) {
    return (
      <div className="max-w-xl pt-12 sm:pt-20 space-y-6">
        <div className="space-y-3">
          <h1 className="text-cw-28 font-semibold text-ink tracking-[-0.015em]">CaseWeave</h1>
          <p className="text-cw-14 text-ink-secondary leading-relaxed">
            Examine digital evidence, reconstruct timelines, and review findings before writing a report.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-3">
          <Button variant="primary" onClick={onCreateInvestigation}>
            Create investigation
          </Button>
          <Button variant="secondary" loading={seedingDemo} onClick={onOpenDemoCase}>
            {seedingDemo ? "Opening demo case…" : "Open demo case"}
          </Button>
        </div>

        <p className="text-cw-13 text-ink-secondary">Offline, stored on this computer</p>
      </div>
    );
  }

  const columns: Array<TableColumn<CaseRecord>> = [
    {
      key: "name",
      header: "Name",
      render: (c) => (
        <div className="space-y-0.5 min-w-[180px] max-w-md">
          <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
            <span className="font-medium text-ink break-words" title={c.title}>
              {c.title}
            </span>
            {c.is_demo && !/synthetic\s+demo/i.test(c.title) && (
              <Badge tone="review">Synthetic demo</Badge>
            )}
          </div>
          <div className="font-mono text-cw-13 text-ink-secondary">{c.case_id}</div>
        </div>
      ),
    },
    {
      key: "status",
      header: "Status",
      render: (c) => (
        <Badge tone={c.status === "active" ? "confirmed" : "neutral"}>
          {c.status === "active" ? "Active" : "Archived"}
        </Badge>
      ),
    },
    {
      key: "evidence",
      header: "Evidence",
      align: "right",
      render: (c) => <span className="tabular-nums">{c.evidence_count}</span>,
    },
    {
      key: "to_review",
      header: "Items to review",
      align: "right",
      render: (c) => {
        const sum = summaries[c.case_id];
        if (summariesLoading && sum === undefined) {
          return <span className="text-ink-secondary">…</span>;
        }
        if (!sum) {
          return <span className="text-ink-secondary" title="Summary unavailable">—</span>;
        }
        const count = sum.counts.needs_review;
        return (
          <span className={count > 0 ? "font-medium text-review tabular-nums" : "text-ink-secondary tabular-nums"}>
            {count}
          </span>
        );
      },
    },
    {
      key: "last_activity",
      header: "Last activity",
      align: "right",
      render: (c) => (
        <span className="font-mono text-cw-13 text-ink-secondary whitespace-nowrap">
          {formatDate(c.updated_at || c.created_at)}
        </span>
      ),
    },
  ];

  const attentionItems: Array<{
    key: string;
    caseId: string;
    caseTitle: string;
    isDemo: boolean;
    kind: "contradiction" | "automated_review";
    title: string;
    detail: string;
    meta: string;
    actionLabel: string;
    targetSection: SectionId;
  }> = [];

  recentCases.forEach((c) => {
    if (c.pending_analysis_count > 0) {
      attentionItems.push({
        key: `pending-${c.case_id}`,
        caseId: c.case_id,
        caseTitle: c.title,
        isDemo: c.is_demo,
        kind: "automated_review",
        title: `${c.pending_analysis_count} uploaded ${c.pending_analysis_count === 1 ? "file" : "files"} awaiting analysis`,
        detail: "Open evidence to run extraction and integrity checks on working copies.",
        meta: `${c.case_id}`,
        actionLabel: "Analyse",
        targetSection: "evidence",
      });
    }
    const sum = summaries[c.case_id];
    if (!sum) return;
    sum.top_findings
      .filter(
        (f) =>
          !f.verification_status ||
          f.verification_status === "Requires verification" ||
          f.verification_status === "Requires further examination"
      )
      .slice(0, 3)
      .forEach((f) => {
        const isHigh = f.severity.toLowerCase().includes("high");
        attentionItems.push({
          key: `${c.case_id}-${f.finding_id}`,
          caseId: c.case_id,
          caseTitle: c.title,
          isDemo: c.is_demo,
          kind: isHigh ? "contradiction" : "automated_review",
          title: f.title,
          detail: f.description,
          meta: `${c.case_id} · ${f.severity}`,
          actionLabel: "Review",
          targetSection: "anomalies",
        });
      });
  });

  return (
    <div className="space-y-8">
      <PageHeader
        title="Overview"
        description="Recent investigations and automated findings waiting for review."
        actions={
          <Button variant="primary" size="sm" onClick={onCreateInvestigation}>
            Create investigation
          </Button>
        }
      />

      {summaryError && (
        <InlineAlert tone="review">
          Could not load review counts for every case. Unavailable values are shown as a dash.
        </InlineAlert>
      )}

      <section className="space-y-3">
        <div className="flex items-center justify-between gap-4">
          <h2 className="text-cw-16 font-semibold text-ink">Recent cases</h2>
          <Button variant="ghost" size="sm" onClick={onViewAllCases}>
            View all cases
          </Button>
        </div>

        <DataTableView
          caption="Recent investigations"
          columns={columns}
          rows={recentCases}
          rowKey={(c) => c.case_id}
          loading={casesLoading && cases.length === 0}
          onRowClick={(c) => onOpenCase(c.case_id, "overview")}
          emptyTitle="No investigations yet"
          emptyMessage="Create a new investigation or open the synthetic demo case to explore the workspace."
        />
      </section>

      <section className="space-y-3">
        <h2 className="text-cw-16 font-semibold text-ink">Items needing attention</h2>

        {summariesLoading && attentionItems.length === 0 ? (
          <div className="bg-surface border border-border rounded-panel p-6 text-cw-13 text-ink-secondary">
            Checking recent investigations for pending items…
          </div>
        ) : attentionItems.length === 0 ? (
          <EmptyState
            title="No items awaiting review"
            description="Automated findings and files waiting for analysis will appear here once evidence is added to a case."
          />
        ) : (
          <div className="bg-surface border border-border rounded-panel divide-y divide-border">
            {attentionItems.slice(0, 8).map((item) => (
              <div key={item.key} className="p-4 flex flex-wrap items-start justify-between gap-4">
                <ProvenanceBlock
                  kind={item.kind}
                  sourceLabel={
                    item.isDemo && !/synthetic\s+demo/i.test(item.caseTitle)
                      ? `${item.caseTitle} (Synthetic demo)`
                      : item.caseTitle
                  }
                  className="flex-1 min-w-[260px]"
                >
                  <div className="font-medium text-ink">{item.title}</div>
                  <p className="text-cw-13 text-ink-secondary line-clamp-2 mt-0.5">{item.detail}</p>
                  <div className="text-cw-13 text-ink-secondary mt-1">
                    <span className="font-mono">{item.caseId}</span>
                    {" — "}
                    <span>{item.meta.includes("·") ? item.meta.split("·")[1].trim() : "Pending analysis"}</span>
                  </div>
                </ProvenanceBlock>
                <div className="shrink-0 self-center">
                  <Button
                    variant="secondary"
                    size="sm"
                    onClick={() => onOpenCase(item.caseId, item.targetSection)}
                  >
                    {item.actionLabel}
                  </Button>
                </div>
              </div>
            ))}
          </div>
        )}
      </section>
    </div>
  );
};
