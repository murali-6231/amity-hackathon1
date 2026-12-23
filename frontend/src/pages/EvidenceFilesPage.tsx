import React, { useEffect, useRef, useState } from "react";
import {
  AlertTriangle,
  ChevronDown,
  ChevronRight,
  FolderUp,
  Play,
  ShieldCheck,
  UploadCloud,
} from "lucide-react";
import { api } from "../api";
import { InfoTip } from "../components/InfoTip";
import { WorkspaceHeader } from "../components/InnovationPrimitives";
import { StatusPill, formatBytes } from "../components/StatusPill";
import {
  Badge,
  Button,
  DataTableView,
  HashValue,
  InlineAlert,
  Input,
  type TableColumn,
} from "../components/ui";
import type { CaseRecord, EvidenceItem } from "../types";

interface Props {
  activeCase: CaseRecord;
  evidence: EvidenceItem[];
  onRefresh: () => Promise<EvidenceItem[] | null | void>;
  onOpenEvidence: (eid: string) => void;
}

type CaseJobItem = {
  job_id: string;
  evidence_id: string | null;
  status: string;
  progress: number;
  message: string;
  started_at?: string | null;
  finished_at?: string | null;
};

function terminalJobsSignature(list: CaseJobItem[]): string {
  return list
    .filter((j) => j.status === "completed" || j.status === "failed")
    .slice(0, 50)
    .map((j) => `${j.job_id}:${j.status}:${j.finished_at || ""}`)
    .join("|");
}

