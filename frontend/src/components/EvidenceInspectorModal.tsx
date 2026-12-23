import React, { useEffect, useState } from "react";
import { ChevronDown, ChevronRight, Download, Loader2, ShieldCheck } from "lucide-react";
import { api } from "../api";
import { formatBadgeLabel, formatStructuredTimestamp } from "../formatters";
import type { EvidenceDetail } from "../types";
import { StatusPill, formatBytes } from "./StatusPill";
import { VideoEvidenceViewer } from "./VideoEvidenceViewer";
import { Badge, Button, Drawer, HashValue, InlineAlert, ProvenanceBlock, type BadgeTone } from "./ui";

interface Props {
  evidenceId: string | null;
  highlightLocation?: string | null;
  onClose: () => void;
}

export const EvidenceInspectorModal: React.FC<Props> = ({
  evidenceId,
  highlightLocation,
  onClose,
}) => {
  const [detail, setDetail] = useState<EvidenceDetail | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [showTechnical, setShowTechnical] = useState(false);
  const [verifying, setVerifying] = useState(false);
  const [hashCheck, setHashCheck] = useState<{
    matches: boolean;
    current_hash: string | null;
    warning: string | null;
    legal_note: string;
  } | null>(null);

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
      .catch((e) => setError(e instanceof Error ? e.message : "Could not load file details."))
      .finally(() => setLoading(false));
  }, [evidenceId]);

  if (!evidenceId) return null;

  const isImage =
    detail && ["jpeg", "jpg", "png", "webp", "bmp", "gif"].includes(detail.detected_format);
  const isVideo =
    detail && ["mp4", "mov", "avi", "mkv", "webm"].includes(detail.detected_format);
  const isMedia =
    detail &&
    ["wav", "mp3", "m4a", "aac", "ogg", "flac", "mp4", "mov", "avi", "mkv", "webm"].includes(
      detail.detected_format
    );
  const txStatus = detail ? String(detail.metadata?.transcription_status || "") : "";
  const txError = detail
    ? String(detail.metadata?.transcription_error || detail.metadata?.audio_extraction_error || "")
    : "";
  const txLang = detail
    ? String(detail.metadata?.transcript_language || detail.metadata?.audio_transcript_language || "")
    : "";
  const txSegments = (
    detail && Array.isArray(detail.metadata?.transcript_segments_detail)
      ? detail.metadata.transcript_segments_detail
      : []
  ) as Array<{ start_seconds: number; end_seconds: number; text: string }>;

  const txTone: BadgeTone =
    txStatus === "completed"
      ? "confirmed"
      : txStatus === "missing_model_weights" ||
          txStatus === "runtime_missing" ||
          txStatus === "no_speech_detected"
        ? "review"
        : txStatus === "transcription_failed" || txStatus === "audio_extraction_failed"
          ? "contradiction"
          : "neutral";

  const hiLine = (() => {
    const m = (highlightLocation || "").match(/line\s+(\d+)/i);
    return m ? parseInt(m[1], 10) : null;
  })();

  const handleVerify = async () => {
    setVerifying(true);
    setError(null);
    try {
      const res = await api.verifyHash(evidenceId);
      setHashCheck(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not verify SHA-256 checksum.");
    } finally {
      setVerifying(false);
    }
  };

  return (
    <Drawer
      open={Boolean(evidenceId)}
      onClose={onClose}
      ariaLabel={
        detail?.original_filename
          ? `Evidence inspector: ${detail.original_filename}`
          : "Evidence inspector"
      }
      maxWidthClass={isVideo ? "max-w-3xl" : "max-w-2xl"}
      headerMeta={
        <>
          <span className="font-mono text-cw-13 text-ink-secondary">{evidenceId}</span>
          {detail && <StatusPill status={detail.status} />}
          {detail?.is_synthetic && <Badge tone="review">Synthetic demo</Badge>}
        </>
      }
      title={detail?.original_filename || "Loading evidence…"}
    >
      {highlightLocation && (
        <InlineAlert tone="info">
          Focused location: <span className="font-mono">{highlightLocation}</span>
        </InlineAlert>
      )}

      {loading && (
        <div role="status" className="py-6 flex items-center gap-2 text-cw-13 text-ink-secondary">
          <Loader2 className="w-4 h-4 animate-spin text-accent" aria-hidden="true" />
          <span>Loading evidence details…</span>
        </div>
      )}

      {error && <InlineAlert tone="contradiction">{error}</InlineAlert>}

      {detail && (
        <div className="space-y-6">
          <section className="space-y-3">
            <h3 className="text-cw-14 font-semibold text-ink">Summary</h3>
            <p className="text-cw-14 text-ink leading-relaxed">
              {detail.plain_summary || detail.extraction_summary}
            </p>
            <dl className="grid grid-cols-2 sm:grid-cols-4 gap-3 pt-2 border-t border-border text-cw-13">
              <div>
                <dt className="text-ink-secondary">Format</dt>
                <dd className="font-medium text-ink">{detail.detected_format.toUpperCase()}</dd>
              </div>
              <div>
                <dt className="text-ink-secondary">Size</dt>
                <dd className="font-medium text-ink tabular-nums">{formatBytes(detail.file_size)}</dd>
              </div>
              <div>
                <dt className="text-ink-secondary">Events extracted</dt>
                <dd className="font-medium text-ink tabular-nums">{detail.related_events.length}</dd>
              </div>
              <div>
                <dt className="text-ink-secondary">Entities mentioned</dt>
                <dd className="font-medium text-ink tabular-nums">{detail.related_entities.length}</dd>
              </div>
            </dl>
            <div className="flex flex-wrap items-center justify-between gap-3 pt-2 border-t border-border text-cw-13">
              <div className="flex items-center gap-2 min-w-0">
                <span className="text-ink-secondary shrink-0">SHA-256:</span>
                <HashValue hash={detail.sha256_hash} length={16} />
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <Badge tone={detail.pre_hash_verified ? "confirmed" : "neutral"}>
                  Pre-check: {detail.pre_hash_verified ? "Verified" : "Pending"}
                </Badge>
                <Badge tone={detail.post_hash_verified ? "confirmed" : "neutral"}>
                  Post-check: {detail.post_hash_verified ? "Verified" : "Pending"}
                </Badge>
              </div>
            </div>
          </section>

          <div className="flex flex-wrap items-center gap-2">
            <Button variant="secondary" size="sm" loading={verifying} onClick={() => void handleVerify()}>
              {!verifying && <ShieldCheck className="w-3.5 h-3.5 text-confirmed" aria-hidden="true" />}
              Verify SHA-256 integrity
            </Button>
            <a
              href={`/api/evidence/${encodeURIComponent(detail.evidence_id)}/download`}
              className="inline-flex items-center justify-center h-8 px-3 text-cw-13 gap-1.5 rounded-control border border-border-control bg-surface hover:bg-canvas text-ink font-medium transition-colors duration-150"
            >
              <Download className="w-3.5 h-3.5" aria-hidden="true" />
              Download sealed copy
            </a>
          </div>

          {hashCheck && (
            <InlineAlert
              tone={hashCheck.matches ? "success" : "contradiction"}
              title={
                hashCheck.matches
                  ? "File integrity verified — matches sealed SHA-256 checksum."
                  : hashCheck.warning || "SHA-256 mismatch detected"
              }
            >
              <div className="space-y-1">
                {hashCheck.current_hash && (
                  <div className="font-mono text-cw-13 break-all">
                    Current SHA-256: {hashCheck.current_hash}
                  </div>
                )}
                <div className="text-ink-secondary">{hashCheck.legal_note}</div>
              </div>
            </InlineAlert>
          )}

          {(detail.error_message || detail.warnings.length > 0 || detail.limitations.length > 0) && (
            <div className="space-y-2">
              {detail.error_message && (
                <InlineAlert tone="contradiction" title="Processing error">
                  {detail.error_message}
                </InlineAlert>
              )}
              {detail.warnings.map((w, i) => (
                <InlineAlert key={`warn-${i}`} tone="review">
                  {w}
                </InlineAlert>
              ))}
              {detail.limitations.map((l, i) => (
                <InlineAlert key={`lim-${i}`} tone="info">
                  {l}
                </InlineAlert>
              ))}
            </div>
          )}

          {isVideo && <VideoEvidenceViewer detail={detail} highlightLocation={highlightLocation} />}

          {isMedia && (
            <section className="pt-4 border-t border-border space-y-3 text-cw-13">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h3 className="text-cw-14 font-semibold text-ink">Offline speech transcript</h3>
                <Badge tone={txTone}>
                  {txStatus ? formatBadgeLabel(txStatus) : "Status not recorded"}
                </Badge>
              </div>
              <div className="flex flex-wrap gap-4 text-ink-secondary">
                {txLang && (
                  <span>
                    Language: <strong className="font-medium text-ink">{txLang}</strong>
                  </span>
                )}
                {Boolean(detail.metadata?.audio_extraction_status) && (
                  <span>
                    Audio track:{" "}
                    <strong className="font-medium text-ink">
                      {formatBadgeLabel(String(detail.metadata.audio_extraction_status))}
                    </strong>
                  </span>
                )}
                {Boolean(detail.metadata?.whisper_model_name) && (
                  <span>
                    Model: <span className="font-mono text-ink">{String(detail.metadata.whisper_model_name)}</span>
                  </span>
                )}
              </div>
              {txError && <InlineAlert tone="review">{txError}</InlineAlert>}
              {txSegments.length > 0 ? (
                <ProvenanceBlock kind="automated_review" sourceLabel="Machine speech transcript (unverified)">
                  <div className="rounded-panel border border-border bg-canvas divide-y divide-border max-h-56 overflow-y-auto mt-1">
                    {txSegments.map((seg, i) => (
                      <div key={i} className="px-3 py-2 flex gap-3 text-cw-13">
                        <span className="font-mono text-ink-secondary shrink-0 tabular-nums">
                          {seg.start_seconds.toFixed(1)}s–{seg.end_seconds.toFixed(1)}s
                        </span>
                        <span className="text-ink">{seg.text}</span>
                      </div>
                    ))}
                  </div>
                </ProvenanceBlock>
              ) : !txError ? (
                <p className="text-ink-secondary">No local transcript segments stored for this media file.</p>
              ) : null}
            </section>
          )}

          {isImage && (
            <section className="pt-4 border-t border-border space-y-2">
              <h3 className="text-cw-14 font-semibold text-ink">Image preview</h3>
              <div className="border border-border rounded-panel p-3 bg-canvas">
                <img
                  src={`/api/evidence/${encodeURIComponent(detail.evidence_id)}/download?inline=true`}
                  alt={detail.original_filename}
                  className="max-h-64 mx-auto rounded-control object-contain"
                />
              </div>
            </section>
          )}

          {detail.extracted_text && (
            <section className="pt-4 border-t border-border space-y-2">
              <h3 className="text-cw-14 font-semibold text-ink">
                Extracted content{hiLine ? ` (line ${hiLine} highlighted)` : ""}
              </h3>
              <div className="bg-canvas border border-border text-ink rounded-panel p-3 max-h-64 overflow-y-auto font-mono text-cw-13 space-y-0.5">
                {detail.extracted_text
                  .split("\n")
                  .slice(0, 200)
                  .map((ln, idx) => {
                    const num = idx + 1;
                    const highlighted = hiLine === num;
                    return (
                      <div
                        key={num}
                        className={`flex gap-3 px-2 py-0.5 rounded-control ${
                          highlighted ? "bg-accent-soft border-l-2 border-accent" : ""
                        }`}
                      >
                        <span className="text-ink-secondary w-7 text-right shrink-0 select-none tabular-nums">
                          {num}
                        </span>
                        <span className="whitespace-pre-wrap break-all">{ln || " "}</span>
                      </div>
                    );
                  })}
              </div>
            </section>
          )}

          <div className="border border-border rounded-panel overflow-hidden">
            <button
              type="button"
              onClick={() => setShowTechnical((v) => !v)}
              aria-expanded={showTechnical}
              className="w-full px-4 py-3 bg-canvas hover:bg-surface-alt flex items-center justify-between text-cw-13 font-semibold text-ink transition-colors duration-150"
            >
              <span>Technical metadata and custody log</span>
              {showTechnical ? (
                <ChevronDown className="w-4 h-4 text-ink-secondary" aria-hidden="true" />
              ) : (
                <ChevronRight className="w-4 h-4 text-ink-secondary" aria-hidden="true" />
              )}
            </button>
            {showTechnical && (
              <div className="p-4 space-y-4 text-cw-13 bg-surface border-t border-border">
                <div>
                  <span className="text-ink-secondary block">Full SHA-256 checksum</span>
                  <span className="font-mono text-ink break-all">{detail.sha256_hash}</span>
                </div>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <div>
                    <span className="text-ink-secondary block">File signature</span>
                    <span className="font-mono text-ink">{detail.magic_signature}</span>
                  </div>
                  <div>
                    <span className="text-ink-secondary block">Detected MIME / parser</span>
                    <span className="font-mono text-ink">
                      {detail.detected_mime} · {detail.extraction_method}
                    </span>
                  </div>
                </div>
                <div>
                  <span className="text-ink-secondary block mb-1.5">Chain of custody events</span>
                  <div className="border border-border rounded-panel divide-y divide-border max-h-44 overflow-y-auto bg-canvas">
                    {(detail.custody_events || []).map((ce) => (
                      <div
                        key={ce.custody_id}
                        className="px-3 py-2 flex items-start justify-between gap-3"
                      >
                        <div className="min-w-0">
                          <span className="font-medium text-ink">{formatBadgeLabel(ce.event_action)}</span>
                          <span className="text-ink-secondary ml-2">by {ce.actor}</span>
                          {ce.notes && <p className="text-ink-secondary mt-0.5">{ce.notes}</p>}
                        </div>
                        <span className="font-mono text-ink-secondary shrink-0 whitespace-nowrap">
                          {formatStructuredTimestamp(ce.created_at)}
                        </span>
                      </div>
                    ))}
                    {(!detail.custody_events || detail.custody_events.length === 0) && (
                      <div className="px-3 py-2 text-ink-secondary">No custody events logged yet.</div>
                    )}
                  </div>
                </div>
                <div>
                  <span className="text-ink-secondary block mb-1.5">Raw metadata</span>
                  <pre className="p-3 rounded-panel bg-canvas border border-border font-mono text-cw-13 text-ink overflow-x-auto max-h-44">
                    {JSON.stringify(detail.metadata, null, 2)}
                  </pre>
                </div>
              </div>
            )}
          </div>
        </div>
      )}
    </Drawer>
  );
};
