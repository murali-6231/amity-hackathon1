import React, { useCallback, useEffect, useRef, useState } from "react";
import cytoscape from "cytoscape";
import { Maximize2, RotateCcw, ZoomIn, ZoomOut } from "lucide-react";
import { api } from "../api";
import {
  ConnectionsGraph,
  NODE_STYLE_META,
  type GraphLayoutMode,
} from "../components/ConnectionsGraph";
import { InfoTip } from "../components/InfoTip";
import { EvidenceChipList, LoadingCard, WorkspaceHeader } from "../components/InnovationPrimitives";
import { StatusPill } from "../components/StatusPill";
import {
  Badge,
  Button,
  Checkbox,
  DataTableView,
  EmptyState,
  InlineAlert,
  Input,
  Panel,
  ProvenanceBlock,
  Select,
  type ProvenanceKind,
} from "../components/ui";
import { formatStructuredTimestamp } from "../formatters";
import { TOKENS } from "../tokens";
import type { CaseRecord, GraphPayload, GraphSupportingEvent } from "../types";

interface Props {
  activeCase: CaseRecord;
  onOpenEvidence: (eid: string, sourceLoc?: string) => void;
}

function renderBasisBadge(origin: string, confidenceBasis?: string, confidence?: number | null) {
  if (confidenceBasis === "investigator_verified") {
    return <Badge tone="confirmed">Investigator confirmed</Badge>;
  }
  if (confidenceBasis === "calibrated_similarity" && typeof confidence === "number") {
    return (
      <Badge tone="review" dashed>
        Possible match ({Math.round(confidence * 100)}% similarity)
      </Badge>
    );
  }
  if (origin === "direct") {
    return <StatusPill status="Direct record" />;
  }
  return <StatusPill status="Inferred" />;
}

function edgeProvenance(origin: string, confidenceBasis?: string): ProvenanceKind {
  if (confidenceBasis === "investigator_verified") return "confirmed";
  if (origin === "direct") return "automated";
  return "automated_review";
}

