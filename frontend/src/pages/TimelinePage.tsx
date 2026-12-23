import React, { useEffect, useMemo, useState } from "react";
import { ExternalLink, MapPin } from "lucide-react";
import { api } from "../api";
import { InfoTip } from "../components/InfoTip";
import { LoadingCard, WorkspaceHeader } from "../components/InnovationPrimitives";
import {
  Badge,
  Checkbox,
  EmptyState,
  InlineAlert,
  Input,
  ProvenanceBlock,
  Select,
  type ProvenanceKind,
} from "../components/ui";
import {
  extractStructuredDayGroup,
  formatBadgeLabel,
  formatStructuredTimeOnly,
} from "../formatters";
import type { CaseRecord, TimelineEvent } from "../types";

interface Props {
  activeCase: CaseRecord;
  onOpenEvidence: (eid: string, sourceLoc?: string) => void;
}

function getTimelineProvenance(ev: TimelineEvent): ProvenanceKind {
  if (ev.timestamp_certainty === "conflicting") return "contradiction";
  if (
    ev.is_uncertain ||
    ev.is_missing_timestamp ||
    ev.timezone_info === "UNKNOWN" ||
    ev.is_filesystem_or_file_metadata ||
    ev.event_type === "video_frame_ocr"
  ) {
    return "automated_review";
  }
  return "automated";
}

function describeSourceContext(ev: TimelineEvent): string {
  const base = formatBadgeLabel(ev.event_type || "record");
  if (ev.timestamp_source === "media_embedded_metadata") {
    return `${base} · Media container metadata (not verified incident time)`;
  }
  if (ev.timestamp_source === "filesystem_shortcut_metadata") {
    return `${base} · Filesystem metadata (not verified incident time)`;
  }
  if (ev.timestamp_source === "document_file_metadata") {
    return `${base} · File creation metadata (not verified incident time)`;
  }
  if (ev.timestamp_source === "media_frame_offset") {
    return `${base} · Video frame OCR offset`;
  }
  if (ev.timestamp_source === "transcript_segment_offset") {
    return `${base} · Speech transcript segment`;
  }
  return base;
}

