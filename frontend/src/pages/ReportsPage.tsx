import React, { useCallback, useEffect, useState } from "react";
import { Download, FileCheck2, FileJson } from "lucide-react";
import { api } from "../api";
import { WorkspaceBanners, WorkspaceHeader } from "../components/InnovationPrimitives";
import { formatBytes } from "../components/StatusPill";
import {
  Badge,
  Button,
  DataTableView,
  HashValue,
  Panel,
  ProvenanceBlock,
  type TableColumn,
} from "../components/ui";
import { formatStructuredTimestamp } from "../formatters";
import type { CaseRecord, ReportMeta, SectionId } from "../types";

interface Props {
  activeCase: CaseRecord;
  initialNotice?: string | null;
  onClearNotice?: () => void;
  onNavigate?: (sec: SectionId) => void;
}

export const ReportsPage: React.FC<Props> = ({
  activeCase,
  initialNotice,
  onClearNotice,
}) => {
  const [reports, setReports] = useState<ReportMeta[]>([]);
  const [latestValidated, setLatestValidated] = useState<
    Record<string, { page_count?: number; content_sha256?: string }>
  >({});
  const [loading, setLoading] = useState(true);
  const [generatingFmt, setGeneratingFmt] = useState<"pdf" | "json" | "both" | null>(null);
  const [downloadingName, setDownloadingName] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(initialNotice || null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      setReports(await api.listReports(activeCase.case_id));
    } catch (err) {
      setReports([]);
      setError(err instanceof Error ? err.message : "Failed to load generated reports.");
    } finally {
      setLoading(false);
    }
  }, [activeCase.case_id]);

  useEffect(() => {
    setError(null);
    setSuccess(initialNotice || null);
    if (initialNotice && onClearNotice) onClearNotice();
    void load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeCase.case_id, load]);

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
        ...(res.json_filename
          ? { [res.json_filename]: { content_sha256: res.content_sha256 } }
          : {}),
      }));
      setSuccess(
        fmt === "both"
          ? `Created validated PDF (${res.filename}, ${res.page_count || "?"} pages) and JSON (${res.json_filename || "export"}).`
          : fmt === "pdf"
            ? `Created validated PDF report: ${res.filename} (${res.page_count || "?"} pages, ${formatBytes(res.size_bytes)}).`
            : `Created validated JSON export: ${res.filename} (${formatBytes(res.size_bytes)}).`
      );
      await load();
    } catch (err) {
      setError(
        err instanceof Error ? err.message : `Failed to generate ${fmt.toUpperCase()} report.`
      );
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

  const columns: Array<TableColumn<ReportMeta>> = [
    {
      key: "filename",
      header: "Report file",
      render: (r) => {
        const isJson = r.format === "json" || r.filename.toLowerCase().endsWith(".json");
        const meta = latestValidated[r.filename];
        return (
          <div className="space-y-1">
            <div className="flex flex-wrap items-center gap-2">
              {isJson ? (
                <FileJson className="w-4 h-4 text-ink-secondary shrink-0" aria-hidden="true" />
              ) : (
                <FileCheck2 className="w-4 h-4 text-confirmed shrink-0" aria-hidden="true" />
              )}
              <span className="font-mono font-medium text-ink break-all">{r.filename}</span>
              {meta && (
                <Badge tone="confirmed">
                  Validated{meta.page_count ? ` · ${meta.page_count} pages` : ""}
                </Badge>
              )}
            </div>
            {meta?.content_sha256 && (
              <div className="flex items-center gap-1.5 text-cw-13 text-ink-secondary pl-6">
                <span>SHA-256:</span>
                <HashValue hash={meta.content_sha256} length={12} />
              </div>
            )}
          </div>
        );
      },
    },
    {
      key: "format",
      header: "Format",
      render: (r) => {
        const isJson = r.format === "json" || r.filename.toLowerCase().endsWith(".json");
        return <Badge tone="neutral">{isJson ? "JSON" : "PDF"}</Badge>;
      },
    },
    {
      key: "size",
      header: "Size",
      align: "right",
      render: (r) => (
        <span className="text-ink-secondary tabular-nums whitespace-nowrap">
          {formatBytes(r.size_bytes)}
        </span>
      ),
    },
    {
      key: "created",
      header: "Created",
      align: "right",
      render: (r) => (
        <span className="font-mono text-ink-secondary whitespace-nowrap">
          {formatStructuredTimestamp(r.created_at)}
        </span>
      ),
    },
    {
      key: "action",
      header: "Download",
      align: "right",
      render: (r) => {
        const isJson = r.format === "json" || r.filename.toLowerCase().endsWith(".json");
        const busy = downloadingName === r.filename;
        return (
          <Button
            variant="secondary"
            size="sm"
            loading={busy}
            onClick={() => void handleDownload(r)}
          >
            {!busy && <Download className="w-3.5 h-3.5" aria-hidden="true" />}
            {busy ? "Downloading…" : isJson ? "Download JSON" : "Download PDF"}
          </Button>
        );
      },
    },
  ];

  return (
    <div className="space-y-6">
      <WorkspaceHeader
        activeCase={activeCase}
        title="Reports"
        subtitle="Generate validated PDF and JSON case reports that keep automated checks separate from confirmed findings."
        onRefresh={() => void load()}
        loading={loading}
        rightSlot={
          <>
            <Button
              variant="primary"
              size="sm"
              loading={generatingFmt === "pdf"}
              disabled={generatingFmt !== null}
              onClick={() => void handleGenerate("pdf")}
            >
              {generatingFmt !== "pdf" && (
                <FileCheck2 className="w-3.5 h-3.5" aria-hidden="true" />
              )}
              {generatingFmt === "pdf" ? "Generating PDF…" : "Generate PDF"}
            </Button>
            <Button
              variant="secondary"
              size="sm"
              loading={generatingFmt === "json"}
              disabled={generatingFmt !== null}
              onClick={() => void handleGenerate("json")}
            >
              {generatingFmt !== "json" && (
                <FileJson className="w-3.5 h-3.5" aria-hidden="true" />
              )}
              {generatingFmt === "json" ? "Generating JSON…" : "Generate JSON"}
            </Button>
            <Button
              variant="secondary"
              size="sm"
              loading={generatingFmt === "both"}
              disabled={generatingFmt !== null}
              onClick={() => void handleGenerate("both")}
            >
              {generatingFmt === "both" ? "Generating both…" : "Generate PDF + JSON"}
            </Button>
          </>
        }
      />

      <WorkspaceBanners
        error={error}
        success={success}
        onDismissError={() => setError(null)}
        onDismissSuccess={() => setSuccess(null)}
      />

      {/* Clear provenance separation summary */}
      <Panel
        title="How report sections are separated"
        description="Every generated report verifies file readability before saving and groups content by verification status."
      >
        <div className="grid grid-cols-1 md:grid-cols-2 divide-y md:divide-y-0 md:divide-x divide-border">
          <div className="pb-4 md:pb-0 md:pr-5">
            <ProvenanceBlock kind="confirmed" sourceLabel="Human-verified section">
              <p className="text-cw-13 text-ink-secondary">
                Sealed evidence inventory with SHA-256 checksums, investigator-confirmed findings, resolved entity decisions, and signed review notes with timestamps.
              </p>
            </ProvenanceBlock>
          </div>
          <div className="pt-4 md:pt-0 md:pl-5">
            <ProvenanceBlock kind="automated" sourceLabel="Machine-generated section">
              <p className="text-cw-13 text-ink-secondary">
                Unreviewed rule checks, local AI summaries, open hypotheses, and isolated what-if simulations—explicitly marked as automated and non-evidentiary.
              </p>
            </ProvenanceBlock>
          </div>
        </div>
      </Panel>

      <Panel title={`Generated reports (${reports.length})`} padded={false}>
        <DataTableView
          flush
          caption="Generated reports and exports"
          columns={columns}
          rows={reports}
          rowKey={(r) => r.filename}
          loading={loading && reports.length === 0}
          emptyTitle="No reports generated yet"
          emptyMessage="Click Generate PDF or Generate JSON above to create a validated export for this case."
        />
      </Panel>
    </div>
  );
};
