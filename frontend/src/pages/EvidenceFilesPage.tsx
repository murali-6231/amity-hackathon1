import React, { useEffect, useRef, useState } from "react";
import { AlertTriangle, ChevronDown, ChevronRight, Eye, FolderUp, Play, ShieldCheck, UploadCloud } from "lucide-react";
import { api } from "../api";
import { InfoTip } from "../components/InfoTip";
import { StatusPill, formatBytes } from "../components/StatusPill";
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

export const EvidenceFilesPage: React.FC<Props> = ({ activeCase, evidence, onRefresh, onOpenEvidence }) => {
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const folderInputRef = useRef<HTMLInputElement | null>(null);
  const [dragOver, setDragOver] = useState(false);
  const [uploadPct, setUploadPct] = useState<number | null>(null);
  const [uploadErrors, setUploadErrors] = useState<Array<{ filename: string; error: string }>>([]);
  const [analyzing, setAnalyzing] = useState(false);
  const [jobs, setJobs] = useState<CaseJobItem[]>([]);
  const [showSupported, setShowSupported] = useState(false);
  const [search, setSearch] = useState("");
  const [verifyBanner, setVerifyBanner] = useState<string | null>(null);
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

  const syncJobsAndEvidence = async (forceRefresh = false, caseIdSnapshot = activeCaseIdRef.current): Promise<number> => {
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
      const terminalChanged = lastTerminalSigRef.current !== null && termSig !== lastTerminalSigRef.current;
      lastTerminalSigRef.current = termSig;
      setJobs(active);

      let refreshedList: EvidenceItem[] | null | void = undefined;
      if (shouldForce || active.length > 0 || prevActive > 0 || terminalChanged || hasProcessingEvidenceRef.current) {
        refreshedList = await onRefreshRef.current();
      }
      if (!isMountedRef.current || activeCaseIdRef.current !== targetCaseId) return 0;
      const stillProcessing = Array.isArray(refreshedList)
        ? refreshedList.some((e) => e.status === "Processing")
        : hasProcessingEvidenceRef.current;
      if (active.length === 0 && !actionInFlightRef.current && !stillProcessing && refreshedList !== null) {
        setAnalyzing(false);
      }
      return active.length;
    } finally {
      pollInFlightRef.current = false;
      if (isMountedRef.current && pendingForceRefreshRef.current && activeCaseIdRef.current === caseIdSnapshot) {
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
        setUploadErrors([{ filename: "Upload Batch", error: err instanceof Error ? err.message : "Upload failed" }]);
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
        setUploadErrors([{ filename: "Analysis", error: err instanceof Error ? err.message : "Could not start evidence analysis." }]);
      }
    }
  };

  const handleQuickVerify = async (eid: string) => {
    try {
      const res = await api.verifyHash(eid);
      setVerifyBanner(res.matches ? `${eid}: File integrity verified (matches original SHA-256).` : `${eid}: WARNING — ${res.warning}`);
    } catch (err) {
      setUploadErrors([{ filename: eid, error: err instanceof Error ? err.message : "SHA-256 verification request failed." }]);
    }
  };

  const pendingCount = evidence.filter((f) => f.status === "Uploaded" || f.status === "Identified").length;
  const filtered = evidence.filter((ef) => {
    if (!search.trim()) return true;
    const q = search.toLowerCase();
    return ef.original_filename.toLowerCase().includes(q) || ef.detected_format.toLowerCase().includes(q) || ef.status.toLowerCase().includes(q) || ef.sha256_hash.toLowerCase().includes(q);
  });

  return (
    <div className="space-y-6">
      {/* Upload Area */}
      <div className="bg-[#101929] rounded-2xl border border-[#1f2f47] p-6 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-lg font-bold text-slate-100">Evidence Vault — Upload &amp; Analyse</h1>
            <p className="text-xs text-slate-400">
              Original files are sealed in your local Evidence Vault with SHA-256 fingerprints. Analysis always runs on separate working copies.
            </p>
          </div>
          {evidence.length > 0 && (
            <button
              onClick={handleAnalyzeClick}
              disabled={analyzing || jobs.length > 0 || hasProcessingEvidence}
              className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl text-sm font-semibold bg-teal-600 hover:bg-teal-500 text-white disabled:opacity-50"
            >
              <Play className="w-4 h-4" />
              {analyzing || jobs.length > 0 || hasProcessingEvidence
                ? "Analysing Evidence..."
                : pendingCount > 0
                ? `Analyse Evidence (${pendingCount} Waiting)`
                : "Re-analyse All Evidence"}
            </button>
          )}
        </div>

        <div
          onDragOver={(e) => { e.preventDefault(); setDragOver(true); }}
          onDragLeave={() => setDragOver(false)}
          onDrop={(e) => { e.preventDefault(); setDragOver(false); handleUpload(e.dataTransfer.files, false); }}
          className={`rounded-2xl border-2 border-dashed p-8 text-center transition ${
            dragOver ? "border-cyan-400 bg-cyan-950/30" : "border-[#2d415f] bg-[#090f1a]/70"
          }`}
        >
          <UploadCloud className="w-10 h-10 text-cyan-400 mx-auto mb-2" />
          <div className="text-base font-semibold text-slate-100">
            Drag and drop your evidence here or Browse Files
          </div>
          <p className="text-xs text-slate-400 mt-1 max-w-xl mx-auto">
            Upload chats, call logs, spreadsheets, GPS CSVs, photos, PDFs, Word/Excel/PowerPoint files, emails, audio, video, SQLite databases, archives, or unknown files together.
          </p>

          <input ref={fileInputRef} type="file" multiple className="hidden" onChange={(e) => handleUpload(e.target.files, false)} />
          <input ref={folderInputRef} type="file" multiple className="hidden" onChange={(e) => handleUpload(e.target.files, false)} />

          <div className="flex flex-wrap items-center justify-center gap-3 mt-4">
            <button
              type="button"
              onClick={() => fileInputRef.current?.click()}
              className="px-4 py-2 rounded-xl text-xs font-semibold bg-cyan-600 hover:bg-cyan-500 text-white"
            >
              Browse Files
            </button>
            <button
              type="button"
              onClick={() => folderInputRef.current?.click()}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl text-xs font-semibold bg-[#162236] hover:bg-[#1e2f4b] text-slate-200 border border-[#2d415f]"
            >
              <FolderUp className="w-4 h-4" />
              Browse Folder
            </button>
          </div>

          {uploadPct !== null && (
            <div className="mt-4 max-w-md mx-auto">
              <div className="flex justify-between text-xs text-cyan-300 mb-1 font-medium">
                <span>Saving safely to local vault &amp; verifying file type...</span>
                <span>{uploadPct}%</span>
              </div>
              <div className="h-2 bg-[#162236] rounded-full overflow-hidden">
                <div className="h-full bg-cyan-500 transition-all" style={{ width: `${uploadPct}%` }} />
              </div>
            </div>
          )}
        </div>

        {/* Supported Formats Accordion */}
        <div>
          <button
            type="button"
            onClick={() => setShowSupported((v) => !v)}
            className="inline-flex items-center gap-1 text-xs font-medium text-slate-400 hover:text-cyan-300"
          >
            {showSupported ? <ChevronDown className="w-3.5 h-3.5" /> : <ChevronRight className="w-3.5 h-3.5" />}
            What formats are supported and what happens to unknown or damaged files?
          </button>
          {showSupported && (
            <div className="mt-2 p-4 rounded-xl bg-[#0c1320] border border-[#1f2f47] text-xs text-slate-300 grid grid-cols-1 md:grid-cols-2 gap-3">
              <div>
                <b className="text-slate-100">Fully Supported Content &amp; Metadata:</b> TXT, WhatsApp chats, CSV/TSV (CDR/GPS), JSON (Takeout/Telegram), XML/SMS, HTML, Markdown, LOG, YAML, VCF contacts, ICS calendars, PDF, DOCX, XLSX, XLS, PPTX, RTF, JPG/PNG/WEBP/TIFF/BMP/HEIC (EXIF &amp; GPS), EML/MBOX/MSG emails, ZIP/TAR/GZ archives, and SQLite / browser history databases.
              </div>
              <div>
                <b className="text-slate-100">Partial / Honest Handling:</b> Audio (WAV/MP3/M4A/AAC/OGG/FLAC) and Video (MP4/MOV/AVI/MKV/WEBM) extract metadata and timestamps (transcription/OCR need optional local Whisper/Tesseract). Legacy .DOC extracts metadata and heuristic text. Unknown, encrypted, empty, or corrupted files are safely hashed and flagged without stopping other files.
              </div>
            </div>
          )}
        </div>

        {uploadErrors.length > 0 && (
          <div className="p-3 rounded-xl bg-rose-950/50 border border-rose-500/40 text-xs text-rose-200 space-y-1">
            <b>Some files could not be uploaded:</b>
            {uploadErrors.map((e, idx) => (
              <div key={idx}>{e.filename}: {e.error}</div>
            ))}
          </div>
        )}

        {jobs.length > 0 && (
          <div className="p-3.5 rounded-xl bg-blue-950/35 border border-blue-500/35 text-xs space-y-2">
            <div className="font-semibold text-blue-200">Analysing {jobs.length} file(s)...</div>
            {jobs.map((j) => (
              <div key={j.job_id} className="flex items-center gap-3">
                <span className="font-mono text-cyan-300 w-28 truncate">{j.evidence_id}</span>
                <div className="flex-1 h-1.5 bg-[#090f1a] rounded-full overflow-hidden">
                  <div className="h-full bg-cyan-500" style={{ width: `${j.progress}%` }} />
                </div>
                <span className="text-slate-300 w-44 truncate">{j.message}</span>
              </div>
            ))}
          </div>
        )}

        {verifyBanner && (
          <div className="p-3 rounded-xl bg-teal-950/45 border border-teal-500/40 text-xs text-teal-100 font-medium">
            {verifyBanner}
          </div>
        )}
      </div>

      {/* Evidence Inventory */}
      <div className="bg-[#101929] rounded-2xl border border-[#1f2f47] overflow-hidden">
        <div className="px-5 py-4 border-b border-[#1f2f47] flex flex-wrap items-center justify-between gap-3">
          <div className="font-semibold text-sm text-slate-100">
            Uploaded Evidence Inventory ({evidence.length})
            <InfoTip text="Every file is identified by its real internal signature (magic bytes), not just its filename extension, and given a unique SHA-256 fingerprint." />
          </div>
          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Filter files by name, format, or status..."
            className="px-3 py-1.5 text-xs cw-input-dark w-64"
          />
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="bg-[#142034] text-slate-400 uppercase text-[10px] border-b border-[#1f2f47]">
              <tr>
                <th className="px-4 py-3">File Name</th>
                <th className="px-4 py-3">Format &amp; Size</th>
                <th className="px-4 py-3">SHA-256 Fingerprint</th>
                <th className="px-4 py-3">Status</th>
                <th className="px-4 py-3">What Was Found</th>
                <th className="px-4 py-3 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#1a273d]">
              {filtered.map((ef) => (
                <tr key={ef.evidence_id} className="hover:bg-[#121d30]">
                  <td className="px-4 py-3">
                    <div className="font-semibold text-slate-100 flex items-center gap-1.5">
                      <span>{ef.original_filename}</span>
                      {ef.extension_mismatch && (
                        <span title="Extension does not match actual file signature" className="text-rose-400">
                          <AlertTriangle className="w-3.5 h-3.5" />
                        </span>
                      )}
                      {ef.is_duplicate_of && (
                        <span className="text-[10px] px-1.5 py-0.5 rounded bg-amber-500/15 border border-amber-500/35 text-amber-200">Duplicate</span>
                      )}
                    </div>
                    <div className="text-[11px] text-slate-400 font-mono">
                      {ef.evidence_id}{ef.original_relative_path !== ef.original_filename ? ` · ${ef.original_relative_path}` : ""}
                    </div>
                  </td>
                  <td className="px-4 py-3 whitespace-nowrap text-slate-300">
                    <span className="font-semibold text-slate-100">{ef.detected_format.toUpperCase()}</span> · {formatBytes(ef.file_size)}
                  </td>
                  <td className="px-4 py-3 font-mono text-[11px] text-slate-400" title={ef.sha256_hash}>
                    {ef.sha256_hash.slice(0, 12)}...
                  </td>
                  <td className="px-4 py-3 whitespace-nowrap">
                    <StatusPill status={ef.status} />
                  </td>
                  <td className="px-4 py-3 text-slate-300 max-w-xs">
                    <div className="line-clamp-2">{ef.error_message || ef.plain_summary || ef.extraction_summary}</div>
                  </td>
                  <td className="px-4 py-3 text-right whitespace-nowrap">
                    <div className="inline-flex gap-1.5">
                      <button
                        onClick={() => handleQuickVerify(ef.evidence_id)}
                        className="p-1.5 rounded-lg border border-[#2d415f] bg-[#162236] hover:bg-teal-950/50 hover:border-teal-500/40 text-teal-300"
                        title="Verify SHA-256 integrity"
                      >
                        <ShieldCheck className="w-4 h-4" />
                      </button>
                      <button
                        onClick={() => onOpenEvidence(ef.evidence_id)}
                        className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/35 text-cyan-200 font-medium"
                      >
                        <Eye className="w-3.5 h-3.5" />
                        Inspect
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {filtered.length === 0 && (
            <div className="p-8 text-center text-xs text-slate-500">
              {evidence.length === 0 ? "No evidence files uploaded yet. Drop files above to start." : "No files match your filter."}
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
