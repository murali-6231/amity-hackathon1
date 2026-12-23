import React, { useEffect, useMemo, useState } from "react";
import {
  AlertTriangle,
  ChevronLeft,
  ChevronRight,
  Clock,
  Film,
  ImageOff,
  Maximize2,
  ScanText,
  X,
} from "lucide-react";
import { api } from "../api";
import type { EvidenceDetail, VideoSampledFrame } from "../types";
import { StatusPill, formatBytes } from "./StatusPill";

interface Props {
  detail: EvidenceDetail;
  highlightLocation?: string | null;
}

function fmtDuration(sec: unknown): string {
  const n = typeof sec === "number" ? sec : Number(sec);
  if (!Number.isFinite(n) || n <= 0) return "Unavailable";
  return `${n.toFixed(2)} s`;
}

function fmtFrameStatus(status: string): { label: string; cls: string } {
  const s = (status || "").toLowerCase();
  if (s === "completed") return { label: "Completed", cls: "bg-teal-500/15 text-teal-200 border-teal-500/35" };
  if (s === "partial") return { label: "Partial Extraction", cls: "bg-amber-500/15 text-amber-200 border-amber-500/35" };
  if (s === "failed") return { label: "Extraction Failed", cls: "bg-rose-500/15 text-rose-200 border-rose-500/35" };
  if (s === "unsupported_codec") return { label: "Unsupported Codec", cls: "bg-orange-500/15 text-orange-200 border-orange-500/35" };
  if (s === "skipped_no_video_stream") return { label: "No Video Stream", cls: "bg-slate-700/40 text-slate-300 border-slate-500/40" };
  if (s === "ffmpeg_missing") return { label: "FFmpeg Missing", cls: "bg-amber-500/15 text-amber-200 border-amber-500/35" };
  return { label: status ? status.replace(/_/g, " ") : "Unavailable", cls: "bg-slate-700/40 text-slate-300 border-slate-500/40" };
}

function fmtOcrBadge(status?: string): { label: string; cls: string } {
  const s = (status || "").toLowerCase();
  if (s === "text_extracted") return { label: "Text Extracted", cls: "bg-teal-500/15 text-teal-200 border-teal-500/35" };
  if (s === "no_text_detected") return { label: "No Text Detected", cls: "bg-slate-700/40 text-slate-300 border-slate-500/40" };
  if (s === "ocr_failed") return { label: "OCR Failed", cls: "bg-rose-500/15 text-rose-200 border-rose-500/35" };
  if (s === "ocr_unavailable") return { label: "OCR Skipped", cls: "bg-amber-500/15 text-amber-200 border-amber-500/35" };
  return { label: status ? status.replace(/_/g, " ") : "Not Run", cls: "bg-slate-700/40 text-slate-300 border-slate-500/40" };
}

