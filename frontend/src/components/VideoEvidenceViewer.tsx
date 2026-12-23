import React, { useEffect, useMemo, useState } from "react";
import { ChevronLeft, ChevronRight, Clock, ImageOff, Maximize2 } from "lucide-react";
import { api } from "../api";
import { formatBadgeLabel, formatStructuredTimestamp } from "../formatters";
import type { EvidenceDetail, VideoSampledFrame } from "../types";
import { StatusPill, formatBytes } from "./StatusPill";
import { Badge, Button, Dialog, InlineAlert, ProvenanceBlock, type BadgeTone } from "./ui";

interface Props {
  detail: EvidenceDetail;
  highlightLocation?: string | null;
}

function fmtDuration(sec: unknown): string {
  const n = typeof sec === "number" ? sec : Number(sec);
  if (!Number.isFinite(n) || n <= 0) return "Unavailable";
  return `${n.toFixed(2)} s`;
}

function fmtFrameStatus(status: string): { label: string; tone: BadgeTone } {
  const s = (status || "").toLowerCase();
  if (s === "completed") return { label: "Completed", tone: "confirmed" };
  if (s === "partial") return { label: "Partial extraction", tone: "review" };
  if (s === "failed") return { label: "Extraction failed", tone: "contradiction" };
  if (s === "unsupported_codec") return { label: "Unsupported codec", tone: "review" };
  if (s === "skipped_no_video_stream") return { label: "No video stream", tone: "neutral" };
  if (s === "ffmpeg_missing") return { label: "FFmpeg missing", tone: "review" };
  return { label: status ? formatBadgeLabel(status) : "Unavailable", tone: "neutral" };
}

function fmtOcrBadge(status?: string): { label: string; tone: BadgeTone } {
  const s = (status || "").toLowerCase();
  if (s === "text_extracted") return { label: "Text extracted", tone: "confirmed" };
  if (s === "no_text_detected") return { label: "No text detected", tone: "neutral" };
  if (s === "ocr_failed") return { label: "OCR failed", tone: "contradiction" };
  if (s === "ocr_unavailable") return { label: "OCR skipped", tone: "review" };
  return { label: status ? formatBadgeLabel(status) : "Not run", tone: "neutral" };
}

