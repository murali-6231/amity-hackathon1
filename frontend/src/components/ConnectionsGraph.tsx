import React, { useEffect, useRef } from "react";
import cytoscape from "cytoscape";
import { TOKENS } from "../tokens";
import type { GraphPayload } from "../types";

export type GraphLayoutMode = "cose" | "concentric" | "circle" | "breadthfirst";

interface ConnectionsGraphProps {
  graph: GraphPayload;
  layoutMode: GraphLayoutMode;
  focusElementId?: string | null;
  onSelect: (item: { kind: "node" | "edge"; data: Record<string, unknown> } | null) => void;
  cyRefOut?: React.MutableRefObject<cytoscape.Core | null>;
}

/* Light forensic evidence-desk node palette using TOKENS + distinct shapes so meaning never relies on colour alone. */
export const NODE_STYLE_META: Record<string, { color: string; label: string; shape: string }> = {
  person: { color: TOKENS.accent, label: "Person", shape: "ellipse" },
  organization: { color: TOKENS.confirmed, label: "Organisation", shape: "hexagon" },
  phone: { color: TOKENS.review, label: "Phone", shape: "ellipse" },
  email: { color: TOKENS.inkSecondary, label: "Email", shape: "round-rectangle" },
  device_id: { color: TOKENS.ink, label: "Device / IMEI / MAC", shape: "round-rectangle" },
  account_id: { color: TOKENS.accentHover, label: "Account / Badge ID", shape: "tag" },
  username: { color: TOKENS.inkSecondary, label: "Handle / Username", shape: "tag" },
  location: { color: TOKENS.confirmed, label: "Location / Tower", shape: "diamond" },
  vehicle_reg: { color: TOKENS.contradiction, label: "Vehicle", shape: "triangle" },
  ip: { color: TOKENS.contradiction, label: "IP address", shape: "rectangle" },
  url: { color: TOKENS.borderControl, label: "URL", shape: "rectangle" },
  evidence: { color: TOKENS.inkSecondary, label: "Source file", shape: "round-rectangle" },
};

function buildLayoutOptions(mode: GraphLayoutMode, nodeCount: number): cytoscape.LayoutOptions {
  if (mode === "concentric") {
    return {
      name: "concentric",
      animate: false,
      padding: 48,
      minNodeSpacing: 52,
      avoidOverlap: true,
      concentric: (node: cytoscape.NodeSingular) => Number(node.data("degree") || 1),
      levelWidth: () => 2,
    } as cytoscape.LayoutOptions;
  }
  if (mode === "circle") {
    return {
      name: "circle",
      animate: false,
      padding: 48,
      avoidOverlap: true,
    } as cytoscape.LayoutOptions;
  }
  if (mode === "breadthfirst") {
    return {
      name: "breadthfirst",
      animate: false,
      padding: 48,
      spacingFactor: 1.35,
      avoidOverlap: true,
    } as cytoscape.LayoutOptions;
  }
  return {
    name: "cose",
    animate: false,
    padding: 52,
    nodeOverlap: 32,
    nodeRepulsion: () => (nodeCount > 30 ? 12000 : 8500),
    idealEdgeLength: () => (nodeCount > 30 ? 170 : 145),
    edgeElasticity: () => 120,
    gravity: 0.22,
    numIter: 800,
    fit: true,
  } as cytoscape.LayoutOptions;
}