export const EvidenceFilesPage: React.FC<Props> = ({
  activeCase,
  evidence,
  onRefresh,
  onOpenEvidence,
}) => {
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const folderInputRef = useRef<HTMLInputElement | null>(null);
  const [dragOver, setDragOver] = useState(false);
  const [uploadPct, setUploadPct] = useState<number | null>(null);
  const [uploadErrors, setUploadErrors] = useState<Array<{ filename: string; error: string }>>([]);
  const [analyzing, setAnalyzing] = useState(false);
  const [jobs, setJobs] = useState<CaseJobItem[]>([]);
  const [showSupported, setShowSupported] = useState(false);
  const [search, setSearch] = useState("");
  const [verifyBanner, setVerifyBanner] = useState<{ ok: boolean; text: string } | null>(null);
  const prevActiveCountRef = useRef<number>(0);
  const actionInFlightRef = useRef<boolean>(false);
  const pollInFlightRef = useRef<boolean>(false);
  const pendingForceRefreshRef = useRef<boolean>(false);
  const lastTerminalSigRef = useRef<string | null>(null);
  const activeCaseIdRef = useRef<string>(activeCase.case_id);
  activeCaseIdRef.current = activeCase.case_id;
  const isMountedRef = useRef<boolean>(true);
  const hasProcessingEvidence = evidence.some((e) => e.status === "Processing");
  const hasProcessingEvidenceRef = useRef<boolean>(hasProcessingEvidence);
  hasProcessingEvidenceRef.current = hasProcessingEvidence;
  const onRefreshRef = useRef(onRefresh);
  onRefreshRef.current = onRefresh;

  useEffect(() => {
    isMountedRef.current = true;
    return () => {
      isMountedRef.current = false;
    };
  }, []);

  useEffect(() => {
    if (!folderInputRef.current) return;
    folderInputRef.current.setAttribute("webkitdirectory", "");
    folderInputRef.current.setAttribute("directory", "");
  }, []);

  const syncJobsAndEvidence = async (
    forceRefresh = false,
    caseIdSnapshot = activeCaseIdRef.current
  ): Promise<number> => {
    if (forceRefresh) pendingForceRefreshRef.current = true;
    if (pollInFlightRef.current) return jobs.length;
    pollInFlightRef.current = true;
    try {
      const targetCaseId = caseIdSnapshot;
      const shouldForce = pendingForceRefreshRef.current;
      pendingForceRefreshRef.current = false;

      let list: CaseJobItem[] | null = null;
      try {
        list = await api.listJobs(targetCaseId);
      } catch {
        list = null;
      }
      if (!isMountedRef.current || activeCaseIdRef.current !== targetCaseId) return 0;
      if (list === null) {
        if (shouldForce) await onRefreshRef.current();
        return jobs.length;
      }

      const active = list.filter((j) => j.status === "queued" || j.status === "running");
      const prevActive = prevActiveCountRef.current;
      prevActiveCountRef.current = active.length;
      const termSig = terminalJobsSignature(list);
      const terminalChanged =
        lastTerminalSigRef.current !== null && termSig !== lastTerminalSigRef.current;
      lastTerminalSigRef.current = termSig;
      setJobs(active);

      let refreshedList: EvidenceItem[] | null | void = undefined;
      if (
        shouldForce ||
        active.length > 0 ||
        prevActive > 0 ||
        terminalChanged ||
        hasProcessingEvidenceRef.current
      ) {
        refreshedList = await onRefreshRef.current();
      }
      if (!isMountedRef.current || activeCaseIdRef.current !== targetCaseId) return 0;
      const stillProcessing = Array.isArray(refreshedList)
        ? refreshedList.some((e) => e.status === "Processing")
        : hasProcessingEvidenceRef.current;
      if (
        active.length === 0 &&
        !actionInFlightRef.current &&
        !stillProcessing &&
        refreshedList !== null
      ) {
        setAnalyzing(false);
      }
      return active.length;
    } finally {
      pollInFlightRef.current = false;
      if (
        isMountedRef.current &&
        pendingForceRefreshRef.current &&
        activeCaseIdRef.current === caseIdSnapshot
      ) {
        void syncJobsAndEvidence(false, caseIdSnapshot);
      }
    }
  };

  useEffect(() => {
    let cancelled = false;
    const caseId = activeCase.case_id;
    prevActiveCountRef.current = 0;
    pendingForceRefreshRef.current = false;
    lastTerminalSigRef.current = null;
    setJobs([]);
    setAnalyzing(false);
    setVerifyBanner(null);
    setUploadErrors([]);

    void syncJobsAndEvidence(true, caseId);
    const timer = window.setInterval(() => {
      if (!cancelled) void syncJobsAndEvidence(false, caseId);
    }, 1000);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeCase.case_id]);

  const handleUpload = async (fileList: FileList | null, autoRun: boolean) => {
    if (!fileList || fileList.length === 0) return;
    const files = Array.from(fileList);
    const targetCaseId = activeCase.case_id;
    setUploadErrors([]);
    setUploadPct(0);
    try {
      if (autoRun) {
        actionInFlightRef.current = true;
        setAnalyzing(true);
      }
      const res = await api.uploadFilesWithProgress(targetCaseId, files, autoRun, setUploadPct);
      if (!isMountedRef.current || activeCaseIdRef.current !== targetCaseId) return;
      if (res.errors?.length) setUploadErrors(res.errors);
      if (autoRun) {
        actionInFlightRef.current = false;
        await syncJobsAndEvidence(true, targetCaseId);
      } else {
        await onRefreshRef.current();
      }
    } catch (err: unknown) {
      actionInFlightRef.current = false;
      if (isMountedRef.current) {
        setAnalyzing(false);
        setUploadErrors([
          {
            filename: "Upload batch",
            error: err instanceof Error ? err.message : "Upload failed",
          },
        ]);
      }
    } finally {
      actionInFlightRef.current = false;
      if (isMountedRef.current) setUploadPct(null);
      if (fileInputRef.current) fileInputRef.current.value = "";
      if (folderInputRef.current) folderInputRef.current.value = "";
    }
  };

  const handleAnalyzeClick = async () => {
    const targetCaseId = activeCase.case_id;
    actionInFlightRef.current = true;
    setAnalyzing(true);
    setUploadErrors([]);
    try {
      await api.analyzePending(targetCaseId);
      if (!isMountedRef.current || activeCaseIdRef.current !== targetCaseId) return;
      actionInFlightRef.current = false;
      await syncJobsAndEvidence(true, targetCaseId);
    } catch (err) {
      actionInFlightRef.current = false;
      if (isMountedRef.current) {
        setAnalyzing(false);
        setUploadErrors([
          {
            filename: "Analysis",
            error: err instanceof Error ? err.message : "Could not start evidence analysis.",
          },
        ]);
      }
    }
  };

  const handleQuickVerify = async (eid: string) => {
    try {
      const res = await api.verifyHash(eid);
      setVerifyBanner({
        ok: res.matches,
        text: res.matches
          ? `${eid}: Integrity verified against sealed SHA-256 checksum.`
          : `${eid}: Checksum mismatch — ${res.warning || "file differs from sealed record."}`,
      });
    } catch (err) {
      setUploadErrors([
        {
          filename: eid,
          error: err instanceof Error ? err.message : "SHA-256 verification request failed.",
        },
      ]);
    }
  };

  const pendingCount = evidence.filter(
    (f) => f.status === "Uploaded" || f.status === "Identified"
  ).length;
  const isBusy = analyzing || jobs.length > 0 || hasProcessingEvidence;
  const hasFiles = evidence.length > 0;

  const filtered = evidence.filter((ef) => {
    if (!search.trim()) return true;
    const q = search.toLowerCase();
    return (
      ef.original_filename.toLowerCase().includes(q) ||
      ef.evidence_id.toLowerCase().includes(q) ||
      ef.detected_format.toLowerCase().includes(q) ||
      ef.status.toLowerCase().includes(q) ||
      ef.sha256_hash.toLowerCase().includes(q)
    );
  });

  const columns: Array<TableColumn<EvidenceItem>> = [
    {
      key: "file",
      header: "File",
      render: (ef) => (
        <div className="space-y-0.5 min-w-[200px]">
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="font-medium text-ink break-all">{ef.original_filename}</span>
            {ef.extension_mismatch && (
              <Badge tone="contradiction">
                <AlertTriangle className="w-3 h-3" aria-hidden="true" />
                Signature mismatch
              </Badge>
            )}
            {ef.is_duplicate_of && <Badge tone="review">Duplicate</Badge>}
          </div>
          <div className="text-cw-13 text-ink-secondary font-mono">
            {ef.evidence_id}
            {ef.original_relative_path && ef.original_relative_path !== ef.original_filename
              ? ` · ${ef.original_relative_path}`
              : ""}
          </div>
        </div>
      ),
    },
    {
      key: "format",
      header: "Format",
      render: (ef) => (
        <span className="font-medium text-ink whitespace-nowrap">
          {ef.detected_format.toUpperCase()}
        </span>
      ),
    },
    {
      key: "size",
      header: "Size",
      align: "right",
      render: (ef) => (
        <span className="text-ink-secondary whitespace-nowrap tabular-nums">
          {formatBytes(ef.file_size)}
        </span>
      ),
    },
    {
      key: "sha256",
      header: "SHA-256",
      render: (ef) => <HashValue hash={ef.sha256_hash} length={12} />,
    },
    {
      key: "status",
      header: "Status",
      render: (ef) => <StatusPill status={ef.status} />,
    },
    {
      key: "findings",
      header: "Findings",
      render: (ef) => {
        const fullText = ef.error_message || ef.plain_summary || ef.extraction_summary || "—";
        return (
          <div
            tabIndex={fullText.length > 90 ? 0 : undefined}
            title={fullText}
            className="text-ink-secondary max-w-sm line-clamp-2 focus:line-clamp-none rounded-control"
          >
            {fullText}
          </div>
        );
      },
    },
    {
      key: "actions",
      header: "Actions",
      align: "right",
      render: (ef) => (
        <div className="inline-flex items-center justify-end gap-1.5">
          <Button
            variant="ghost"
            size="sm"
            onClick={() => void handleQuickVerify(ef.evidence_id)}
            title="Verify SHA-256 checksum against sealed vault file"
            aria-label={`Verify SHA-256 checksum for ${ef.original_filename}`}
          >
            <ShieldCheck className="w-3.5 h-3.5 text-confirmed" aria-hidden="true" />
            Verify
          </Button>
          <Button
            variant="secondary"
            size="sm"
            onClick={() => onOpenEvidence(ef.evidence_id)}
          >
            Inspect
          </Button>
        </div>
      ),
    },
  ];

  return (
    <div className="space-y-6">
      <WorkspaceHeader
        activeCase={activeCase}
        title="Evidence"
        subtitle="Original files stay sealed with SHA-256 checksums; analysis always runs on working copies."
        rightSlot={
          hasFiles ? (
            <Button
              variant={pendingCount > 0 ? "primary" : "secondary"}
              size="sm"
              loading={isBusy}
              onClick={() => void handleAnalyzeClick()}
            >
              {!isBusy && <Play className="w-3.5 h-3.5" aria-hidden="true" />}
              {isBusy
                ? "Analysing…"
                : pendingCount > 0
                  ? `Analyse (${pendingCount})`
                  : "Re-analyse all"}
            </Button>
          ) : undefined
        }
      />

      <input
        ref={fileInputRef}
        type="file"
        multiple
        className="hidden"
        onChange={(e) => void handleUpload(e.target.files, false)}
      />
      <input
        ref={folderInputRef}
        type="file"
        multiple
        className="hidden"
        onChange={(e) => void handleUpload(e.target.files, false)}
      />

      {/* Drop zone: ~160px tall when empty; compact horizontal bar once files exist */}
      <div
        onDragOver={(e) => {
          e.preventDefault();
          setDragOver(true);
        }}
        onDragLeave={() => setDragOver(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDragOver(false);
          void handleUpload(e.dataTransfer.files, false);
        }}
        className={`rounded-panel border border-dashed transition-colors duration-150 ${
          dragOver
            ? "border-accent bg-accent-soft"
            : "border-border-control bg-surface"
        } ${
          hasFiles
            ? "px-5 py-3.5 flex flex-wrap items-center justify-between gap-3"
            : "min-h-[160px] px-6 py-6 flex flex-col items-center justify-center text-center gap-3"
        }`}
      >
        {hasFiles ? (
          <>
            <div className="flex flex-wrap items-center gap-2.5 text-cw-13">
              <UploadCloud className="w-4 h-4 text-accent shrink-0" aria-hidden="true" />
              <span className="font-medium text-ink">Drop more evidence files here</span>
              <span className="text-ink-secondary">or add from this computer.</span>
              <button
                type="button"
                onClick={() => setShowSupported((v) => !v)}
                aria-expanded={showSupported}
                className="inline-flex items-center gap-1 text-cw-13 font-medium text-accent hover:text-accent-hover hover:underline"
              >
                {showSupported ? (
                  <ChevronDown className="w-3.5 h-3.5" aria-hidden="true" />
                ) : (
                  <ChevronRight className="w-3.5 h-3.5" aria-hidden="true" />
                )}
                Supported formats
              </button>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <Button
                variant={pendingCount === 0 ? "primary" : "secondary"}
                size="sm"
                onClick={() => fileInputRef.current?.click()}
              >
                Browse files
              </Button>
              <Button
                variant="secondary"
                size="sm"
                onClick={() => folderInputRef.current?.click()}
              >
                <FolderUp className="w-3.5 h-3.5" aria-hidden="true" />
                Browse folder
              </Button>
            </div>
          </>
        ) : (
          <>
            <div className="space-y-1 max-w-xl">
              <div className="flex items-center justify-center gap-2 text-cw-16 font-semibold text-ink">
                <UploadCloud className="w-5 h-5 text-accent shrink-0" aria-hidden="true" />
                <span>Drop evidence files here, or browse from this computer</span>
              </div>
              <p className="text-cw-13 text-ink-secondary">
                Supports chat exports, call and GPS logs, documents, spreadsheets, images, audio, video, emails, archives, and SQLite databases.
              </p>
            </div>
            <div className="flex flex-wrap items-center justify-center gap-2">
              <Button
                variant="primary"
                size="sm"
                onClick={() => fileInputRef.current?.click()}
              >
                Browse files
              </Button>
              <Button
                variant="secondary"
                size="sm"
                onClick={() => folderInputRef.current?.click()}
              >
                <FolderUp className="w-3.5 h-3.5" aria-hidden="true" />
                Browse folder
              </Button>
              <Button
                variant="ghost"
                size="sm"
                onClick={() => setShowSupported((v) => !v)}
                aria-expanded={showSupported}
              >
                {showSupported ? "Hide formats" : "Supported formats"}
              </Button>
            </div>
          </>
        )}
      </div>

      {showSupported && (
        <div className="bg-surface border border-border rounded-panel p-4 text-cw-13 text-ink-secondary grid grid-cols-1 md:grid-cols-2 gap-4">
          <div className="space-y-1">
            <div className="font-semibold text-ink">Full text and metadata extraction</div>
            <p>
              TXT, WhatsApp exports, CSV/TSV (call and GPS logs), JSON, XML/SMS, HTML, Markdown, LOG, YAML, VCF, ICS, PDF, DOCX, XLSX, XLS, PPTX, RTF, JPG/PNG/WEBP/TIFF/BMP/HEIC (EXIF and GPS), EML/MBOX/MSG emails, ZIP/TAR/GZ archives, and SQLite databases.
            </p>
          </div>
          <div className="space-y-1">
            <div className="font-semibold text-ink">Media, legacy, and damaged files</div>
            <p>
              Audio (WAV, MP3, M4A, AAC, OGG, FLAC) and video (MP4, MOV, AVI, MKV, WEBM) extract stream metadata and timestamps, plus transcripts or frame OCR when local tools are installed. Unknown, encrypted, or corrupted files are sealed with SHA-256 checksums and flagged without blocking other files.
            </p>
          </div>
        </div>
      )}

      {uploadPct !== null && (
        <div role="status" className="bg-surface border border-border rounded-panel p-4 space-y-2">
          <div className="flex items-center justify-between text-cw-13">
            <span className="font-medium text-ink">Sealing files in local vault and checking signatures…</span>
            <span className="font-medium text-ink tabular-nums">{uploadPct}%</span>
          </div>
          <svg
            viewBox="0 0 100 6"
            preserveAspectRatio="none"
            className="w-full h-1.5 rounded-sm bg-canvas border border-border overflow-hidden block"
            aria-hidden="true"
          >
            <rect x="0" y="0" width={Math.max(0, Math.min(100, uploadPct))} height="6" className="fill-accent" />
          </svg>
        </div>
      )}

      {uploadErrors.length > 0 && (
        <InlineAlert
          tone="contradiction"
          title="Some files could not be processed"
          onDismiss={() => setUploadErrors([])}
        >
          <ul className="list-disc pl-4 space-y-0.5">
            {uploadErrors.map((e, idx) => (
              <li key={idx}>
                <span className="font-medium">{e.filename}:</span> {e.error}
              </li>
            ))}
          </ul>
        </InlineAlert>
      )}

      {jobs.length > 0 && (
        <div role="status" className="bg-surface border border-border rounded-panel p-4 space-y-2.5 text-cw-13">
          <div className="font-semibold text-ink">Analysing {jobs.length} {jobs.length === 1 ? "file" : "files"}…</div>
          {jobs.map((j) => (
            <div key={j.job_id} className="grid grid-cols-12 items-center gap-3">
              <span className="col-span-3 sm:col-span-2 font-mono text-ink truncate">
                {j.evidence_id || "Batch"}
              </span>
              <div className="col-span-5 sm:col-span-6">
                <svg
                  viewBox="0 0 100 6"
                  preserveAspectRatio="none"
                  className="w-full h-1.5 rounded-sm bg-canvas border border-border overflow-hidden block"
                  aria-hidden="true"
                >
                  <rect
                    x="0"
                    y="0"
                    width={Math.max(0, Math.min(100, j.progress))}
                    height="6"
                    className="fill-accent"
                  />
                </svg>
              </div>
              <span className="col-span-4 text-ink-secondary truncate text-right">{j.message}</span>
            </div>
          ))}
        </div>
      )}

      {verifyBanner && (
        <InlineAlert
          tone={verifyBanner.ok ? "success" : "contradiction"}
          onDismiss={() => setVerifyBanner(null)}
        >
          {verifyBanner.text}
        </InlineAlert>
      )}

      {/* Evidence table directly on one unified surface */}
      <section className="bg-surface border border-border rounded-panel overflow-hidden">
        <div className="px-4 py-3 border-b border-border flex flex-wrap items-center justify-between gap-3">
          <div className="text-cw-14 font-semibold text-ink flex items-center gap-1">
            <span>Evidence inventory ({evidence.length})</span>
            <InfoTip text="Every file is identified by its internal byte signature rather than filename extension alone, and sealed with a SHA-256 checksum." />
          </div>
          {hasFiles && (
            <div className="w-full sm:w-72">
              <label htmlFor="cw-evidence-filter" className="sr-only">
                Filter evidence files
              </label>
              <Input
                id="cw-evidence-filter"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Filter by name, format, hash, or status…"
                className="h-8 text-cw-13"
              />
            </div>
          )}
        </div>

        <DataTableView
          flush
          caption="Uploaded evidence files"
          columns={columns}
          rows={filtered}
          rowKey={(ef) => ef.evidence_id}
          emptyTitle={hasFiles ? "No matching files" : "No evidence uploaded yet"}
          emptyMessage={
            hasFiles
              ? "Clear or change the filter above to view all uploaded files."
              : "Drop files into the upload zone above or click Browse files to seal them in this case."
          }
          emptyAction={
            hasFiles && search ? (
              <Button variant="secondary" size="sm" onClick={() => setSearch("")}>
                Clear filter
              </Button>
            ) : undefined
          }
        />
      </section>
    </div>
  );
};
