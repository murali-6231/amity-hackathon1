import React, { useEffect, useState } from "react";
import { AlertCircle, Clock, ExternalLink, MapPin } from "lucide-react";
import { api } from "../api";
import { InfoTip } from "../components/InfoTip";
import type { CaseRecord, TimelineEvent } from "../types";

interface Props {
  activeCase: CaseRecord;
  onOpenEvidence: (eid: string, sourceLoc?: string) => void;
}

export const TimelinePage: React.FC<Props> = ({ activeCase, onOpenEvidence }) => {
  const [events, setEvents] = useState<TimelineEvent[]>([]);
  const [formats, setFormats] = useState<string[]>([]);
  const [missingCount, setMissingCount] = useState(0);
  const [uncertainCount, setUncertainCount] = useState(0);
  const [search, setSearch] = useState("");
  const [evidenceType, setEvidenceType] = useState("all");
  const [uncertainOnly, setUncertainOnly] = useState(false);

  useEffect(() => {
    api
      .getTimeline(activeCase.case_id, { search, evidence_type: evidenceType, uncertain_only: uncertainOnly })
      .then((res) => {
        setEvents(res.events);
        setFormats(res.available_formats);
        setMissingCount(res.missing_timestamp_count);
        setUncertainCount(res.uncertain_count);
      })
      .catch(() => setEvents([]));
  }, [activeCase.case_id, search, evidenceType, uncertainOnly]);

  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-xl font-bold text-slate-100">
          Investigation Timeline
          <InfoTip text="Events from all uploaded files sorted chronologically. When a file does not record a timezone, CASEWEAVE preserves the original time and marks the timezone as UNKNOWN." />
        </h1>
        <p className="text-xs text-slate-400 mt-0.5">
          Showing {events.length} event(s) · {missingCount} missing timestamps · {uncertainCount} flagged/unknown timezone
        </p>
      </div>

      <div className="bg-[#101929] rounded-xl border border-[#1f2f47] p-3.5 flex flex-wrap items-center gap-3 text-xs">
        <input
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder="Filter timeline by keyword, location, or file..."
          className="flex-1 min-w-[220px] px-3 py-2 text-xs cw-input-dark"
        />
        <select
          value={evidenceType}
          onChange={(e) => setEvidenceType(e.target.value)}
          className="px-3 py-2 text-xs cw-input-dark"
        >
          <option value="all">All File Types</option>
          {formats.map((f) => (
            <option key={f} value={f}>{f.toUpperCase()}</option>
          ))}
        </select>
        <label className="inline-flex items-center gap-1.5 text-slate-300 cursor-pointer">
          <input type="checkbox" checked={uncertainOnly} onChange={(e) => setUncertainOnly(e.target.checked)} />
          Show only uncertain / missing-timezone records
        </label>
      </div>

      <div className="space-y-2.5">
        {events.map((ev) => {
          const isMetaOnly = Boolean(ev.is_filesystem_or_file_metadata);
          const isVideoFrameOcr = ev.event_type === "video_frame_ocr";
          const isVideoRec = ev.event_type === "video_recording";
          const certaintyLabel = (() => {
            switch (ev.timestamp_certainty) {
              case "exact_known_tz": return "Exact (known TZ)";
              case "exact_unknown_tz": return "Exact (unknown TZ)";
              case "date_only": return "Date only";
              case "approximate_or_inferred": return "Approximate / inferred";
              case "conflicting": return "Conflicting";
              case "missing": return "Missing timestamp";
              default: return null;
            }
          })();
          const certaintyCls =
            ev.timestamp_certainty === "exact_known_tz"
              ? "bg-teal-500/15 text-teal-200 border border-teal-500/35"
              : ev.timestamp_certainty === "conflicting"
                ? "bg-rose-500/15 text-rose-200 border border-rose-500/35"
                : ev.timestamp_certainty === "approximate_or_inferred" || ev.timestamp_certainty === "exact_unknown_tz" || ev.timestamp_certainty === "date_only"
                  ? "bg-amber-500/15 text-amber-200 border border-amber-500/35"
                  : "bg-slate-700/40 text-slate-300 border border-slate-500/40";
          const sourceBadge =
            ev.timestamp_source === "media_embedded_metadata"
              ? "Media Metadata (NOT incident time)"
              : ev.timestamp_source === "filesystem_shortcut_metadata"
                ? "Filesystem Metadata (NOT incident time)"
                : ev.timestamp_source === "document_file_metadata"
                  ? "File Creation Metadata (NOT incident time)"
                  : ev.timestamp_source === "media_frame_offset"
                    ? "Video Frame Offset (OCR derived)"
                    : ev.timestamp_source === "transcript_segment_offset"
                      ? "Transcript Segment Offset"
                      : null;

          return (
            <div
              key={`${ev.event_id}-${ev.source_location}`}
              className={`p-4 rounded-xl border transition ${
                ev.is_missing_timestamp
                  ? "bg-amber-950/20 border-amber-500/35"
                  : isVideoFrameOcr
                    ? "bg-blue-950/20 border-blue-500/35"
                    : "bg-[#101929] border-[#1f2f47]"
              }`}
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-2 text-xs">
                  <span className="inline-flex items-center gap-1 font-mono font-semibold text-cyan-300">
                    <Clock className="w-3.5 h-3.5" />
                    {ev.timestamp_original || "No timestamp"}
                  </span>
                  {ev.timestamp_utc && ev.timestamp_utc !== ev.timestamp_original && (
                    <span className="font-mono text-[11px] text-slate-400">
                      UTC: {ev.timestamp_utc}
                    </span>
                  )}
                  <span
                    className={`px-2 py-0.5 rounded-full text-[11px] font-medium border ${
                      ev.timezone_info === "UNKNOWN"
                        ? "bg-amber-500/15 text-amber-200 border-amber-500/35"
                        : "bg-[#090f1a] text-slate-300 border-[#2d415f]"
                    }`}
                  >
                    TZ: {ev.timezone_info}
                  </span>
                  {certaintyLabel && (
                    <span className={`px-2 py-0.5 rounded-full text-[10px] font-semibold ${certaintyCls}`}>
                      {certaintyLabel}
                    </span>
                  )}
                  {sourceBadge && (
                    <span
                      className={`px-2 py-0.5 rounded-full text-[10px] font-semibold border ${
                        isMetaOnly
                          ? "bg-amber-500/15 text-amber-200 border-amber-500/35"
                          : isVideoFrameOcr
                            ? "bg-blue-500/15 text-blue-200 border-blue-500/35"
                            : "bg-slate-700/40 text-slate-300 border-slate-500/40"
                      }`}
                      title={ev.timestamp_source_note || undefined}
                    >
                      {sourceBadge}
                    </span>
                  )}
                  {ev.is_uncertain && (
                    <span className="inline-flex items-center gap-1 text-[11px] text-amber-300 font-medium">
                      <AlertCircle className="w-3.5 h-3.5" /> Needs verification
                    </span>
                  )}
                </div>

                <button
                  onClick={() => onOpenEvidence(ev.source_evidence_id, ev.source_location)}
                  className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-xs font-medium bg-[#162236] hover:bg-[#1e2f4b] border border-[#2d415f] text-cyan-200"
                  title={isVideoFrameOcr || isVideoRec ? "Open Video Evidence Viewer at this frame/record" : "Inspect source evidence"}
                >
                  <span>
                    {ev.source_filename || ev.source_evidence_id} ({ev.source_location})
                  </span>
                  <ExternalLink className="w-3 h-3" />
                </button>
              </div>

              <p className="text-sm text-slate-200 mt-2">{ev.description}</p>

              {(isMetaOnly || isVideoFrameOcr) && ev.timestamp_source_note && (
                <p className="text-[11px] text-slate-400 mt-1">{ev.timestamp_source_note}</p>
              )}

              <div className="flex flex-wrap items-center gap-2 mt-2">
                {ev.location && (
                  <span className="inline-flex items-center gap-1 text-xs px-2 py-0.5 rounded-full bg-teal-500/15 text-teal-200 border border-teal-500/35">
                    <MapPin className="w-3 h-3" />
                    {ev.location}
                  </span>
                )}
                {ev.entities.map((ent) => (
                  <span key={ent.entity_id} className="text-xs px-2 py-0.5 rounded-full bg-[#090f1a] border border-[#2d415f] text-slate-300">
                    <span className="text-slate-500 mr-1">{ent.entity_type}:</span>
                    {ent.label}
                  </span>
                ))}
              </div>
            </div>
          );
        })}
        {events.length === 0 && (
          <div className="bg-[#101929] rounded-2xl border border-[#1f2f47] p-10 text-center text-sm text-slate-400">
            No timeline events available yet. Upload and analyse evidence files to reconstruct the timeline.
          </div>
        )}
      </div>
    </div>
  );
};
