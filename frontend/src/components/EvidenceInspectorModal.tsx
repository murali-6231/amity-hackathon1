import React, { useEffect, useState } from "react";
import { ChevronDown, ChevronRight, Download, ShieldAlert, ShieldCheck, X } from "lucide-react";
import { api } from "../api";
import type { EvidenceDetail } from "../types";
import { StatusPill, formatBytes } from "./StatusPill";
import { VideoEvidenceViewer } from "./VideoEvidenceViewer";

interface Props {
  evidenceId: string | null;
  highlightLocation?: string | null;
  onClose: () => void;
}

export const EvidenceInspectorModal: React.FC<Props> = ({ evidenceId, highlightLocation, onClose }) => {
  const [detail, setDetail] = useState<EvidenceDetail | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [showTechnical, setShowTechnical] = useState(false);
  const [hashCheck, setHashCheck] = useState<{ matches: boolean; current_hash: string | null; warning: string | null; legal_note: string } | null>(null);

  useEffect(() => {
    if (!evidenceId) {
      setDetail(null);
      setHashCheck(null);
      return;
    }
    setLoading(true);
    setError(null);
    setHashCheck(null);
    setShowTechnical(false);
    api
      .getEvidenceDetail(evidenceId)
      .then(setDetail)
      .catch((e) => setError(e instanceof Error ? e.message : "Could not load file details"))
      .finally(() => setLoading(false));
  }, [evidenceId]);

  useEffect(() => {
    if (!evidenceId) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [evidenceId, onClose]);

  if (!evidenceId) return null;

  const isImage = detail && ["jpeg", "jpg", "png", "webp", "bmp", "gif"].includes(detail.detected_format);
  const isVideo = detail && ["mp4", "mov", "avi", "mkv", "webm"].includes(detail.detected_format);
  const isMedia = detail && ["wav", "mp3", "m4a", "aac", "ogg", "flac", "mp4", "mov", "avi", "mkv", "webm"].includes(detail.detected_format);
  const txStatus = detail ? String(detail.metadata?.transcription_status || "") : "";
  const txError = detail ? String(detail.metadata?.transcription_error || detail.metadata?.audio_extraction_error || "") : "";
  const txLang = detail ? String(detail.metadata?.transcript_language || detail.metadata?.audio_transcript_language || "") : "";
  const txSegments = (detail && Array.isArray(detail.metadata?.transcript_segments_detail)
    ? detail.metadata.transcript_segments_detail
    : []) as Array<{ start_seconds: number; end_seconds: number; text: string }>;
  const friendlyProcessingStatus = (() => {
    const raw = (detail?.status || "").toLowerCase();
    if (raw.includes("upload") || raw.includes("identif")) return "Pending";
    if (raw.includes("processing fail") || raw.includes("failed")) return "Failed";
    if (raw.includes("processing")) return "Processing";
    if (raw.includes("success")) return "Completed";
    if (raw.includes("partial")) return "Partially analysed";
    if (raw.includes("unsupported")) return "Unsupported format";
    if (raw.includes("corrupt")) return "Corrupted";
    if (raw.includes("encrypt")) return "Encrypted";
    return detail?.status || "Unknown";
  })();
  const hiLine = (() => {
    const m = (highlightLocation || "").match(/line\s+(\d+)/i);
    return m ? parseInt(m[1], 10) : null;
  })();

  const handleVerify = async () => {
    setError(null);
    try {
      const res = await api.verifyHash(evidenceId);
      setHashCheck(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not verify SHA-256 integrity.");
    }
  };

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label={detail?.original_filename ? `Evidence inspector: ${detail.original_filename}` : "Evidence inspector"}
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
      className="fixed inset-0 z-50 flex justify-end bg-black/65 backdrop-blur-xs"
    >
      <div className={`w-full ${isVideo ? "max-w-3xl" : "max-w-2xl"} h-full bg-[#101929] border-l border-[#2d415f] shadow-2xl flex flex-col text-slate-200`}>
        <div className="px-6 py-4 border-b border-[#1f2f47] flex items-start justify-between gap-3 bg-[#0c1320]">
          <div>
            <div className="flex items-center gap-2 flex-wrap">
              <span className="font-mono text-xs px-2 py-0.5 rounded bg-cyan-500/15 border border-cyan-500/35 text-cyan-200">{evidenceId}</span>
              {detail && <StatusPill status={detail.status} />}
              {detail?.is_synthetic && (
                <span className="text-[11px] font-semibold px-2 py-0.5 rounded bg-amber-500/15 border border-amber-500/35 text-amber-200">SYNTHETIC DEMO</span>
              )}
            </div>
            <h2 className="text-base font-semibold text-slate-100 mt-1">{detail?.original_filename || "Loading evidence..."}</h2>
            {highlightLocation && <p className="text-xs text-cyan-300 mt-0.5">Focused Location: {highlightLocation}</p>}
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close evidence inspector"
            title="Close evidence inspector"
            className="p-1.5 rounded-lg hover:bg-[#1f2f47] text-slate-400 hover:text-slate-100"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        <div className="flex-1 overflow-y-auto p-6 space-y-5 text-sm">
          {loading && <p className="text-slate-400 text-xs">Loading evidence details...</p>}
          {error && <div className="p-3 rounded-lg bg-rose-500/15 border border-rose-500/35 text-rose-200 text-xs">{error}</div>}

          {detail && (
            <>
              <div className="p-4 rounded-xl bg-[#0c1320] border border-[#1f2f47] space-y-2">
                <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">What Was Found</div>
                <p className="text-slate-200 font-medium text-xs leading-relaxed">{detail.plain_summary || detail.extraction_summary}</p>
                <div className="flex flex-wrap gap-3 text-xs text-slate-400">
                  <span>Type: <b className="text-slate-200">{detail.detected_format.toUpperCase()}</b></span>
                  <span>Size: <b className="text-slate-200">{formatBytes(detail.file_size)}</b></span>
                  <span>Events found: <b className="text-slate-200">{detail.related_events.length}</b></span>
                  <span>People &amp; Entities: <b className="text-slate-200">{detail.related_entities.length}</b></span>
                </div>
                <div className="flex flex-wrap gap-2 pt-1 text-[11px]">
                  <span className={`px-2 py-0.5 rounded-full border ${detail.pre_hash_verified ? "bg-teal-500/15 text-teal-200 border-teal-500/35" : "bg-slate-800 text-slate-300 border-slate-600/60"}`}>
                    Pre-Analysis SHA-256: {detail.pre_hash_verified ? "Verified" : "Pending"}
                  </span>
                  <span className={`px-2 py-0.5 rounded-full border ${detail.post_hash_verified ? "bg-teal-500/15 text-teal-200 border-teal-500/35" : "bg-slate-800 text-slate-300 border-slate-600/60"}`}>
                    Post-Analysis SHA-256: {detail.post_hash_verified ? "Verified" : "Pending"}
                  </span>
                  <span className="px-2 py-0.5 rounded-full bg-slate-800 text-slate-300 border border-slate-600/60">
                    Stage: {friendlyProcessingStatus}
                  </span>
                  <span className="px-2 py-0.5 rounded-full bg-slate-800 text-slate-300 border border-slate-600/60">
                    Access count: {detail.access_count ?? 0}
                  </span>
                </div>
              </div>

              {isVideo && <VideoEvidenceViewer detail={detail} highlightLocation={highlightLocation} />}

              {isMedia && (
                <div className="p-4 rounded-xl border border-blue-500/30 bg-blue-950/25 space-y-2.5 text-xs">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-semibold text-blue-100">Audio Forensics &amp; Offline Speech Transcript</span>
                    <span
                      className={`px-2 py-0.5 rounded-full text-[10px] font-semibold border ${
                        txStatus === "completed"
                          ? "bg-teal-500/15 text-teal-200 border-teal-500/35"
                          : txStatus === "missing_model_weights" || txStatus === "runtime_missing" || txStatus === "no_speech_detected"
                            ? "bg-amber-500/15 text-amber-200 border-amber-500/35"
                            : txStatus === "transcription_failed" || txStatus === "audio_extraction_failed"
                              ? "bg-rose-500/15 text-rose-200 border-rose-500/35"
                              : "bg-slate-800 text-slate-300 border-slate-600/60"
                      }`}
                    >
                      {txStatus ? txStatus.replace(/_/g, " ").toUpperCase() : "STATUS NOT RECORDED"}
                    </span>
                  </div>
                  <div className="flex flex-wrap gap-3 text-[11px] text-slate-300">
                    <span>Evidence ID: <code className="font-mono text-cyan-300">{detail.evidence_id}</code></span>
                    {txLang && <span>Language: <b className="text-slate-100">{txLang}</b></span>}
                    {Boolean(detail.metadata?.audio_extraction_status) && (
                      <span>Audio track: <b className="text-slate-100">{String(detail.metadata.audio_extraction_status).replace(/_/g, " ")}</b></span>
                    )}
                    {Boolean(detail.metadata?.whisper_model_name) && (
                      <span>Local model: <code className="font-mono">{String(detail.metadata.whisper_model_name)}</code></span>
                    )}
                  </div>
                  {txError && (
                    <div className="p-2.5 rounded-lg bg-[#090f1a] border border-amber-500/40 text-amber-200 text-[11px]">
                      <b>Transcription status detail:</b> {txError}
                    </div>
                  )}
                  {txSegments.length > 0 ? (
                    <div className="bg-[#090f1a] rounded-lg border border-[#1f2f47] divide-y divide-[#1a273d] max-h-56 overflow-y-auto">
                      {txSegments.map((seg, i) => (
                        <div key={i} className="p-2 flex gap-2.5 text-[11px]">
                          <span className="font-mono text-cyan-300 shrink-0">
                            {seg.start_seconds.toFixed(1)}s–{seg.end_seconds.toFixed(1)}s
                          </span>
                          <span className="text-slate-200">{seg.text}</span>
                        </div>
                      ))}
                    </div>
                  ) : !txError ? (
                    <div className="text-[11px] text-slate-400">
                      No local transcript segments stored for this media file yet.
                    </div>
                  ) : null}
                </div>
              )}

              {(detail.error_message || detail.warnings.length > 0 || detail.limitations.length > 0) && (
                <div className="space-y-2 text-xs">
                  {detail.error_message && (
                    <div className="p-3 rounded-lg bg-rose-500/15 border border-rose-500/35 text-rose-200">
                      <b>Issue:</b> {detail.error_message}
                    </div>
                  )}
                  {detail.warnings.map((w, i) => (
                    <div key={i} className="p-3 rounded-lg bg-amber-500/15 border border-amber-500/35 text-amber-200">
                      <b>Note:</b> {w}
                    </div>
                  ))}
                  {detail.limitations.map((l, i) => (
                    <div key={i} className="p-3 rounded-lg bg-[#0c1320] border border-[#1f2f47] text-slate-300">
                      <b>Limitation:</b> {l}
                    </div>
                  ))}
                </div>
              )}

              <div className="flex flex-wrap gap-2">
                <button
                  onClick={handleVerify}
                  className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg text-xs font-medium bg-teal-600 hover:bg-teal-500 text-white"
                >
                  <ShieldCheck className="w-4 h-4" />
                  Verify File Has Not Changed (SHA-256)
                </button>
                <a
                  href={`/api/evidence/${encodeURIComponent(detail.evidence_id)}/download`}
                  className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg text-xs font-medium bg-[#162236] hover:bg-[#1d2e49] text-slate-200 border border-[#2d415f]"
                >
                  <Download className="w-4 h-4" />
                  Download Original File
                </a>
              </div>

              {hashCheck && (
                <div className={`p-3.5 rounded-lg border text-xs space-y-1 ${hashCheck.matches ? "bg-teal-500/15 border-teal-500/35 text-teal-100" : "bg-rose-500/15 border-rose-500/40 text-rose-100"}`}>
                  <div className="font-semibold flex items-center gap-1.5">
                    {hashCheck.matches ? <ShieldCheck className="w-4 h-4 text-teal-300" /> : <ShieldAlert className="w-4 h-4 text-rose-300" />}
                    {hashCheck.matches ? "File integrity verified — matches original SHA-256 fingerprint." : hashCheck.warning}
                  </div>
                  <div className="font-mono text-[11px] break-all">Current SHA-256: {hashCheck.current_hash}</div>
                  <div className="text-[11px] opacity-85">{hashCheck.legal_note}</div>
                </div>
              )}

              {isImage && (
                <div className="border border-[#1f2f47] rounded-xl p-3 bg-[#090f1a]">
                  <img
                    src={`/api/evidence/${encodeURIComponent(detail.evidence_id)}/download?inline=true`}
                    alt={detail.original_filename}
                    className="max-h-60 mx-auto rounded object-contain"
                  />
                </div>
              )}

              {detail.extracted_text && (
                <div className="space-y-1.5">
                  <div className="text-xs font-semibold text-slate-300">
                    Readable Extracted Content {hiLine ? `(Line ${hiLine} highlighted)` : ""}
                  </div>
                  <div className="bg-[#090f1a] border border-[#1f2f47] text-slate-200 rounded-xl p-3 max-h-60 overflow-y-auto font-mono text-[11px] space-y-0.5">
                    {detail.extracted_text.split("\n").slice(0, 200).map((ln, idx) => {
                      const num = idx + 1;
                      return (
                        <div key={num} className={`flex gap-2 px-1 rounded ${hiLine === num ? "bg-cyan-500/25 ring-1 ring-cyan-400/70" : ""}`}>
                          <span className="text-slate-500 w-7 text-right shrink-0">{num}</span>
                          <span className="whitespace-pre-wrap break-all">{ln || " "}</span>
                        </div>
                      );
                    })}
                  </div>
                </div>
              )}

              <div className="border border-[#1f2f47] rounded-xl overflow-hidden">
                <button
                  onClick={() => setShowTechnical((v) => !v)}
                  className="w-full px-4 py-2.5 bg-[#0c1320] hover:bg-[#142034] flex items-center justify-between text-xs font-semibold text-slate-200"
                >
                  <span>Technical &amp; Forensic Details (Hash, Signature, Metadata)</span>
                  {showTechnical ? <ChevronDown className="w-4 h-4" /> : <ChevronRight className="w-4 h-4" />}
                </button>
                {showTechnical && (
                  <div className="p-4 space-y-3 text-xs bg-[#090f1a]">
                    <div>
                      <span className="text-slate-400 block">SHA-256 Fingerprint</span>
                      <span className="font-mono text-[11px] break-all text-cyan-300">{detail.sha256_hash}</span>
                    </div>
                    <div className="grid grid-cols-2 gap-3">
                      <div>
                        <span className="text-slate-400 block">Magic Signature</span>
                        <span className="font-mono text-[11px] text-slate-200">{detail.magic_signature}</span>
                      </div>
                      <div>
                        <span className="text-slate-400 block">Detected MIME / Extractor</span>
                        <span className="font-mono text-[11px] text-slate-200">{detail.detected_mime} · {detail.extraction_method}</span>
                      </div>
                    </div>
                    <div>
                      <span className="text-slate-400 block mb-1">Chain of Custody &amp; Integrity Events</span>
                      <div className="border border-[#1f2f47] rounded-lg divide-y divide-[#1a273d] max-h-40 overflow-y-auto bg-[#0c1320]">
                        {(detail.custody_events || []).map((ce) => (
                          <div key={ce.custody_id} className="p-2 flex items-start justify-between gap-2 text-[11px]">
                            <div>
                              <span className="font-semibold font-mono text-cyan-300">{ce.event_action}</span>
                              <span className="text-slate-400 ml-1.5">by {ce.actor}</span>
                              {ce.notes && <div className="text-slate-300 mt-0.5">{ce.notes}</div>}
                            </div>
                            <span className="font-mono text-slate-500 shrink-0">
                              {ce.created_at ? new Date(ce.created_at).toLocaleTimeString() : ""}
                            </span>
                          </div>
                        ))}
                        {(!detail.custody_events || detail.custody_events.length === 0) && (
                          <div className="p-2 text-slate-500">No custody events logged yet.</div>
                        )}
                      </div>
                    </div>
                    <div>
                      <span className="text-slate-400 block mb-1">Raw Metadata</span>
                      <pre className="p-2.5 rounded bg-[#0c1320] border border-[#1f2f47] font-mono text-[11px] text-slate-200 overflow-x-auto max-h-40">
                        {JSON.stringify(detail.metadata, null, 2)}
                      </pre>
                    </div>
                  </div>
                )}
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
};