export const VideoEvidenceViewer: React.FC<Props> = ({ detail, highlightLocation }) => {
  const md = (detail.metadata || {}) as Record<string, unknown>;
  const frames = useMemo<VideoSampledFrame[]>(() => {
    const raw = md.sampled_frames;
    if (!Array.isArray(raw)) return [];
    return raw.filter((item): item is VideoSampledFrame =>
      Boolean(item && typeof item === "object" && "frame_file" in item)
    );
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
      const found = frames.findIndex(
        (f) => Math.abs((f.video_timestamp_seconds ?? f.offset_seconds) - targetTs) <= 0.05
      );
      if (found >= 0) {
        setSelectedIdx(found);
        return;
      }
    }
    setSelectedIdx(0);
  }, [detail.evidence_id, highlightLocation, frames]);

  useEffect(() => {
    if (!previewOpen || frames.length === 0) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "ArrowLeft") setSelectedIdx((i) => Math.max(0, i - 1));
      if (e.key === "ArrowRight") setSelectedIdx((i) => Math.min(frames.length - 1, i + 1));
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [previewOpen, frames.length]);

  const activeFrame = frames[selectedIdx] || null;
  const frameStatusStr = String(md.frame_extraction_status || "");
  const frameBadge = fmtFrameStatus(frameStatusStr);
  const frameErrors = Array.isArray(md.frame_extraction_errors)
    ? md.frame_extraction_errors.map(String)
    : [];
  const unsupportedCodec = md.unsupported_codec_details ? String(md.unsupported_codec_details) : "";
  const ffprobeError = md.ffprobe_error ? String(md.ffprobe_error) : "";
  const ocrSummary = String(md.ocr_status_summary || "");
  const ocrSummaryBadge = fmtOcrBadge(
    ocrSummary === "partial_ocr_failure" ? "ocr_failed" : ocrSummary
  );

  const width = md.width != null ? String(md.width) : null;
  const height = md.height != null ? String(md.height) : null;
  const resolution = width && height ? `${width} × ${height}` : "Unavailable";
  const fpsVal =
    md.frame_rate_fps != null
      ? `${md.frame_rate_fps} fps`
      : md.frame_rate
        ? String(md.frame_rate)
        : "Unavailable";
  const codecVal = md.codec
    ? String(md.codec)
    : md.codec_tag_string
      ? `Unknown (${String(md.codec_tag_string)})`
      : "Unavailable";
  const containerVal = md.container_format
    ? String(md.container_format)
    : detail.detected_format.toUpperCase();
  const hasAudioLabel =
    md.has_audio_stream === true
      ? `Yes${md.audio_codec ? ` (${String(md.audio_codec)})` : ""}`
      : md.has_audio_stream === false
        ? "No audio track"
        : "Unavailable";
  const creationTime = md.creation_time ? String(md.creation_time) : null;
  const creationSource = md.creation_time_source
    ? formatBadgeLabel(String(md.creation_time_source))
    : "Container metadata";

  const framesAttempted =
    typeof md.frames_attempted === "number" ? md.frames_attempted : frames.length;
  const framesExtracted =
    typeof md.frames_extracted === "number" ? md.frames_extracted : frames.length;
  const framesFailed =
    typeof md.frames_failed === "number" ? md.frames_failed : frameErrors.length;
  const dupFrames = typeof md.duplicate_frames_count === "number" ? md.duplicate_frames_count : 0;

  const isCorrupted = detail.status.toLowerCase().includes("corrupt");
  const isUnsupported =
    detail.status.toLowerCase().includes("unsupported") || frameStatusStr === "unsupported_codec";
  const isFailed =
    !isCorrupted &&
    !isUnsupported &&
    (detail.status.toLowerCase().includes("failed") || frameStatusStr === "failed");
  const noVideoStream =
    md.has_video_stream === false || frameStatusStr === "skipped_no_video_stream";

  return (
    <div className="space-y-5 text-cw-13 pt-4 border-t border-border">
      <section className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-cw-14 font-semibold text-ink">Video stream details</h3>
          <div className="flex items-center gap-2 flex-wrap">
            <StatusPill status={detail.status} />
            <Badge tone={frameBadge.tone}>Frames: {frameBadge.label}</Badge>
          </div>
        </div>

        <dl className="grid grid-cols-2 sm:grid-cols-3 gap-x-4 gap-y-2.5 bg-canvas border border-border rounded-panel p-4">
          <div>
            <dt className="text-ink-secondary">Container</dt>
            <dd className="font-medium text-ink truncate" title={containerVal}>
              {containerVal}
            </dd>
          </div>
          <div>
            <dt className="text-ink-secondary">Video codec</dt>
            <dd className="font-mono text-ink">{codecVal}</dd>
          </div>
          <div>
            <dt className="text-ink-secondary">Duration</dt>
            <dd className="font-medium text-ink tabular-nums">{fmtDuration(md.duration_seconds)}</dd>
          </div>
          <div>
            <dt className="text-ink-secondary">Resolution / rate</dt>
            <dd className="font-medium text-ink tabular-nums">
              {resolution} · {fpsVal}
            </dd>
          </div>
          <div>
            <dt className="text-ink-secondary">Audio track</dt>
            <dd className="font-medium text-ink">{hasAudioLabel}</dd>
          </div>
          <div>
            <dt className="text-ink-secondary">Sampled frames</dt>
            <dd className="font-medium text-ink tabular-nums">
              {framesExtracted} of {framesAttempted} extracted
              {framesFailed > 0 ? ` (${framesFailed} failed)` : ""}
              {dupFrames > 0 ? ` · ${dupFrames} duplicates` : ""}
            </dd>
          </div>
        </dl>

        {creationTime ? (
          <InlineAlert tone="review" title="Container creation timestamp (metadata only)">
            <span className="font-mono">{formatStructuredTimestamp(creationTime)}</span> — source:{" "}
            {creationSource}. Embedded container timestamps are not verified incident times.
          </InlineAlert>
        ) : (
          <p className="text-ink-secondary">
            No embedded creation timestamp recorded in the video container.
          </p>
        )}
      </section>

      {(isCorrupted ||
        isUnsupported ||
        isFailed ||
        noVideoStream ||
        frameStatusStr === "ffmpeg_missing" ||
        frameStatusStr === "partial" ||
        frameErrors.length > 0 ||
        ffprobeError) && (
        <div className="space-y-2">
          {isCorrupted && (
            <InlineAlert tone="contradiction" title="Corrupted video">
              {detail.error_message ||
                "Video container could not be parsed cleanly. The original file remains sealed in the vault."}
            </InlineAlert>
          )}
          {isUnsupported && (
            <InlineAlert tone="review" title="Unsupported codec">
              {unsupportedCodec ||
                detail.error_message ||
                "Installed FFmpeg decoders cannot decode this codec."}
            </InlineAlert>
          )}
          {isFailed && (
            <InlineAlert tone="contradiction" title="Video extraction failed">
              {detail.error_message ||
                "Video frames could not be extracted cleanly. The original file remains preserved in the vault."}
            </InlineAlert>
          )}
          {noVideoStream && !isCorrupted && !isUnsupported && (
            <InlineAlert tone="info" title="No video stream">
              No decodable video track was found in this container; frame sampling was skipped.
            </InlineAlert>
          )}
          {frameStatusStr === "ffmpeg_missing" && (
            <InlineAlert tone="review" title="FFmpeg unavailable">
              Frame sampling could not run because FFmpeg is not installed on this machine.
            </InlineAlert>
          )}
          {frameStatusStr === "partial" && (
            <InlineAlert tone="review" title="Partial frame extraction">
              {framesExtracted} of {framesAttempted} frames were extracted; errors for remaining frames are listed below.
            </InlineAlert>
          )}
          {ffprobeError && (
            <InlineAlert tone="contradiction" title="FFprobe error">
              {ffprobeError}
            </InlineAlert>
          )}
          {frameErrors.length > 0 && (
            <InlineAlert
              tone="contradiction"
              title={`Frame extraction errors (${frameErrors.length})`}
            >
              <ul className="list-disc pl-4 space-y-0.5 font-mono max-h-28 overflow-y-auto">
                {frameErrors.map((err, i) => (
                  <li key={i} className="break-words">
                    {err}
                  </li>
                ))}
              </ul>
            </InlineAlert>
          )}
        </div>
      )}

      <section className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-cw-14 font-semibold text-ink">
            Extracted frames ({frames.length})
          </h3>
          {activeFrame && frames.length > 1 && (
            <div className="inline-flex items-center gap-1.5">
              <Button
                variant="secondary"
                size="sm"
                disabled={selectedIdx <= 0}
                onClick={() => setSelectedIdx((i) => Math.max(0, i - 1))}
                aria-label="Previous frame"
              >
                <ChevronLeft className="w-3.5 h-3.5" aria-hidden="true" />
              </Button>
              <span className="px-2 font-mono text-ink-secondary tabular-nums">
                #{activeFrame.frame_index} ({selectedIdx + 1}/{frames.length})
              </span>
              <Button
                variant="secondary"
                size="sm"
                disabled={selectedIdx >= frames.length - 1}
                onClick={() => setSelectedIdx((i) => Math.min(frames.length - 1, i + 1))}
                aria-label="Next frame"
              >
                <ChevronRight className="w-3.5 h-3.5" aria-hidden="true" />
              </Button>
            </div>
          )}
        </div>

        {frames.length === 0 ? (
          <div className="p-4 rounded-panel bg-canvas border border-border text-ink-secondary">
            No sampled frames are available for this file.
          </div>
        ) : (
          <div className="space-y-3">
            {activeFrame &&
              (() => {
                const url = api.getVideoFrameUrl(detail.evidence_id, activeFrame.frame_file);
                const isBroken = Boolean(brokenImages[activeFrame.frame_file]);
                const isLoaded = Boolean(loadedImages[activeFrame.frame_file]);
                const ocrBadge = fmtOcrBadge(activeFrame.ocr_status);
                const ts = activeFrame.video_timestamp_seconds ?? activeFrame.offset_seconds;
                return (
                  <div className="rounded-panel border border-border bg-canvas p-3 space-y-3">
                    <div className="relative bg-surface-alt rounded-control border border-border overflow-hidden min-h-[180px] flex items-center justify-center">
                      {!isBroken && !isLoaded && (
                        <div className="absolute inset-0 flex items-center justify-center text-cw-13 text-ink-secondary">
                          Loading frame #{activeFrame.frame_index}…
                        </div>
                      )}
                      {isBroken ? (
                        <div className="p-6 text-center text-ink-secondary space-y-1">
                          <ImageOff className="w-6 h-6 mx-auto text-ink-secondary" aria-hidden="true" />
                          <div className="font-medium text-ink">Frame image unavailable</div>
                          <div className="font-mono">{activeFrame.frame_file}</div>
                        </div>
                      ) : (
                        <img
                          src={url}
                          alt={`${detail.original_filename} frame #${activeFrame.frame_index} at ${ts.toFixed(2)}s`}
                          onLoad={() =>
                            setLoadedImages((m) => ({ ...m, [activeFrame.frame_file]: true }))
                          }
                          onError={() =>
                            setBrokenImages((m) => ({ ...m, [activeFrame.frame_file]: true }))
                          }
                          className="max-h-72 w-full object-contain"
                        />
                      )}
                      {!isBroken && (
                        <div className="absolute top-2 right-2">
                          <Button
                            variant="secondary"
                            size="sm"
                            onClick={() => setPreviewOpen(true)}
                            aria-label="Open full-size frame preview"
                          >
                            <Maximize2 className="w-3.5 h-3.5" aria-hidden="true" />
                            Enlarge
                          </Button>
                        </div>
                      )}
                    </div>

                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-semibold text-ink">
                          Frame #{activeFrame.frame_index}
                        </span>
                        <Badge tone="neutral">
                          <Clock className="w-3 h-3" aria-hidden="true" />
                          <span className="font-mono">{ts.toFixed(2)}s</span>
                        </Badge>
                        {activeFrame.duplicate_of_frame_index != null && (
                          <Badge tone="review">
                            Duplicate of #{activeFrame.duplicate_of_frame_index}
                          </Badge>
                        )}
                      </div>
                      <Badge tone={ocrBadge.tone}>OCR: {ocrBadge.label}</Badge>
                    </div>

                    <div className="flex flex-wrap gap-x-4 gap-y-1 text-ink-secondary font-mono">
                      <span>{activeFrame.frame_file}</span>
                      {activeFrame.frame_size_bytes != null && (
                        <span>{formatBytes(activeFrame.frame_size_bytes)}</span>
                      )}
                      {activeFrame.ocr_engine && <span>Engine: {activeFrame.ocr_engine}</span>}
                      {activeFrame.ocr_confidence != null && (
                        <span>OCR score: {(activeFrame.ocr_confidence * 100).toFixed(1)}%</span>
                      )}
                    </div>

                    {activeFrame.ocr_status === "ocr_failed" && (
                      <InlineAlert tone="contradiction">
                        OCR failed on this frame (the frame image itself was extracted):{" "}
                        {activeFrame.ocr_error || "OCR processing error."}
                      </InlineAlert>
                    )}
                    {activeFrame.ocr_status === "text_extracted" && activeFrame.ocr_text && (
                      <ProvenanceBlock
                        kind="automated_review"
                        sourceLabel="Machine OCR lead — check against frame image"
                      >
                        <pre className="whitespace-pre-wrap font-mono text-cw-13 text-ink">
                          {activeFrame.ocr_text}
                        </pre>
                      </ProvenanceBlock>
                    )}
                  </div>
                );
              })()}

            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 max-h-56 overflow-y-auto">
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
                    className={`text-left rounded-control border overflow-hidden transition-colors duration-150 bg-surface ${
                      selected
                        ? "border-accent bg-accent-soft"
                        : "border-border hover:border-border-control"
                    }`}
                  >
                    <div className="h-16 bg-surface-alt border-b border-border flex items-center justify-center overflow-hidden">
                      {broken ? (
                        <ImageOff className="w-4 h-4 text-ink-secondary" aria-hidden="true" />
                      ) : (
                        <img
                          src={url}
                          alt={`Frame #${fr.frame_index}`}
                          onError={() =>
                            setBrokenImages((m) => ({ ...m, [fr.frame_file]: true }))
                          }
                          className="w-full h-full object-cover"
                        />
                      )}
                    </div>
                    <div className="p-2 space-y-1">
                      <div className="flex items-center justify-between font-medium text-ink">
                        <span>#{fr.frame_index}</span>
                        <span className="font-mono text-ink-secondary">{ts.toFixed(2)}s</span>
                      </div>
                      <div className="text-ink-secondary truncate">{ob.label}</div>
                    </div>
                  </button>
                );
              })}
            </div>
          </div>
        )}
      </section>

      {frames.length > 0 && (
        <section className="space-y-2">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-cw-14 font-semibold text-ink">Frame OCR log</h3>
            {ocrSummary && (
              <Badge tone={ocrSummaryBadge.tone}>
                {ocrSummary === "partial_ocr_failure"
                  ? "Partial OCR failure"
                  : ocrSummaryBadge.label}
              </Badge>
            )}
          </div>
          <div className="border border-border rounded-panel divide-y divide-border max-h-52 overflow-y-auto bg-surface">
            {frames.map((fr, idx) => {
              const ob = fmtOcrBadge(fr.ocr_status);
              const ts = fr.video_timestamp_seconds ?? fr.offset_seconds;
              return (
                <button
                  key={fr.frame_file}
                  type="button"
                  onClick={() => setSelectedIdx(idx)}
                  className={`w-full text-left px-3.5 py-2.5 space-y-1 transition-colors duration-150 ${
                    idx === selectedIdx ? "bg-accent-soft" : "hover:bg-canvas"
                  }`}
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <span className="font-medium text-ink">Frame #{fr.frame_index}</span>
                      <span className="font-mono text-ink-secondary">{ts.toFixed(2)}s</span>
                      {fr.ocr_confidence != null && (
                        <span className="text-ink-secondary tabular-nums">
                          ({(fr.ocr_confidence * 100).toFixed(1)}%)
                        </span>
                      )}
                    </div>
                    <Badge tone={ob.tone}>{ob.label}</Badge>
                  </div>
                  {fr.ocr_status === "text_extracted" && fr.ocr_text && (
                    <div className="font-mono text-ink whitespace-pre-wrap break-words">
                      {fr.ocr_text}
                    </div>
                  )}
                  {fr.ocr_status === "ocr_failed" && (
                    <div className="text-contradiction">
                      {fr.ocr_error || "OCR failed on this frame."}
                    </div>
                  )}
                </button>
              );
            })}
          </div>
        </section>
      )}

      <Dialog
        open={Boolean(previewOpen && activeFrame)}
        onClose={() => setPreviewOpen(false)}
        maxWidthClass="max-w-4xl"
        title={
          activeFrame
            ? `${detail.original_filename} — Frame #${activeFrame.frame_index} (${(
                activeFrame.video_timestamp_seconds ?? activeFrame.offset_seconds
              ).toFixed(2)}s)`
            : "Frame preview"
        }
        footer={
          activeFrame ? (
            <div className="w-full flex items-center justify-between gap-3">
              <Button
                variant="secondary"
                size="sm"
                disabled={selectedIdx <= 0}
                onClick={() => setSelectedIdx((i) => Math.max(0, i - 1))}
              >
                <ChevronLeft className="w-3.5 h-3.5" aria-hidden="true" />
                Previous frame
              </Button>
              <span className="text-cw-13 text-ink-secondary truncate max-w-md">
                {activeFrame.ocr_text
                  ? activeFrame.ocr_text.replace(/\n/g, " | ")
                  : fmtOcrBadge(activeFrame.ocr_status).label}
              </span>
              <Button
                variant="secondary"
                size="sm"
                disabled={selectedIdx >= frames.length - 1}
                onClick={() => setSelectedIdx((i) => Math.min(frames.length - 1, i + 1))}
              >
                Next frame
                <ChevronRight className="w-3.5 h-3.5" aria-hidden="true" />
              </Button>
            </div>
          ) : undefined
        }
      >
        {activeFrame && (
          <div className="flex items-center justify-center bg-canvas border border-border rounded-panel p-4 min-h-[280px]">
            {brokenImages[activeFrame.frame_file] ? (
              <div className="p-6 text-center text-ink-secondary space-y-1">
                <ImageOff className="w-6 h-6 mx-auto" aria-hidden="true" />
                <div className="font-medium text-ink">Frame image unavailable</div>
                <div className="font-mono">{activeFrame.frame_file}</div>
              </div>
            ) : (
              <img
                src={api.getVideoFrameUrl(detail.evidence_id, activeFrame.frame_file)}
                alt={`Full preview frame #${activeFrame.frame_index}`}
                onError={() =>
                  setBrokenImages((m) => ({ ...m, [activeFrame.frame_file]: true }))
                }
                className="max-h-[65vh] w-auto object-contain"
              />
            )}
          </div>
        )}
      </Dialog>
    </div>
  );
};
