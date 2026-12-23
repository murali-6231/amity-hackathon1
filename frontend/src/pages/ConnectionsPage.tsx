import React, { useCallback, useEffect, useRef, useState } from "react";
import cytoscape from "cytoscape";
import { Eye, ExternalLink, Maximize2, RotateCcw, ZoomIn, ZoomOut } from "lucide-react";
import { api } from "../api";
import { ConnectionsGraph, NODE_STYLE_META, type GraphLayoutMode } from "../components/ConnectionsGraph";
import { InfoTip } from "../components/InfoTip";
import { StatusPill } from "../components/StatusPill";
import type { CaseRecord, GraphPayload, GraphSupportingEvent } from "../types";

interface Props {
  activeCase: CaseRecord;
  onOpenEvidence: (eid: string, sourceLoc?: string) => void;
}

function renderBasisBadge(origin: string, confidenceBasis?: string, confidence?: number | null) {
  if (confidenceBasis === "investigator_verified") {
    return (
      <span className="inline-flex items-center px-2 py-0.5 text-[10px] font-semibold rounded-full bg-teal-500/15 text-teal-200 border border-teal-500/35">
        Investigator Confirmed
      </span>
    );
  }
  if (confidenceBasis === "calibrated_similarity" && typeof confidence === "number") {
    return (
      <span className="inline-flex items-center px-2 py-0.5 text-[10px] font-semibold rounded-full bg-amber-500/15 text-amber-200 border border-amber-500/35">
        Possible Match · {Math.round(confidence * 100)}% name similarity
      </span>
    );
  }
  if (origin === "direct") {
    return <StatusPill status="Direct Record" />;
  }
  return <StatusPill status="Inferred" />;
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
  const [selected, setSelected] = useState<{ kind: "node" | "edge"; data: Record<string, unknown> } | null>(null);
  const [error, setError] = useState<string | null>(null);

  const handleSelect = useCallback((item: { kind: "node" | "edge"; data: Record<string, unknown> } | null) => {
    setSelected(item);
  }, []);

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
  }, [activeCase.case_id, includeEvidence, origin, entityType, relationshipType, evidenceFilter, includeCooccurrence, search, autoCoocChecked]);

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

  const activeLegendTypes = Array.from(new Set((graph?.nodes || []).map((n) => String(n.data.node_type || "evidence"))));
  const suppEvents = (selected?.kind === "edge" && Array.isArray(selected.data.supporting_events) ? selected.data.supporting_events : []) as GraphSupportingEvent[];

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold text-slate-100">
            Connections &amp; Entity Relationships
            <InfoTip text="Solid cyan/blue edges come directly from structured evidence records. Dashed amber edges represent unverified co-occurrence or similarity matches requiring human review." />
          </h1>
          <p className="text-xs text-slate-400">
            Understand who is connected to whom, why they are linked, which evidence proves it, and whether it is direct or inferred. Scoped strictly to <b className="text-slate-200">{activeCase.case_id}</b>.
          </p>
        </div>
        {graph && (
          <div className="flex flex-wrap gap-2 text-xs font-medium bg-[#101929] px-3.5 py-2 rounded-xl border border-[#1f2f47] text-slate-300">
            <span>Entities / Files: <b className="text-slate-100">{graph.stats.node_count}</b></span>
            <span className="text-cyan-300">Direct: <b>{graph.stats.direct_count}</b></span>
            <span className="text-amber-300">Inferred: <b>{graph.stats.inferred_count}</b></span>
            {(graph.stats.hidden_cooccurrence_count ?? 0) > 0 && (
              <span className="text-slate-400">
                (Hidden co-occurrences: <b>{graph.stats.hidden_cooccurrence_count}</b>)
              </span>
            )}
          </div>
        )}
      </div>

      {error && (
        <div className="p-3 rounded-xl bg-rose-950/50 border border-rose-500/40 text-xs text-rose-200">{error}</div>
      )}

      {/* Filter Toolbar */}
      <div className="bg-[#101929] rounded-xl border border-[#1f2f47] p-3 space-y-2.5 text-xs">
        <div className="flex flex-wrap items-center gap-2">
          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search person, phone, email, device, IP, EVD..."
            className="px-3 py-1.5 text-xs cw-input-dark min-w-[210px] flex-1"
          />
          <select aria-label="Filter by connection basis" value={origin} onChange={(e) => setOrigin(e.target.value)} className="px-2.5 py-1.5 text-xs cw-input-dark">
            <option value="all">All Bases (Direct + Inferred)</option>
            <option value="direct">Direct Source Records Only</option>
            <option value="inferred">Inferred / Unverified Only</option>
          </select>
          <select aria-label="Filter by entity type" value={entityType} onChange={(e) => setEntityType(e.target.value)} className="px-2.5 py-1.5 text-xs cw-input-dark">
            <option value="all">All Entity Types</option>
            {(graph?.available_entity_types || []).map((et) => (
              <option key={et} value={et}>{NODE_STYLE_META[et]?.label || et}</option>
            ))}
          </select>
          <select aria-label="Filter by relationship type" value={relationshipType} onChange={(e) => setRelationshipType(e.target.value)} className="px-2.5 py-1.5 text-xs cw-input-dark">
            <option value="all">All Relationship Types</option>
            {(graph?.available_relationship_types || []).map((rt) => (
              <option key={rt.value} value={rt.value}>{rt.label}</option>
            ))}
          </select>
          <select aria-label="Filter by evidence source" value={evidenceFilter} onChange={(e) => setEvidenceFilter(e.target.value)} className="px-2.5 py-1.5 text-xs cw-input-dark max-w-[220px]">
            <option value="all">All Evidence Sources</option>
            {(graph?.available_evidence_sources || []).map((ev) => (
              <option key={ev.evidence_id} value={ev.evidence_id}>{ev.evidence_id} — {ev.filename}</option>
            ))}
          </select>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2 pt-1 border-t border-[#1f2f47]">
          <div className="flex flex-wrap items-center gap-4">
            <label className="inline-flex items-center gap-1.5 text-slate-300 cursor-pointer">
              <input type="checkbox" checked={includeCooccurrence} onChange={(e) => { setAutoCoocChecked(true); setIncludeCooccurrence(e.target.checked); }} />
              Show unverified co-occurrence links
            </label>
            <label className="inline-flex items-center gap-1.5 text-slate-300 cursor-pointer">
              <input type="checkbox" checked={includeEvidence} onChange={(e) => setIncludeEvidence(e.target.checked)} />
              Include source file nodes
            </label>
          </div>
          <div className="flex flex-wrap items-center gap-1.5">
            <select aria-label="Graph layout algorithm" value={layoutMode} onChange={(e) => setLayoutMode(e.target.value as GraphLayoutMode)} className="px-2.5 py-1 text-xs cw-input-dark">
              <option value="cose">Layout: Force-Directed</option>
              <option value="concentric">Layout: Hub Concentric</option>
              <option value="breadthfirst">Layout: Hierarchy</option>
              <option value="circle">Layout: Circle</option>
            </select>
            <button onClick={() => cyRef.current?.zoom((cyRef.current?.zoom() || 1) * 1.2)} className="p-1.5 rounded-lg border border-[#2d415f] bg-[#162236] hover:bg-[#1e2f4b] text-slate-200" title="Zoom in"><ZoomIn className="w-4 h-4" /></button>
            <button onClick={() => cyRef.current?.zoom((cyRef.current?.zoom() || 1) * 0.8)} className="p-1.5 rounded-lg border border-[#2d415f] bg-[#162236] hover:bg-[#1e2f4b] text-slate-200" title="Zoom out"><ZoomOut className="w-4 h-4" /></button>
            <button onClick={() => cyRef.current?.fit(undefined, 40)} className="p-1.5 rounded-lg border border-[#2d415f] bg-[#162236] hover:bg-[#1e2f4b] text-slate-200" title="Fit to screen"><Maximize2 className="w-4 h-4" /></button>
            <button onClick={resetFilters} className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border border-[#2d415f] bg-[#162236] hover:bg-[#1e2f4b] text-slate-200" title="Reset filters"><RotateCcw className="w-3.5 h-3.5" /> Reset</button>
          </div>
        </div>
      </div>

      {/* Legend */}
      <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5 px-3.5 py-2 bg-[#101929] rounded-xl border border-[#1f2f47] text-[11px] text-slate-300">
        <span className="font-semibold text-cyan-300">─── Direct Record</span>
        <span className="font-semibold text-amber-300">- - - Inferred / Unverified</span>
        <span className="text-[#2d415f]">|</span>
        {(activeLegendTypes.length ? activeLegendTypes : Object.keys(NODE_STYLE_META).slice(0, 7)).map((nt) => {
          const meta = NODE_STYLE_META[nt] || NODE_STYLE_META.evidence;
          return (
            <span key={nt} className="inline-flex items-center gap-1.5">
              <span className="w-2.5 h-2.5 rounded-full shrink-0" style={{ backgroundColor: meta.color }} />
              {meta.label}
            </span>
          );
        })}
      </div>

      {/* Graph Canvas + Inspector */}
      <div className="grid grid-cols-1 lg:grid-cols-4 gap-4">
        <div className="lg:col-span-3">
          {loading && !graph ? (
            <div className="h-[540px] bg-[#090f1a] rounded-xl border border-[#1f2f47] flex items-center justify-center text-xs text-slate-400">
              Loading relationship graph for {activeCase.case_id}...
            </div>
          ) : graph && graph.nodes.length > 0 ? (
            <ConnectionsGraph
              graph={graph}
              layoutMode={layoutMode}
              focusElementId={focusElementId}
              onSelect={handleSelect}
              cyRefOut={cyRef}
            />
          ) : (
            <div className="h-[540px] bg-[#090f1a] rounded-xl border border-[#1f2f47] flex flex-col items-center justify-center text-center px-6 gap-2">
              <div className="text-sm font-semibold text-slate-200">No Matching Connections Shown</div>
              <div className="text-xs text-slate-400 max-w-md">
                {(graph?.stats.hidden_cooccurrence_count ?? 0) > 0
                  ? `${graph!.stats.hidden_cooccurrence_count} unverified co-occurrence link(s) are currently hidden. Check "Show unverified co-occurrence links" above to inspect them.`
                  : "Upload and analyse related evidence files (chats, call logs, emails, CSVs, transcripts) or clear filters above."}
              </div>
            </div>
          )}
        </div>

        <div className="bg-[#101929] rounded-xl border border-[#1f2f47] p-4 space-y-3 text-xs overflow-y-auto max-h-[540px]">
          <div className="font-semibold text-slate-100 border-b border-[#1f2f47] pb-2">
            {selected?.kind === "edge" ? "Connection Provenance" : selected?.kind === "node" ? "Selected Entity / File" : "Connection Inspector"}
          </div>

          {!selected ? (
            <p className="text-slate-400 leading-relaxed">
              Click any node, line, or row in the table below to highlight its neighborhood and inspect the exact extracted evidence supporting that connection.
            </p>
          ) : selected.kind === "edge" ? (
            <div className="space-y-3">
              <div className="p-2.5 rounded-lg bg-[#090f1a] border border-[#1f2f47] space-y-1">
                <div className="text-[10px] uppercase tracking-wider text-slate-400">Relationship</div>
                <div className="font-semibold text-slate-100 break-words">{String(selected.data.source_label || "")}</div>
                <div className="text-cyan-300 font-semibold text-[11px]">↓ {String(selected.data.label || "")}</div>
                <div className="font-semibold text-slate-100 break-words">{String(selected.data.target_label || "")}</div>
              </div>

              <div className="flex flex-wrap items-center gap-1.5">
                {renderBasisBadge(
                  String(selected.data.relationship_origin || "inferred"),
                  selected.data.confidence_basis ? String(selected.data.confidence_basis) : undefined,
                  typeof selected.data.confidence === "number" ? selected.data.confidence : null
                )}
                <span className="text-[10px] px-2 py-0.5 rounded bg-[#090f1a] border border-[#2d415f] text-slate-300">
                  Occurrences: {String(selected.data.weight ?? 1)}
                </span>
              </div>

              <div className="p-2.5 rounded-lg bg-cyan-950/25 border border-cyan-500/30 text-slate-200 leading-relaxed">
                <b>Why connected:</b> {String(selected.data.match_reason || selected.data.description || "")}
              </div>

              {Boolean(selected.data.first_seen || selected.data.last_seen) && (
                <div className="text-[11px] text-slate-400">
                  <b>Time window:</b> {String(selected.data.first_seen || "Unknown")}
                  {Boolean(selected.data.last_seen && selected.data.last_seen !== selected.data.first_seen) ? ` → ${String(selected.data.last_seen)}` : ""}
                </div>
              )}

              {Array.isArray(selected.data.supporting_evidence_ids) && selected.data.supporting_evidence_ids.length > 0 && (
                <div className="space-y-1.5">
                  <div className="font-semibold text-slate-300">Supporting Source Files</div>
                  <div className="flex flex-wrap gap-1.5">
                    {(selected.data.supporting_evidence_ids as string[]).map((eid) => (
                      <button
                        key={eid}
                        onClick={() => onOpenEvidence(eid)}
                        className="inline-flex items-center gap-1 font-mono text-[11px] px-2 py-1 rounded-lg bg-cyan-600 hover:bg-cyan-500 text-white"
                      >
                        <ExternalLink className="w-3 h-3" />
                        {eid}
                      </button>
                    ))}
                  </div>
                </div>
              )}

              {suppEvents.length > 0 && (
                <div className="space-y-1.5 pt-2 border-t border-[#1f2f47]">
                  <div className="font-semibold text-slate-300">Supporting Extracted Records</div>
                  <div className="space-y-2">
                    {suppEvents.map((ev) => (
                      <div key={ev.event_id} className="p-2.5 rounded-lg bg-[#090f1a] border border-[#1f2f47] space-y-1 text-[11px]">
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-mono font-semibold text-cyan-300">{ev.evidence_id}</span>
                          <span className="text-slate-400 truncate">{ev.source_location}</span>
                        </div>
                        {ev.timestamp && <div className="font-mono text-[10px] text-slate-400">{ev.timestamp}</div>}
                        <div className="text-slate-200 break-words">{ev.description}</div>
                        <button onClick={() => onOpenEvidence(ev.evidence_id, ev.source_location)} className="text-cyan-300 font-medium hover:underline inline-flex items-center gap-1">
                          <Eye className="w-3 h-3" /> Open in Evidence Vault
                        </button>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>
          ) : (
            <div className="space-y-2.5">
              <div className="flex items-center gap-2">
                <span className="w-3 h-3 rounded-full shrink-0" style={{ backgroundColor: NODE_STYLE_META[String(selected.data.node_type || "evidence")]?.color || "#64748B" }} />
                <span className="text-[11px] uppercase tracking-wider text-slate-400">
                  {NODE_STYLE_META[String(selected.data.node_type || "evidence")]?.label || String(selected.data.node_type || "")}
                </span>
              </div>
              <div className="font-bold text-sm text-slate-100 break-words">{String(selected.data.label || selected.data.id)}</div>
              {selected.data.mention_count !== undefined && (
                <div className="text-slate-300">
                  Mentions: <b>{String(selected.data.mention_count)}</b> · Connected links: <b>{String(selected.data.degree ?? 0)}</b>
                </div>
              )}
              {Boolean(selected.data.first_seen || selected.data.last_seen) && (
                <div className="text-[11px] text-slate-400">
                  Seen: {String(selected.data.first_seen || "?")} → {String(selected.data.last_seen || "?")}
                </div>
              )}
              {Boolean(selected.data.evidence_id) && (
                <button onClick={() => onOpenEvidence(String(selected.data.evidence_id))} className="w-full py-2 rounded-lg bg-cyan-600 hover:bg-cyan-500 text-white font-semibold">
                  Open Source File {String(selected.data.evidence_id)}
                </button>
              )}
              {Array.isArray(selected.data.source_evidence_ids) && selected.data.source_evidence_ids.length > 0 && (
                <div className="space-y-1">
                  <div className="font-semibold text-slate-300">Appears In Evidence Files</div>
                  <div className="flex flex-wrap gap-1">
                    {(selected.data.source_evidence_ids as string[]).map((eid) => (
                      <button
                        key={eid}
                        onClick={() => onOpenEvidence(eid)}
                        className="font-mono text-[11px] px-2 py-0.5 rounded bg-cyan-500/15 hover:bg-cyan-500/25 text-cyan-200 border border-cyan-500/35"
                      >
                        {eid}
                      </button>
                    ))}
                  </div>
                </div>
              )}
            </div>
          )}
        </div>
      </div>

      {/* Summary Table */}
      {graph && graph.connections.length > 0 && (
        <div className="bg-[#101929] rounded-2xl border border-[#1f2f47] overflow-hidden">
          <div className="px-5 py-3 border-b border-[#1f2f47] flex items-center justify-between text-xs">
            <span className="font-semibold text-slate-200">
              Connection Summary List ({graph.connections.length}) — click any row to focus on the graph
            </span>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-[#142034] text-slate-400 uppercase text-[10px] border-b border-[#1f2f47]">
                <tr>
                  <th className="px-4 py-2.5">Source</th>
                  <th className="px-4 py-2.5">Relationship</th>
                  <th className="px-4 py-2.5">Target</th>
                  <th className="px-4 py-2.5">Basis</th>
                  <th className="px-4 py-2.5">Why Connected</th>
                  <th className="px-4 py-2.5">Supporting Evidence</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#1a273d]">
                {graph.connections.slice(0, 80).map((c) => {
                  const isFocused = focusElementId === c.edge_id;
                  return (
                    <tr
                      key={c.edge_id}
                      onClick={() => setFocusElementId(c.edge_id)}
                      className={`cursor-pointer transition ${isFocused ? "bg-cyan-950/40" : "hover:bg-[#121d30]"}`}
                    >
                      <td className="px-4 py-2.5 font-medium text-slate-100">
                        <div>{c.source_label}</div>
                        <div className="text-[10px] text-slate-400">{NODE_STYLE_META[c.source_type]?.label || c.source_type}</div>
                      </td>
                      <td className="px-4 py-2.5 font-medium text-cyan-300">{c.relationship}</td>
                      <td className="px-4 py-2.5 font-medium text-slate-100">
                        <div>{c.target_label}</div>
                        <div className="text-[10px] text-slate-400">{NODE_STYLE_META[c.target_type]?.label || c.target_type}</div>
                      </td>
                      <td className="px-4 py-2.5 whitespace-nowrap">
                        {renderBasisBadge(c.origin, c.confidence_basis, c.confidence)}
                      </td>
                      <td className="px-4 py-2.5 text-slate-300 max-w-xs truncate" title={c.match_reason || c.description}>
                        {c.match_reason || c.description}
                      </td>
                      <td className="px-4 py-2.5" onClick={(e) => e.stopPropagation()}>
                        <div className="flex flex-wrap gap-1">
                          {c.supporting_evidence_ids.map((eid) => (
                            <button
                              key={eid}
                              onClick={() => onOpenEvidence(eid, c.supporting_events?.[0]?.source_location)}
                              className="font-mono text-[11px] px-1.5 py-0.5 rounded bg-[#090f1a] hover:bg-cyan-500/20 text-cyan-200 border border-[#2d415f]"
                            >
                              {eid}
                            </button>
                          ))}
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
};