export const VideoEvidenceViewer: React.FC<Props> = ({ detail, highlightLocation }) => {
  const md = (detail.metadata || {}) as Record<string, unknown>;
  const frames = useMemo<VideoSampledFrame[]>(() => {
    const raw = md.sampled_frames;
    if (!Array.isArray(raw)) return [];
    return raw.filter((item): item is VideoSampledFrame => Boolean(item && typeof item === "object" && "frame_file" in item));
  }, [md.sampled_frames]);

  const [selectedIdx, setSelectedIdx] = useState(0);
  const [previewOpen, setPreviewOpen] = useState(false);
  const [brokenImages, setBrokenImages] = useState<Record<string, boolean>>({});
  const [loadedImages, setLoadedImages] = useState<Record<string, boolean>>({});

  useEffect(() => {
    setBrokenImages({});
    setLoadedImages({});
    setPreviewOpen(false);
    if (frames.length === 0) {
      setSelectedIdx(0);
      return;
    }
    const loc = highlightLocation || "";
    const idxMatch = loc.match(/frame\s*#(\d+)/i);
    if (idxMatch) {
      const targetNum = parseInt(idxMatch[1], 10);
      const found = frames.findIndex((f) => f.frame_index === targetNum);
      if (found >= 0) {
        setSelectedIdx(found);
        return;
      }
    }
    const tsMatch = loc.match(/@(\d+(?:\.\d+)?)s/i);
    if (tsMatch) {
      const targetTs = parseFloat(tsMatch[1]);
      const found = frames.findIndex((f) => Math.abs((f.video_timestamp_seconds ?? f.offset_seconds) - targetTs) <= 0.05);
      if (found >= 0) {
        setSelectedIdx(found);
        return;
      }
    }
    setSelectedIdx(0);
  }, [detail.evidence_id, highlightLocation, frames.length]);

  useEffect(() => {
    if (!previewOpen || frames.length === 0) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setPreviewOpen(false);
      if (e.key === "ArrowLeft") setSelectedIdx((i) => Math.max(0, i - 1));
      if (e.key === "ArrowRight") setSelectedIdx((i) => Math.min(frames.length - 1, i + 1));
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [previewOpen, frames.length]);

  const activeFrame = frames[selectedIdx] || null;
  const frameStatusStr = String(md.frame_extraction_status || "");
  const frameBadge = fmtFrameStatus(frameStatusStr);
  const frameErrors = Array.isArray(md.frame_extraction_errors) ? md.frame_extraction_errors.map(String) : [];
  const unsupportedCodec = md.unsupported_codec_details ? String(md.unsupported_codec_details) : "";
  const ffprobeError = md.ffprobe_error ? String(md.ffprobe_error) : "";
  const ocrSummary = String(md.ocr_status_summary || "");
  const ocrSummaryBadge = fmtOcrBadge(ocrSummary === "partial_ocr_failure" ? "ocr_failed" : ocrSummary);

  const width = md.width != null ? String(md.width) : null;
  const height = md.height != null ? String(md.height) : null;
  const resolution = width && height ? `${width} × ${height}` : "Unavailable";
  const fpsVal = md.frame_rate_fps != null ? `${md.frame_rate_fps} fps` : md.frame_rate ? String(md.frame_rate) : "Unavailable";
  const codecVal = md.codec ? String(md.codec) : md.codec_tag_string ? `Unknown (${String(md.codec_tag_string)})` : "Unavailable";
  const containerVal = md.container_format ? String(md.container_format) : detail.detected_format.toUpperCase();
  const hasAudioLabel =
    md.has_audio_stream === true
      ? `Yes${md.audio_codec ? ` (${String(md.audio_codec)})` : ""}`
      : md.has_audio_stream === false
        ? "No audio track"
        : "Unavailable";
  const creationTime = md.creation_time ? String(md.creation_time) : null;
  const creationSource = md.creation_time_source ? String(md.creation_time_source).replace(/_/g, " ") : "container metadata";

  const framesAttempted = typeof md.frames_attempted === "number" ? md.frames_attempted : frames.length;
  const framesExtracted = typeof md.frames_extracted === "number" ? md.frames_extracted : frames.length;
  const framesFailed = typeof md.frames_failed === "number" ? md.frames_failed : frameErrors.length;
  const dupFrames = typeof md.duplicate_frames_count === "number" ? md.duplicate_frames_count : 0;

  const isCorrupted = detail.status.toLowerCase().includes("corrupt");
  const isUnsupported = detail.status.toLowerCase().includes("unsupported") || frameStatusStr === "unsupported_codec";
  const isFailed = !isCorrupted && !isUnsupported && (detail.status.toLowerCase().includes("failed") || frameStatusStr === "failed");
  const noVideoStream = md.has_video_stream === false || frameStatusStr === "skipped_no_video_stream";

  return (
    <div className="space-y-4 text-xs text-slate-200">
      {/* Video Metadata Card */}
      <div className="p-4 rounded-xl border border-[#1f2f47] bg-[#0c1320] space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2 font-semibold text-slate-100">
            <Film className="w-4 h-4 text-cyan-400" />
            <span>Video Information &amp; Stream Metadata</span>
          </div>
          <div className="flex items-center gap-1.5 flex-wrap">
            <StatusPill status={detail.status} />
            <span className={`px-2 py-0.5 rounded-full text-[11px] font-medium border ${frameBadge.cls}`}>
              Frames: {frameBadge.label}
            </span>
          </div>
        </div>

        <div className="grid grid-cols-2 sm:grid-cols-3 gap-2.5 text-[11px]">
          <div className="p-2 rounded-lg bg-[#090f1a] border border-[#1f2f47]">
            <div className="text-slate-400">Original Filename</div>
            <div className="font-semibold text-slate-100 break-all">{detail.original_filename}</div>
          </div>
          <div className="p-2 rounded-lg bg-[#090f1a] border border-[#1f2f47]">
            <div className="text-slate-400">File Size</div>
            <div className="font-semibold text-slate-100">{formatBytes(detail.file_size)}</div>
          </div>
          <div className="p-2 rounded-lg bg-[#090f1a] border border-[#1f2f47]">
            <div className="text-slate-400">Container Format</div>
            <div className="font-semibold text-slate-100 truncate" title={containerVal}>{containerVal}</div>
          </div>
          <div className="p-2 rounded-lg bg-[#090f1a] border border-[#1f2f47]">
            <div className="text-slate-400">Video Codec</div>
            <div className="font-mono font-semibold text-cyan-200">{codecVal}</div>
          </div>
          <div className="p-2 rounded-lg bg-[#090f1a] border border-[#1f2f47]">
            <div className="text-slate-400">Duration</div>
            <div className="font-semibold text-slate-100">{fmtDuration(md.duration_seconds)}</div>
          </div>
          <div className="p-2 rounded-lg bg-[#090f1a] border border-[#1f2f47]">
            <div className="text-slate-400">Resolution / FPS</div>
            <div className="font-semibold text-slate-100">{resolution} · {fpsVal}</div>
          </div>
          <div className="p-2 rounded-lg bg-[#090f1a] border border-[#1f2f47]">
            <div className="text-slate-400">Audio Stream</div>
            <div className="font-semibold text-slate-100">{hasAudioLabel}</div>
          </div>
          <div className="p-2 rounded-lg bg-[#090f1a] border border-[#1f2f47] col-span-2">
            <div className="text-slate-400">SHA-256 Hash</div>
            <div className="font-mono text-[10px] text-cyan-300 break-all">{detail.sha256_hash}</div>
          </div>
        </div>

        <div className={`p-2.5 rounded-lg border text-[11px] flex flex-wrap items-start justify-between gap-2 ${creationTime ? "bg-amber-950/25 border-amber-500/35 text-amber-100" : "bg-[#090f1a] border-[#1f2f47] text-slate-400"}`}>
          <div>
            <span className="font-semibold">Creation Metadata: </span>
            {creationTime ? <span className="font-mono">{creationTime}</span> : <span>No embedded creation timestamp recorded in video container.</span>}
            {creationTime && (
              <div className="text-[10px] mt-0.5 text-amber-300">
                Source: {creationSource}. Embedded file/container metadata only — NOT verified incident time.
              </div>
            )}
          </div>
          {creationTime && (
            <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-amber-500/15 text-amber-200 border border-amber-500/35 shrink-0">
              Metadata Only
            </span>
          )}
        </div>

        <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-center">
          <div className="p-2 rounded-lg bg-[#090f1a] border border-[#1f2f47]">
            <div className="text-base font-bold font-mono text-slate-100">{framesAttempted}</div>
            <div className="text-[10px] text-slate-400">Attempted</div>
          </div>
          <div className="p-2 rounded-lg bg-teal-950/25 border border-teal-500/30">
            <div className="text-base font-bold font-mono text-teal-300">{framesExtracted}</div>
            <div className="text-[10px] text-teal-200">Extracted</div>
          </div>
          <div className={`p-2 rounded-lg border ${framesFailed > 0 ? "bg-rose-950/30 border-rose-500/35" : "bg-[#090f1a] border-[#1f2f47]"}`}>
            <div className={`text-base font-bold font-mono ${framesFailed > 0 ? "text-rose-300" : "text-slate-200"}`}>{framesFailed}</div>
            <div className={`text-[10px] ${framesFailed > 0 ? "text-rose-300" : "text-slate-400"}`}>Failed</div>
          </div>
          <div className="p-2 rounded-lg bg-[#090f1a] border border-[#1f2f47]">
            <div className="text-base font-bold font-mono text-slate-200">{dupFrames}</div>
            <div className="text-[10px] text-slate-400">Duplicate Content</div>
          </div>
        </div>
      </div>

      {/* Diagnostic Banners */}
      {(isCorrupted || isUnsupported || isFailed || noVideoStream || frameStatusStr === "ffmpeg_missing" || frameStatusStr === "partial" || frameErrors.length > 0 || ffprobeError) && (
        <div className="space-y-1.5">
          {isCorrupted && (
            <div className="p-3 rounded-lg bg-rose-950/40 border border-rose-500/40 text-rose-200 flex items-start gap-2">
              <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5 text-rose-300" />
              <div><b>Corrupted Video:</b> {detail.error_message || "Video container could not be parsed cleanly. Original file remains sealed in the vault."}</div>
            </div>
          )}
          {isUnsupported && (
            <div className="p-3 rounded-lg bg-orange-950/35 border border-orange-500/40 text-orange-200 flex items-start gap-2">
              <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5 text-orange-300" />
              <div><b>Unsupported Codec:</b> {unsupportedCodec || detail.error_message || "Installed FFmpeg decoders cannot decode this codec."}</div>
            </div>
          )}
          {isFailed && (
            <div className="p-3 rounded-lg bg-rose-950/40 border border-rose-500/40 text-rose-200 flex items-start gap-2">
              <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5 text-rose-300" />
              <div><b>Video Extraction Failed:</b> {detail.error_message || "Video frames could not be extracted cleanly. Original file remains preserved in the vault."}</div>
            </div>
          )}
          {noVideoStream && !isCorrupted && !isUnsupported && (
            <div className="p-3 rounded-lg bg-[#090f1a] border border-[#2d415f] text-slate-200">
              <b>Missing Video Stream:</b> No decodable video track was found in this container; frame extraction was skipped.
            </div>
          )}
          {frameStatusStr === "ffmpeg_missing" && (
            <div className="p-3 rounded-lg bg-amber-950/30 border border-amber-500/35 text-amber-200">
              <b>FFmpeg Unavailable:</b> Frame sampling could not run because FFmpeg is missing in this environment.
            </div>
          )}
          {frameStatusStr === "partial" && (
            <div className="p-3 rounded-lg bg-amber-950/30 border border-amber-500/35 text-amber-200">
              <b>Partial Frame Extraction:</b> {framesExtracted} of {framesAttempted} frame(s) were extracted; remaining frame errors are preserved below.
            </div>
          )}
          {ffprobeError && (
            <div className="p-2.5 rounded-lg bg-rose-950/35 border border-rose-500/35 text-rose-200 text-[11px] break-words">
              <b>FFprobe detail:</b> {ffprobeError}
            </div>
          )}
          {frameErrors.length > 0 && (
            <div className="p-2.5 rounded-lg bg-rose-950/35 border border-rose-500/35 text-rose-200 text-[11px] space-y-1 max-h-32 overflow-y-auto">
              <div className="font-semibold">Frame Extraction Error(s) ({frameErrors.length}):</div>
              {frameErrors.map((err, i) => (
                <div key={i} className="font-mono text-[10px] break-words">• {err}</div>
              ))}
            </div>
          )}
        </div>
      )}

      {/* Extracted Frames Viewer */}
      <div className="p-4 rounded-xl border border-[#1f2f47] bg-[#0c1320] space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="font-semibold text-slate-100">Extracted Video Frames ({frames.length})</div>
          {activeFrame && frames.length > 1 && (
            <div className="inline-flex items-center gap-1">
              <button
                type="button"
                disabled={selectedIdx <= 0}
                onClick={() => setSelectedIdx((i) => Math.max(0, i - 1))}
                className="p-1 rounded border border-[#2d415f] bg-[#162236] hover:bg-[#1e2f4b] disabled:opacity-40"
                title="Previous frame"
              >
                <ChevronLeft className="w-3.5 h-3.5" />
              </button>
              <span className="px-1.5 text-[11px] font-mono text-slate-300">
                #{activeFrame.frame_index} ({selectedIdx + 1}/{frames.length})
              </span>
              <button
                type="button"
                disabled={selectedIdx >= frames.length - 1}
                onClick={() => setSelectedIdx((i) => Math.min(frames.length - 1, i + 1))}
                className="p-1 rounded border border-[#2d415f] bg-[#162236] hover:bg-[#1e2f4b] disabled:opacity-40"
                title="Next frame"
              >
                <ChevronRight className="w-3.5 h-3.5" />
              </button>
            </div>
          )}
        </div>

        {frames.length === 0 ? (
          <div className="p-6 rounded-lg bg-[#090f1a] border border-dashed border-[#2d415f] text-center text-slate-400">
            No extracted video frames are available for this file.
            {frameStatusStr && <div className="text-[11px] mt-1">Status: <code>{frameStatusStr}</code></div>}
          </div>
        ) : (
          <>
            {activeFrame && (() => {
              const url = api.getVideoFrameUrl(detail.evidence_id, activeFrame.frame_file);
              const isBroken = Boolean(brokenImages[activeFrame.frame_file]);
              const isLoaded = Boolean(loadedImages[activeFrame.frame_file]);
              const ocrBadge = fmtOcrBadge(activeFrame.ocr_status);
              const ts = activeFrame.video_timestamp_seconds ?? activeFrame.offset_seconds;
              return (
                <div className="rounded-xl border border-[#1f2f47] bg-[#090f1a] p-3 space-y-2.5">
                  <div className="relative bg-black rounded-lg overflow-hidden min-h-[180px] flex items-center justify-center">
                    {!isBroken && !isLoaded && (
                      <div className="absolute inset-0 flex items-center justify-center text-[11px] text-slate-400">
                        Loading frame #{activeFrame.frame_index}...
                      </div>
                    )}
                    {isBroken ? (
                      <div className="p-6 text-center text-slate-300 space-y-1">
                        <ImageOff className="w-6 h-6 mx-auto text-slate-500" />
                        <div className="text-xs font-medium">Frame image unavailable (missing or failed to load)</div>
                        <div className="font-mono text-[10px] text-slate-500">{activeFrame.frame_file}</div>
                      </div>
                    ) : (
                      <img
                        src={url}
                        alt={`${detail.original_filename} frame #${activeFrame.frame_index} at ${ts.toFixed(2)}s`}
                        onLoad={() => setLoadedImages((m) => ({ ...m, [activeFrame.frame_file]: true }))}
                        onError={() => setBrokenImages((m) => ({ ...m, [activeFrame.frame_file]: true }))}
                        className="max-h-72 w-full object-contain"
                      />
                    )}
                    {!isBroken && (
                      <button
                        type="button"
                        onClick={() => setPreviewOpen(true)}
                        className="absolute top-2 right-2 p-1.5 rounded-lg bg-[#090f1a]/80 hover:bg-[#162236] border border-[#2d415f] text-slate-100"
                        title="Open full-size frame preview"
                      >
                        <Maximize2 className="w-3.5 h-3.5" />
                      </button>
                    )}
                  </div>

                  <div className="flex flex-wrap items-center justify-between gap-2 text-[11px]">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-semibold text-slate-100">Frame #{activeFrame.frame_index}</span>
                      <span className="inline-flex items-center gap-1 font-mono text-cyan-200 bg-cyan-500/15 border border-cyan-500/35 px-1.5 py-0.5 rounded">
                        <Clock className="w-3 h-3" /> {ts.toFixed(2)}s
                      </span>
                      <span className="px-1.5 py-0.5 rounded bg-teal-500/15 text-teal-200 border border-teal-500/35">
                        {activeFrame.extraction_status || "extracted"}
                      </span>
                      {activeFrame.duplicate_of_frame_index != null && (
                        <span className="px-1.5 py-0.5 rounded bg-amber-500/15 text-amber-200 border border-amber-500/35">
                          Duplicate of #{activeFrame.duplicate_of_frame_index}
                        </span>
                      )}
                    </div>
                    <span className={`px-2 py-0.5 rounded-full text-[10px] font-semibold border ${ocrBadge.cls}`}>
                      OCR: {ocrBadge.label}
                    </span>
                  </div>

                  <div className="flex flex-wrap gap-x-4 gap-y-1 text-[10px] text-slate-400 font-mono">
                    <span>File: {activeFrame.frame_file}</span>
                    {activeFrame.frame_sha256 && <span>SHA-256: {activeFrame.frame_sha256}...</span>}
                    {activeFrame.frame_size_bytes != null && <span>{formatBytes(activeFrame.frame_size_bytes)}</span>}
                    {activeFrame.ocr_engine && <span>Engine: {activeFrame.ocr_engine}</span>}
                    {activeFrame.ocr_confidence != null && <span>OCR conf: {(activeFrame.ocr_confidence * 100).toFixed(1)}%</span>}
                  </div>

                  {activeFrame.ocr_status === "ocr_failed" && (
                    <div className="p-2 rounded bg-rose-950/35 border border-rose-500/35 text-rose-200 text-[11px]">
                      <b>OCR Error (frame itself was extracted safely):</b> {activeFrame.ocr_error || "OCR processing failed."}
                    </div>
                  )}
                  {activeFrame.ocr_status === "text_extracted" && activeFrame.ocr_text && (
                    <div className="p-2.5 rounded bg-[#0c1320] border border-[#1f2f47] space-y-1">
                      <div className="text-[10px] font-semibold text-amber-300">
                        Machine OCR Output — Unverified (requires investigator review)
                      </div>
                      <pre className="whitespace-pre-wrap font-mono text-[11px] text-slate-200">{activeFrame.ocr_text}</pre>
                    </div>
                  )}
                  {activeFrame.ocr_status === "no_text_detected" && (
                    <div className="text-[11px] text-slate-400">OCR ran on this frame and detected no readable text.</div>
                  )}
                  {activeFrame.ocr_status === "ocr_unavailable" && (
                    <div className="text-[11px] text-amber-300">OCR was skipped because no local OCR engine is available.</div>
                  )}
                </div>
              );
            })()}

            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 max-h-60 overflow-y-auto pr-0.5">
              {frames.map((fr, idx) => {
                const url = api.getVideoFrameUrl(detail.evidence_id, fr.frame_file);
                const selected = idx === selectedIdx;
                const broken = Boolean(brokenImages[fr.frame_file]);
                const ts = fr.video_timestamp_seconds ?? fr.offset_seconds;
                const ob = fmtOcrBadge(fr.ocr_status);
                return (
                  <button
                    key={fr.frame_file}
                    type="button"
                    onClick={() => setSelectedIdx(idx)}
                    className={`text-left rounded-lg border overflow-hidden transition bg-[#090f1a] ${
                      selected ? "border-cyan-400 ring-2 ring-cyan-500/30" : "border-[#1f2f47] hover:border-cyan-500/50"
                    }`}
                  >
                    <div className="h-16 bg-black flex items-center justify-center overflow-hidden">
                      {broken ? (
                        <ImageOff className="w-4 h-4 text-slate-500" />
                      ) : (
                        <img
                          src={url}
                          alt={`Frame #${fr.frame_index}`}
                          onError={() => setBrokenImages((m) => ({ ...m, [fr.frame_file]: true }))}
                          className="w-full h-full object-cover"
                        />
                      )}
                    </div>
                    <div className="p-1.5 space-y-0.5">
                      <div className="flex items-center justify-between text-[10px] font-semibold text-slate-100">
                        <span>#{fr.frame_index}</span>
                        <span className="font-mono text-cyan-300">{ts.toFixed(2)}s</span>
                      </div>
                      <div className="flex items-center justify-between gap-1">
                        <span className={`text-[9px] px-1 rounded border truncate ${ob.cls}`}>{ob.label}</span>
                        {fr.duplicate_of_frame_index != null && (
                          <span className="text-[9px] px-1 rounded bg-amber-500/15 text-amber-200 shrink-0">dup</span>
                        )}
                      </div>
                    </div>
                  </button>
                );
              })}
            </div>
          </>
        )}
      </div>

      {/* Dedicated OCR Results Section */}
      <div className="p-4 rounded-xl border border-[#1f2f47] bg-[#0c1320] space-y-2.5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2 font-semibold text-slate-100">
            <ScanText className="w-4 h-4 text-cyan-400" />
            <span>Frame OCR Results</span>
          </div>
          {ocrSummary && (
            <span className={`px-2 py-0.5 rounded-full text-[10px] font-semibold border ${ocrSummaryBadge.cls}`}>
              {ocrSummary === "partial_ocr_failure" ? "Partial OCR Failure" : ocrSummaryBadge.label}
            </span>
          )}
        </div>
        <p className="text-[11px] text-amber-200 bg-amber-950/25 border border-amber-500/35 rounded-lg px-2.5 py-1.5">
          Machine-extracted OCR text is an unverified lead — never treat OCR output as confirmed evidence without investigator review against the frame image.
        </p>

        {frames.length === 0 ? (
          <div className="text-[11px] text-slate-500">No frames were extracted, so no OCR results exist.</div>
        ) : (
          <div className="border border-[#1f2f47] rounded-lg divide-y divide-[#1a273d] max-h-56 overflow-y-auto bg-[#090f1a]">
            {frames.map((fr, idx) => {
              const ob = fmtOcrBadge(fr.ocr_status);
              const ts = fr.video_timestamp_seconds ?? fr.offset_seconds;
              return (
                <button
                  key={fr.frame_file}
                  type="button"
                  onClick={() => setSelectedIdx(idx)}
                  className={`w-full text-left p-2.5 space-y-1 hover:bg-[#121d30] ${idx === selectedIdx ? "bg-cyan-950/30" : ""}`}
                >
                  <div className="flex flex-wrap items-center justify-between gap-2 text-[11px]">
                    <div className="flex items-center gap-2">
                      <span className="font-semibold text-slate-100">Frame #{fr.frame_index}</span>
                      <span className="font-mono text-cyan-300">{ts.toFixed(2)}s</span>
                      {fr.ocr_engine && <span className="text-slate-400">{fr.ocr_engine}</span>}
                      {fr.ocr_confidence != null && <span className="text-slate-400">({(fr.ocr_confidence * 100).toFixed(1)}%)</span>}
                    </div>
                    <span className={`px-1.5 py-0.5 rounded-full text-[10px] font-medium border ${ob.cls}`}>{ob.label}</span>
                  </div>
                  {fr.ocr_status === "text_extracted" && fr.ocr_text && (
                    <div className="font-mono text-[11px] text-slate-200 whitespace-pre-wrap break-words">{fr.ocr_text}</div>
                  )}
                  {fr.ocr_status === "ocr_failed" && (
                    <div className="text-[11px] text-rose-300">{fr.ocr_error || "OCR failed on this frame."}</div>
                  )}
                  {fr.ocr_status === "no_text_detected" && (
                    <div className="text-[11px] text-slate-500">No readable text detected.</div>
                  )}
                  {fr.ocr_status === "ocr_unavailable" && (
                    <div className="text-[11px] text-amber-300">OCR skipped (local OCR engine unavailable).</div>
                  )}
                </button>
              );
            })}
          </div>
        )}
      </div>

      {/* Lightbox */}
      {previewOpen && activeFrame && (
        <div className="fixed inset-0 z-[60] bg-black/85 flex items-center justify-center p-4" onClick={() => setPreviewOpen(false)}>
          <div className="relative max-w-5xl w-full bg-[#101929] rounded-2xl border border-[#2d415f] overflow-hidden shadow-2xl" onClick={(e) => e.stopPropagation()}>
            <div className="px-4 py-3 border-b border-[#1f2f47] flex items-center justify-between text-slate-100 text-xs bg-[#0c1320]">
              <div className="flex items-center gap-2 flex-wrap">
                <span className="font-semibold">{detail.original_filename}</span>
                <span className="font-mono text-cyan-300">
                  Frame #{activeFrame.frame_index} @ {(activeFrame.video_timestamp_seconds ?? activeFrame.offset_seconds).toFixed(2)}s
                </span>
                {activeFrame.frame_sha256 && <span className="font-mono text-slate-400">SHA-256: {activeFrame.frame_sha256}</span>}
              </div>
              <button type="button" onClick={() => setPreviewOpen(false)} className="p-1 rounded hover:bg-[#1f2f47] text-slate-300">
                <X className="w-4 h-4" />
              </button>
            </div>
            <div className="p-4 flex items-center justify-center bg-black min-h-[300px]">
              {brokenImages[activeFrame.frame_file] ? (
                <div className="p-6 text-center text-slate-300 space-y-1">
                  <ImageOff className="w-7 h-7 mx-auto text-slate-500" />
                  <div className="text-xs font-medium">Frame image unavailable (missing or failed to load)</div>
                  <div className="font-mono text-[10px] text-slate-500">{activeFrame.frame_file}</div>
                </div>
              ) : (
                <img
                  src={api.getVideoFrameUrl(detail.evidence_id, activeFrame.frame_file)}
                  alt={`Full preview frame #${activeFrame.frame_index}`}
                  onError={() => setBrokenImages((m) => ({ ...m, [activeFrame.frame_file]: true }))}
                  className="max-h-[70vh] w-auto object-contain"
                />
              )}
            </div>
            <div className="px-4 py-3 border-t border-[#1f2f47] flex items-center justify-between text-xs text-slate-200 bg-[#0c1320]">
              <button
                type="button"
                disabled={selectedIdx <= 0}
                onClick={() => setSelectedIdx((i) => Math.max(0, i - 1))}
                className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-[#162236] hover:bg-[#1e2f4b] border border-[#2d415f] disabled:opacity-40"
              >
                <ChevronLeft className="w-4 h-4" /> Previous Frame
              </button>
              <span className="text-slate-400 truncate max-w-md px-2">
                {activeFrame.ocr_text ? activeFrame.ocr_text.replace(/\n/g, " | ") : fmtOcrBadge(activeFrame.ocr_status).label}
              </span>
              <button
                type="button"
                disabled={selectedIdx >= frames.length - 1}
                onClick={() => setSelectedIdx((i) => Math.min(frames.length - 1, i + 1))}
                className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-[#162236] hover:bg-[#1e2f4b] border border-[#2d415f] disabled:opacity-40"
              >
                Next Frame <ChevronRight className="w-4 h-4" />
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