export const ConnectionsPage: React.FC<Props> = ({ activeCase, onOpenEvidence }) => {
  const cyRef = useRef<cytoscape.Core | null>(null);
  const [graph, setGraph] = useState<GraphPayload | null>(null);
  const [loading, setLoading] = useState(true);
  const [origin, setOrigin] = useState("all");
  const [entityType, setEntityType] = useState("all");
  const [relationshipType, setRelationshipType] = useState("all");
  const [evidenceFilter, setEvidenceFilter] = useState("all");
  const [includeEvidence, setIncludeEvidence] = useState(false);
  const [includeCooccurrence, setIncludeCooccurrence] = useState(false);
  const [autoCoocChecked, setAutoCoocChecked] = useState(false);
  const [layoutMode, setLayoutMode] = useState<GraphLayoutMode>("cose");
  const [search, setSearch] = useState("");
  const [focusElementId, setFocusElementId] = useState<string | null>(null);
  const [selected, setSelected] = useState<{
    kind: "node" | "edge";
    data: Record<string, unknown>;
  } | null>(null);
  const [error, setError] = useState<string | null>(null);

  const handleSelect = useCallback(
    (item: { kind: "node" | "edge"; data: Record<string, unknown> } | null) => {
      setSelected(item);
    },
    []
  );

  useEffect(() => {
    setSelected(null);
    setFocusElementId(null);
    setError(null);
    setOrigin("all");
    setEntityType("all");
    setRelationshipType("all");
    setEvidenceFilter("all");
    setSearch("");
    setIncludeCooccurrence(false);
    setAutoCoocChecked(false);
  }, [activeCase.case_id]);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError(null);
    api
      .getGraph(activeCase.case_id, {
        include_evidence: includeEvidence,
        origin,
        entity_type: entityType,
        relationship_type: relationshipType,
        evidence_id: evidenceFilter,
        include_cooccurrence: includeCooccurrence,
        search,
      })
      .then((res) => {
        if (!active) return;
        if (
          !autoCoocChecked &&
          !includeCooccurrence &&
          origin === "all" &&
          entityType === "all" &&
          relationshipType === "all" &&
          evidenceFilter === "all" &&
          !search &&
          res.edges.length === 0 &&
          (res.stats.hidden_cooccurrence_count ?? 0) > 0
        ) {
          setAutoCoocChecked(true);
          setIncludeCooccurrence(true);
          return;
        }
        setAutoCoocChecked(true);
        setGraph(res);
      })
      .catch((err) => {
        if (!active) return;
        setGraph(null);
        setError(err instanceof Error ? err.message : "Failed to load relationship graph.");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [
    activeCase.case_id,
    includeEvidence,
    origin,
    entityType,
    relationshipType,
    evidenceFilter,
    includeCooccurrence,
    search,
    autoCoocChecked,
  ]);

  const resetFilters = () => {
    setOrigin("all");
    setEntityType("all");
    setRelationshipType("all");
    setEvidenceFilter("all");
    setIncludeEvidence(false);
    setIncludeCooccurrence(false);
    setAutoCoocChecked(false);
    setSearch("");
    setFocusElementId(null);
    setSelected(null);
  };

  const activeLegendTypes = Array.from(
    new Set((graph?.nodes || []).map((n) => String(n.data.node_type || "evidence")))
  );
  const suppEvents = (
    selected?.kind === "edge" && Array.isArray(selected.data.supporting_events)
      ? selected.data.supporting_events
      : []
  ) as GraphSupportingEvent[];

  return (
    <div className="space-y-6">
      <WorkspaceHeader
        activeCase={activeCase}
        title="Connections"
        subtitle="Relationships between people, phones, vehicles, devices, and locations across case files."
      />

      {error && (
        <InlineAlert tone="contradiction" onDismiss={() => setError(null)}>
          {error}
        </InlineAlert>
      )}

      {/* Summary line + visual legend */}
      <div className="flex flex-wrap items-center justify-between gap-3 text-cw-13 text-ink-secondary">
        <div className="flex flex-wrap items-center gap-1">
          {graph ? (
            <span>
              <strong className="font-semibold text-ink tabular-nums">
                {graph.stats.node_count}
              </strong>{" "}
              entities and files ·{" "}
              <strong className="font-semibold text-ink tabular-nums">
                {graph.stats.direct_count}
              </strong>{" "}
              direct records ·{" "}
              <strong className="font-semibold text-ink tabular-nums">
                {graph.stats.inferred_count}
              </strong>{" "}
              inferred links
              {(graph.stats.hidden_cooccurrence_count ?? 0) > 0
                ? ` (${graph.stats.hidden_cooccurrence_count} co-occurrences hidden)`
                : ""}
            </span>
          ) : (
            <span>Loading relationship counts…</span>
          )}
          <InfoTip text="Solid blue lines represent direct structured records (for example, a call log row). Dashed grey lines represent inferred co-occurrences or name similarity matches that require verification." />
        </div>

        <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5">
          <span className="inline-flex items-center gap-1.5 font-medium text-ink">
            <svg width="18" height="6" viewBox="0 0 18 6" aria-hidden="true">
              <line x1="0" y1="3" x2="18" y2="3" stroke={TOKENS.accent} strokeWidth="2" />
            </svg>
            Direct record
          </span>
          <span className="inline-flex items-center gap-1.5 font-medium text-ink-secondary">
            <svg width="18" height="6" viewBox="0 0 18 6" aria-hidden="true">
              <line
                x1="0"
                y1="3"
                x2="18"
                y2="3"
                stroke={TOKENS.inkSecondary}
                strokeWidth="1.8"
                strokeDasharray="4 3"
              />
            </svg>
            Inferred
          </span>
          {(activeLegendTypes.length
            ? activeLegendTypes
            : Object.keys(NODE_STYLE_META).slice(0, 6)
          ).map((nt) => {
            const meta = NODE_STYLE_META[nt] || NODE_STYLE_META.evidence;
            return (
              <span key={nt} className="inline-flex items-center gap-1.5">
                <svg width="10" height="10" viewBox="0 0 10 10" aria-hidden="true">
                  <circle cx="5" cy="5" r="4.5" fill={meta.color} />
                </svg>
                {meta.label}
              </span>
            );
          })}
        </div>
      </div>

      {/* Filter Toolbar */}
      <div className="bg-surface rounded-panel border border-border p-4 space-y-3">
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-2.5">
          <Input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search name, phone, device, EVD…"
            className="h-9 text-cw-13"
            aria-label="Search entities or files in graph"
          />
          <Select
            aria-label="Filter by connection basis"
            value={origin}
            onChange={(e) => setOrigin(e.target.value)}
            className="h-9 text-cw-13"
          >
            <option value="all">All link types</option>
            <option value="direct">Direct records only</option>
            <option value="inferred">Inferred links only</option>
          </Select>
          <Select
            aria-label="Filter by entity type"
            value={entityType}
            onChange={(e) => setEntityType(e.target.value)}
            className="h-9 text-cw-13"
          >
            <option value="all">All categories</option>
            {(graph?.available_entity_types || []).map((et) => (
              <option key={et} value={et}>
                {NODE_STYLE_META[et]?.label || et}
              </option>
            ))}
          </Select>
          <Select
            aria-label="Filter by relationship type"
            value={relationshipType}
            onChange={(e) => setRelationshipType(e.target.value)}
            className="h-9 text-cw-13"
          >
            <option value="all">All relationships</option>
            {(graph?.available_relationship_types || []).map((rt) => (
              <option key={rt.value} value={rt.value}>
                {rt.label}
              </option>
            ))}
          </Select>
          <Select
            aria-label="Filter by evidence source"
            value={evidenceFilter}
            onChange={(e) => setEvidenceFilter(e.target.value)}
            className="h-9 text-cw-13"
          >
            <option value="all">All source files</option>
            {(graph?.available_evidence_sources || []).map((ev) => (
              <option key={ev.evidence_id} value={ev.evidence_id}>
                {ev.evidence_id} — {ev.filename}
              </option>
            ))}
          </Select>
        </div>

        <div className="pt-3 border-t border-border flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-4">
            <Checkbox
              id="cw-conn-cooc"
              checked={includeCooccurrence}
              onChange={(e) => {
                setAutoCoocChecked(true);
                setIncludeCooccurrence(e.target.checked);
              }}
              label="Show co-occurrence links"
            />
            <Checkbox
              id="cw-conn-files"
              checked={includeEvidence}
              onChange={(e) => setIncludeEvidence(e.target.checked)}
              label="Show source file nodes"
            />
          </div>

          <div className="flex flex-wrap items-center gap-1.5">
            <div className="w-52">
              <Select
                aria-label="Graph layout algorithm"
                value={layoutMode}
                onChange={(e) => setLayoutMode(e.target.value as GraphLayoutMode)}
                className="h-8 text-cw-13"
              >
                <option value="cose">Force-directed layout</option>
                <option value="concentric">Concentric layout</option>
                <option value="breadthfirst">Hierarchy layout</option>
                <option value="circle">Circle layout</option>
              </Select>
            </div>
            <Button
              variant="secondary"
              size="sm"
              onClick={() => cyRef.current?.zoom((cyRef.current?.zoom() || 1) * 1.2)}
              title="Zoom in"
              aria-label="Zoom in"
              className="px-2"
            >
              <ZoomIn className="w-3.5 h-3.5" aria-hidden="true" />
            </Button>
            <Button
              variant="secondary"
              size="sm"
              onClick={() => cyRef.current?.zoom((cyRef.current?.zoom() || 1) * 0.8)}
              title="Zoom out"
              aria-label="Zoom out"
              className="px-2"
            >
              <ZoomOut className="w-3.5 h-3.5" aria-hidden="true" />
            </Button>
            <Button
              variant="secondary"
              size="sm"
              onClick={() => cyRef.current?.fit(undefined, 40)}
              title="Fit graph to view"
              aria-label="Fit graph to view"
              className="px-2"
            >
              <Maximize2 className="w-3.5 h-3.5" aria-hidden="true" />
            </Button>
            <Button variant="secondary" size="sm" onClick={resetFilters}>
              <RotateCcw className="w-3.5 h-3.5" aria-hidden="true" />
              Reset
            </Button>
          </div>
        </div>
      </div>

      {/* Graph Canvas + Inspector */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
        <div className="lg:col-span-8">
          {loading && !graph ? (
            <LoadingCard message={`Loading relationship graph for ${activeCase.case_id}…`} />
          ) : graph && graph.nodes.length > 0 ? (
            <ConnectionsGraph
              graph={graph}
              layoutMode={layoutMode}
              focusElementId={focusElementId}
              onSelect={handleSelect}
              cyRefOut={cyRef}
            />
          ) : (
            <EmptyState
              title="No matching connections"
              description={
                (graph?.stats.hidden_cooccurrence_count ?? 0) > 0
                  ? `${graph!.stats.hidden_cooccurrence_count} co-occurrence links are hidden. Check "Show co-occurrence links" above to inspect them.`
                  : "Upload and analyse related evidence files or clear the filters above."
              }
            />
          )}
        </div>

        <div className="lg:col-span-4">
          <Panel
            title={
              selected?.kind === "edge"
                ? "Link provenance"
                : selected?.kind === "node"
                  ? "Selected entity"
                  : "Connection inspector"
            }
          >
            {!selected ? (
              <p className="text-cw-13 text-ink-secondary leading-relaxed">
                Select any node or line on the graph—or click a row in the table below—to inspect the extracted records supporting that connection.
              </p>
            ) : selected.kind === "edge" ? (
              <div className="space-y-4 text-cw-13">
                <ProvenanceBlock
                  kind={edgeProvenance(
                    String(selected.data.relationship_origin || "inferred"),
                    selected.data.confidence_basis
                      ? String(selected.data.confidence_basis)
                      : undefined
                  )}
                  sourceLabel={
                    String(selected.data.relationship_origin) === "direct"
                      ? "Direct record"
                      : "Inferred link"
                  }
                >
                  <div className="space-y-1">
                    <div className="font-semibold text-ink break-words">
                      {String(selected.data.source_label || "")}
                    </div>
                    <div className="text-cw-13 text-accent font-medium">
                      → {String(selected.data.label || "")}
                    </div>
                    <div className="font-semibold text-ink break-words">
                      {String(selected.data.target_label || "")}
                    </div>
                  </div>
                </ProvenanceBlock>

                <div className="flex flex-wrap items-center gap-2">
                  {renderBasisBadge(
                    String(selected.data.relationship_origin || "inferred"),
                    selected.data.confidence_basis
                      ? String(selected.data.confidence_basis)
                      : undefined,
                    typeof selected.data.confidence === "number" ? selected.data.confidence : null
                  )}
                  <Badge tone="neutral">
                    Occurrences: {String(selected.data.weight ?? 1)}
                  </Badge>
                </div>

                <p className="text-ink-secondary leading-relaxed">
                  <strong className="font-medium text-ink">Basis:</strong>{" "}
                  {String(selected.data.match_reason || selected.data.description || "—")}
                </p>

                {Boolean(selected.data.first_seen || selected.data.last_seen) && (
                  <div className="text-ink-secondary">
                    <strong className="font-medium text-ink">Recorded window:</strong>{" "}
                    <span className="font-mono">
                      {formatStructuredTimestamp(String(selected.data.first_seen || ""))}
                    </span>
                    {Boolean(
                      selected.data.last_seen &&
                        selected.data.last_seen !== selected.data.first_seen
                    ) && (
                      <>
                        {" → "}
                        <span className="font-mono">
                          {formatStructuredTimestamp(String(selected.data.last_seen || ""))}
                        </span>
                      </>
                    )}
                  </div>
                )}

                {Array.isArray(selected.data.supporting_evidence_ids) &&
                  selected.data.supporting_evidence_ids.length > 0 && (
                    <div className="space-y-1.5">
                      <div className="font-medium text-ink">Supporting files</div>
                      <EvidenceChipList
                        ids={selected.data.supporting_evidence_ids as string[]}
                        onOpenEvidence={(eid) => onOpenEvidence(eid)}
                      />
                    </div>
                  )}

                {suppEvents.length > 0 && (
                  <div className="pt-3 border-t border-border space-y-2 max-h-60 overflow-y-auto">
                    <div className="font-medium text-ink">Supporting records</div>
                    <div className="divide-y divide-border border border-border rounded-panel bg-canvas">
                      {suppEvents.map((ev) => (
                        <div key={ev.event_id} className="p-3 space-y-1">
                          <div className="flex items-center justify-between gap-2">
                            <button
                              type="button"
                              onClick={() => onOpenEvidence(ev.evidence_id, ev.source_location)}
                              className="font-mono text-accent hover:text-accent-hover hover:underline"
                            >
                              {ev.evidence_id}
                            </button>
                            <span className="text-ink-secondary truncate">{ev.source_location}</span>
                          </div>
                          {ev.timestamp && (
                            <div className="font-mono text-ink-secondary">
                              {formatStructuredTimestamp(ev.timestamp)}
                            </div>
                          )}
                          <p className="text-ink break-words">{ev.description}</p>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            ) : (
              <div className="space-y-3 text-cw-13">
                <div className="flex items-center gap-2">
                  <svg width="10" height="10" viewBox="0 0 10 10" aria-hidden="true">
                    <circle
                      cx="5"
                      cy="5"
                      r="4.5"
                      fill={
                        NODE_STYLE_META[String(selected.data.node_type || "evidence")]?.color ||
                        TOKENS.inkSecondary
                      }
                    />
                  </svg>
                  <span className="text-ink-secondary">
                    {NODE_STYLE_META[String(selected.data.node_type || "evidence")]?.label ||
                      String(selected.data.node_type || "")}
                  </span>
                </div>
                <div className="text-cw-16 font-semibold text-ink break-words">
                  {String(selected.data.label || selected.data.id)}
                </div>
                {selected.data.mention_count !== undefined && (
                  <div className="text-ink-secondary tabular-nums">
                    Mentions: <strong className="text-ink">{String(selected.data.mention_count)}</strong>{" "}
                    · Connected links:{" "}
                    <strong className="text-ink">{String(selected.data.degree ?? 0)}</strong>
                  </div>
                )}
                {Boolean(selected.data.first_seen || selected.data.last_seen) && (
                  <div className="text-ink-secondary">
                    Seen:{" "}
                    <span className="font-mono">
                      {formatStructuredTimestamp(String(selected.data.first_seen || ""))}
                    </span>
                    {Boolean(
                      selected.data.last_seen &&
                        selected.data.last_seen !== selected.data.first_seen
                    ) && (
                      <>
                        {" → "}
                        <span className="font-mono">
                          {formatStructuredTimestamp(String(selected.data.last_seen || ""))}
                        </span>
                      </>
                    )}
                  </div>
                )}
                {Boolean(selected.data.evidence_id) && (
                  <Button
                    variant="secondary"
                    size="sm"
                    onClick={() => onOpenEvidence(String(selected.data.evidence_id))}
                  >
                    Inspect {String(selected.data.evidence_id)}
                  </Button>
                )}
                {Array.isArray(selected.data.source_evidence_ids) &&
                  selected.data.source_evidence_ids.length > 0 && (
                    <div className="space-y-1.5">
                      <div className="font-medium text-ink">Appears in files</div>
                      <EvidenceChipList
                        ids={selected.data.source_evidence_ids as string[]}
                        onOpenEvidence={(eid) => onOpenEvidence(eid)}
                      />
                    </div>
                  )}
              </div>
            )}
          </Panel>
        </div>
      </div>

      {graph && graph.connections.length > 0 && (
        <Panel
          title={`Connection list (${graph.connections.length})`}
          description="Select any row to highlight that connection on the graph."
          padded={false}
        >
          <DataTableView
            dense
            flush
            rows={graph.connections.slice(0, 80)}
            rowKey={(c) => c.edge_id}
            selectedKey={focusElementId}
            onRowClick={(c) => setFocusElementId(c.edge_id)}
            columns={[
              {
                key: "source",
                header: "Source",
                render: (c) => (
                  <div>
                    <div className="font-medium text-ink">{c.source_label}</div>
                    <div className="text-ink-secondary">
                      {NODE_STYLE_META[c.source_type]?.label || c.source_type}
                    </div>
                  </div>
                ),
              },
              {
                key: "rel",
                header: "Relationship",
                render: (c) => <span className="font-medium text-accent">{c.relationship}</span>,
              },
              {
                key: "target",
                header: "Target",
                render: (c) => (
                  <div>
                    <div className="font-medium text-ink">{c.target_label}</div>
                    <div className="text-ink-secondary">
                      {NODE_STYLE_META[c.target_type]?.label || c.target_type}
                    </div>
                  </div>
                ),
              },
              {
                key: "basis",
                header: "Basis",
                render: (c) => renderBasisBadge(c.origin, c.confidence_basis, c.confidence),
              },
              {
                key: "why",
                header: "Reason",
                render: (c) => {
                  const reason = c.match_reason || c.description || "—";
                  return (
                    <div
                      tabIndex={reason.length > 75 ? 0 : undefined}
                      title={reason}
                      className="text-ink-secondary max-w-xs line-clamp-2 focus:line-clamp-none rounded-control"
                    >
                      {reason}
                    </div>
                  );
                },
              },
              {
                key: "evidence",
                header: "Source files",
                render: (c) => (
                  <div onClick={(e) => e.stopPropagation()}>
                    <EvidenceChipList
                      ids={c.supporting_evidence_ids}
                      onOpenEvidence={(eid) =>
                        onOpenEvidence(eid, c.supporting_events?.[0]?.source_location)
                      }
                    />
                  </div>
                ),
              },
            ]}
          />
        </Panel>
      )}
    </div>
  );
};