export const TimelinePage: React.FC<Props> = ({ activeCase, onOpenEvidence }) => {
  const [events, setEvents] = useState<TimelineEvent[]>([]);
  const [formats, setFormats] = useState<string[]>([]);
  const [missingCount, setMissingCount] = useState(0);
  const [uncertainCount, setUncertainCount] = useState(0);
  const [search, setSearch] = useState("");
  const [evidenceType, setEvidenceType] = useState("all");
  const [uncertainOnly, setUncertainOnly] = useState(false);
  const [conflictsOnly, setConflictsOnly] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError(null);
    api
      .getTimeline(activeCase.case_id, {
        search,
        evidence_type: evidenceType,
        uncertain_only: uncertainOnly,
      })
      .then((res) => {
        if (!active) return;
        setEvents(res.events);
        setFormats(res.available_formats);
        setMissingCount(res.missing_timestamp_count);
        setUncertainCount(res.uncertain_count);
      })
      .catch((err) => {
        if (!active) return;
        setEvents([]);
        setError(err instanceof Error ? err.message : "Failed to load timeline events.");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [activeCase.case_id, search, evidenceType, uncertainOnly]);

  const visibleEvents = useMemo(
    () =>
      conflictsOnly
        ? events.filter((ev) => ev.timestamp_certainty === "conflicting")
        : events,
    [events, conflictsOnly]
  );

  const dayGroups = useMemo(() => {
    const groups: Array<{ key: string; label: string; items: TimelineEvent[] }> = [];
    const byKey = new Map<string, { key: string; label: string; items: TimelineEvent[] }>();
    visibleEvents.forEach((ev) => {
      const rawTs = ev.is_missing_timestamp ? null : ev.timestamp_original || ev.timestamp_utc;
      const g = extractStructuredDayGroup(rawTs);
      let bucket = byKey.get(g.key);
      if (!bucket) {
        bucket = { key: g.key, label: g.label, items: [] };
        byKey.set(g.key, bucket);
        groups.push(bucket);
      }
      bucket.items.push(ev);
    });
    return groups;
  }, [visibleEvents]);

  return (
    <div className="space-y-6">
      <WorkspaceHeader
        activeCase={activeCase}
        title="Timeline"
        subtitle="Chronological events extracted from case files, preserving each source's recorded timezone."
      />

      {error && <InlineAlert tone="contradiction">{error}</InlineAlert>}

      <div className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3 text-cw-13 text-ink-secondary">
          <div className="flex flex-wrap items-center gap-1">
            <span>
              Showing <strong className="font-semibold text-ink tabular-nums">{visibleEvents.length}</strong>{" "}
              {visibleEvents.length === 1 ? "event" : "events"}
              {" · "}
              <span className="tabular-nums">{missingCount}</span> without timestamp
              {" · "}
              <span className="tabular-nums">{uncertainCount}</span> flagged for timezone or source review
            </span>
            <InfoTip text="Records are flagged when a file omits its timezone, relies on unverified container metadata, or conflicts with another record. CaseWeave never assumes a timezone when none is recorded." />
          </div>
        </div>

        <div className="bg-surface rounded-panel border border-border p-4 flex flex-wrap items-center gap-4">
          <div className="flex-1 min-w-[220px]">
            <label htmlFor="cw-timeline-search" className="sr-only">
              Filter timeline by keyword, location, or file
            </label>
            <Input
              id="cw-timeline-search"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Filter by keyword, location, or file…"
              className="h-9 text-cw-13"
            />
          </div>
          <div className="w-40">
            <label htmlFor="cw-timeline-format" className="sr-only">
              Filter by file format
            </label>
            <Select
              id="cw-timeline-format"
              value={evidenceType}
              onChange={(e) => setEvidenceType(e.target.value)}
              className="h-9 text-cw-13"
            >
              <option value="all">All formats</option>
              {formats.map((f) => (
                <option key={f} value={f}>
                  {f.toUpperCase()}
                </option>
              ))}
            </Select>
          </div>
          <Checkbox
            id="cw-timeline-uncertain"
            checked={uncertainOnly}
            onChange={(e) => setUncertainOnly(e.target.checked)}
            label="Uncertain or unknown TZ only"
          />
          <Checkbox
            id="cw-timeline-conflicts"
            checked={conflictsOnly}
            onChange={(e) => setConflictsOnly(e.target.checked)}
            label="Conflicts only"
          />
        </div>
      </div>

      {loading && events.length === 0 ? (
        <LoadingCard message="Reconstructing chronological timeline…" />
      ) : dayGroups.length === 0 ? (
        <EmptyState
          title="No timeline events match this view"
          description={
            search || evidenceType !== "all" || uncertainOnly || conflictsOnly
              ? "Clear or adjust the filters above to display all extracted timeline events."
              : "Upload and analyse evidence files to reconstruct the chronological timeline."
          }
        />
      ) : (
        <div className="space-y-8">
          {dayGroups.map((group) => (
            <section key={group.key} className="space-y-3">
              <div className="pb-2 border-b border-border flex items-baseline justify-between gap-4">
                <h2 className="text-cw-16 font-semibold text-ink">{group.label}</h2>
                <span className="text-cw-13 text-ink-secondary tabular-nums">
                  {group.items.length} {group.items.length === 1 ? "event" : "events"}
                </span>
              </div>

              <div className="bg-surface border border-border rounded-panel divide-y divide-border">
                {group.items.map((ev) => {
                  const prov = getTimelineProvenance(ev);
                  const tzUnknown = ev.timezone_info === "UNKNOWN";
                  const timeLabel = ev.is_missing_timestamp
                    ? "No timestamp"
                    : formatStructuredTimeOnly(
                        ev.timestamp_original,
                        tzUnknown ? null : ev.timezone_info
                      );

                  return (
                    <div
                      key={`${ev.event_id}-${ev.source_location}`}
                      className="p-4 flex flex-col sm:flex-row sm:items-start gap-3 sm:gap-6"
                    >
                      <div className="sm:w-44 shrink-0 space-y-1">
                        <div className="font-mono text-cw-13 font-medium text-ink tabular-nums">
                          {timeLabel}
                        </div>
                        <div className="flex flex-wrap gap-1">
                          {!ev.is_missing_timestamp && tzUnknown && (
                            <Badge tone="review">Timezone unknown</Badge>
                          )}
                          {ev.timestamp_certainty === "conflicting" && (
                            <Badge tone="contradiction">Conflict</Badge>
                          )}
                          {ev.timestamp_certainty === "approximate_or_inferred" && (
                            <Badge tone="review">Approximate</Badge>
                          )}
                        </div>
                      </div>

                      <div className="flex-1 min-w-0">
                        <ProvenanceBlock
                          kind={prov}
                          sourceLabel={describeSourceContext(ev)}
                          meta={
                            <button
                              type="button"
                              onClick={() =>
                                onOpenEvidence(ev.source_evidence_id, ev.source_location)
                              }
                              className="inline-flex items-center gap-1 font-mono text-cw-13 px-2 py-0.5 rounded-control bg-canvas hover:bg-accent-soft text-accent border border-border hover:border-accent/40 transition-colors duration-150"
                              title="Inspect source evidence at this location"
                            >
                              <span>
                                {ev.source_filename || ev.source_evidence_id}
                                {ev.source_location ? ` (${ev.source_location})` : ""}
                              </span>
                              <ExternalLink className="w-3 h-3 shrink-0" aria-hidden="true" />
                            </button>
                          }
                        >
                          <div className="space-y-2">
                            <p className="text-cw-14 text-ink leading-relaxed">{ev.description}</p>

                            {(ev.is_filesystem_or_file_metadata ||
                              ev.event_type === "video_frame_ocr") &&
                              ev.timestamp_source_note && (
                                <p className="text-cw-13 text-ink-secondary">
                                  {ev.timestamp_source_note}
                                </p>
                              )}

                            {(ev.location || ev.entities.length > 0) && (
                              <div className="flex flex-wrap items-center gap-1.5 pt-0.5">
                                {ev.location && (
                                  <Badge tone="confirmed">
                                    <MapPin className="w-3 h-3" aria-hidden="true" />
                                    {ev.location}
                                  </Badge>
                                )}
                                {ev.entities.map((ent) => (
                                  <Badge key={ent.entity_id} tone="neutral">
                                    <span className="text-ink-secondary">
                                      {formatBadgeLabel(ent.entity_type)}:
                                    </span>{" "}
                                    <span className="text-ink">{ent.label}</span>
                                  </Badge>
                                ))}
                              </div>
                            )}
                          </div>
                        </ProvenanceBlock>
                      </div>
                    </div>
                  );
                })}
              </div>
            </section>
          ))}
        </div>
      )}
    </div>
  );
};