export const ConnectionsGraph: React.FC<ConnectionsGraphProps> = ({
  graph,
  layoutMode,
  focusElementId,
  onSelect,
  cyRefOut,
}) => {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const cyInstanceRef = useRef<cytoscape.Core | null>(null);

  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;

    const denseGraph = graph.edges.length > 35;

    const applyHighlight = (cy: cytoscape.Core, target: cytoscape.SingularElementReturnValue | null) => {
      cy.elements().removeClass("dimmed highlighted");
      if (!target) return;
      if (target.group() === "nodes") {
        const node = target as cytoscape.NodeSingular;
        const hood = node.closedNeighborhood();
        cy.elements().not(hood).addClass("dimmed");
        hood.addClass("highlighted");
      } else if (target.group() === "edges") {
        const edge = target as cytoscape.EdgeSingular;
        const trio = edge.union(edge.source()).union(edge.target());
        cy.elements().not(trio).addClass("dimmed");
        trio.addClass("highlighted");
      }
    };

    const cy = cytoscape({
      container: el,
      minZoom: 0.25,
      maxZoom: 3.0,
      wheelSensitivity: 0.25,
      elements: [
        ...graph.nodes.map((n) => {
          const nt = String(n.data.node_type || "evidence");
          const meta = NODE_STYLE_META[nt] || NODE_STYLE_META.evidence;
          const deg = Number(n.data.degree || 1);
          const sz = Math.min(52, Math.max(26, 24 + deg * 2.4));
          return {
            group: "nodes" as const,
            data: { ...n.data, color: meta.color, shape: meta.shape, nodeSize: sz },
          };
        }),
        ...graph.edges.map((e) => ({ group: "edges" as const, data: { ...e.data } })),
      ],
      style: [
        {
          selector: "node",
          style: {
            "background-color": "data(color)",
            shape: "data(shape)" as unknown as "ellipse",
            label: "data(short_label)",
            color: TOKENS.ink,
            "font-family": TOKENS.fontSans,
            "font-size": "11px",
            "font-weight": 500,
            "text-valign": "bottom",
            "text-margin-y": 6,
            "text-wrap": "wrap",
            "text-max-width": "120px",
            "text-background-color": TOKENS.surface,
            "text-background-opacity": 0.94,
            "text-background-padding": "2px",
            "text-background-shape": "roundrectangle",
            width: "data(nodeSize)",
            height: "data(nodeSize)",
            "border-width": 2,
            "border-color": TOKENS.surface,
            "transition-property": "opacity",
            "transition-duration": 120,
          },
        },
        {
          selector: 'node[node_type = "evidence"]',
          style: {
            width: 40,
            height: 26,
            "background-color": TOKENS.surfaceAlt,
            "border-color": TOKENS.borderControl,
          },
        },
        {
          selector: "edge",
          style: {
            width: 2,
            "line-color": TOKENS.accent,
            "target-arrow-color": TOKENS.accent,
            "target-arrow-shape": "triangle",
            "arrow-scale": 0.85,
            "curve-style": "bezier",
            label: denseGraph ? "" : "data(label)",
            "font-family": TOKENS.fontSans,
            "font-size": "9.5px",
            "font-weight": 500,
            color: TOKENS.inkSecondary,
            "text-rotation": "autorotate",
            "text-margin-y": -7,
            "text-background-color": TOKENS.surface,
            "text-background-opacity": 0.94,
            "text-background-padding": "2px",
            "text-background-shape": "roundrectangle",
            "transition-property": "opacity",
            "transition-duration": 120,
          },
        },
        {
          selector: 'edge[relationship_origin = "inferred"]',
          style: {
            "line-style": "dashed",
            "line-dash-pattern": [6, 4],
            "line-color": TOKENS.inkSecondary,
            "target-arrow-color": TOKENS.inkSecondary,
            width: 1.5,
            opacity: denseGraph ? 0.7 : 0.92,
          },
        },
        {
          selector: "edge.highlighted",
          style: {
            label: "data(label)",
            width: 2.8,
            opacity: 1,
            "z-index": 999,
          },
        },
        {
          selector: "node.highlighted",
          style: {
            opacity: 1,
            "border-width": 3,
            "border-color": TOKENS.ink,
            "z-index": 999,
          },
        },
        {
          selector: ".dimmed",
          style: {
            opacity: 0.2,
          },
        },
        {
          selector: ":selected",
          style: {
            "border-width": 3,
            "border-color": TOKENS.accent,
            "line-color": TOKENS.accentHover,
            "target-arrow-color": TOKENS.accentHover,
            label: "data(label)",
            opacity: 1,
          },
        },
      ],
      layout: buildLayoutOptions(layoutMode, graph.nodes.length),
    });

    cy.on("tap", "node", (evt) => {
      applyHighlight(cy, evt.target);
      onSelect({ kind: "node", data: evt.target.data() });
    });
    cy.on("tap", "edge", (evt) => {
      applyHighlight(cy, evt.target);
      onSelect({ kind: "edge", data: evt.target.data() });
    });
    cy.on("mouseover", "edge", (evt) => {
      evt.target.style("label", evt.target.data("label"));
    });
    cy.on("mouseout", "edge", (evt) => {
      if (denseGraph && !evt.target.hasClass("highlighted") && !evt.target.selected()) {
        evt.target.style("label", "");
      }
    });
    cy.on("tap", (evt) => {
      if (evt.target === cy) {
        applyHighlight(cy, null);
        onSelect(null);
      }
    });

    cyInstanceRef.current = cy;
    if (cyRefOut) cyRefOut.current = cy;
    return () => {
      cy.destroy();
      cyInstanceRef.current = null;
      if (cyRefOut) cyRefOut.current = null;
    };
  }, [graph, layoutMode, onSelect, cyRefOut]);

  useEffect(() => {
    const cy = cyInstanceRef.current;
    if (!cy || !focusElementId) return;
    const elem = cy.getElementById(focusElementId);
    if (!elem || elem.empty()) return;
    cy.elements().removeClass("dimmed highlighted");
    cy.$("*").unselect();
    elem.select();
    if (elem.group() === "edges") {
      const edge = elem as cytoscape.EdgeSingular;
      const trio = edge.union(edge.source()).union(edge.target());
      cy.elements().not(trio).addClass("dimmed");
      trio.addClass("highlighted");
      cy.animate({ fit: { eles: trio, padding: 80 } }, { duration: 200 });
      onSelect({ kind: "edge", data: edge.data() });
    } else if (elem.group() === "nodes") {
      const node = elem as cytoscape.NodeSingular;
      const hood = node.closedNeighborhood();
      cy.elements().not(hood).addClass("dimmed");
      hood.addClass("highlighted");
      cy.animate({ fit: { eles: hood, padding: 80 } }, { duration: 200 });
      onSelect({ kind: "node", data: node.data() });
    }
  }, [focusElementId, onSelect]);

  return <div ref={containerRef} className="w-full h-[520px] bg-surface rounded-panel border border-border" />;
};
