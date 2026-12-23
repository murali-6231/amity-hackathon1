import React, { useEffect, useRef } from "react";
import cytoscape from "cytoscape";
import type { GraphPayload } from "../types";

export type GraphLayoutMode = "cose" | "concentric" | "circle" | "breadthfirst";

interface ConnectionsGraphProps {
  graph: GraphPayload;
  layoutMode: GraphLayoutMode;
  focusElementId?: string | null;
  onSelect: (item: { kind: "node" | "edge"; data: Record<string, unknown> } | null) => void;
  cyRefOut?: React.MutableRefObject<cytoscape.Core | null>;
}

export const NODE_STYLE_META: Record<string, { color: string; label: string; shape: string }> = {
  person: { color: "#2563EB", label: "Person", shape: "ellipse" },
  organization: { color: "#0F766E", label: "Organisation", shape: "hexagon" },
  phone: { color: "#0891B2", label: "Phone", shape: "ellipse" },
  email: { color: "#7C3AED", label: "Email", shape: "round-rectangle" },
  device_id: { color: "#4F46E5", label: "Device / IMEI / MAC", shape: "round-rectangle" },
  account_id: { color: "#0284C7", label: "Account / Badge ID", shape: "tag" },
  username: { color: "#9333EA", label: "Handle / Username", shape: "tag" },
  location: { color: "#059669", label: "Location / Tower", shape: "diamond" },
  vehicle_reg: { color: "#D97706", label: "Vehicle", shape: "triangle" },
  ip: { color: "#DB2777", label: "IP Address", shape: "rectangle" },
  url: { color: "#0D9488", label: "URL", shape: "rectangle" },
  evidence: { color: "#475569", label: "Source File", shape: "round-rectangle" },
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
          const sz = Math.min(54, Math.max(28, 26 + deg * 2.6));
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
            color: "#E2E8F0",
            "font-size": "10.5px",
            "font-weight": 600,
            "text-valign": "bottom",
            "text-margin-y": 6,
            "text-wrap": "wrap",
            "text-max-width": "110px",
            "text-background-color": "#090F1A",
            "text-background-opacity": 0.92,
            "text-background-padding": "2px",
            "text-background-shape": "roundrectangle",
            width: "data(nodeSize)",
            height: "data(nodeSize)",
            "border-width": 2,
            "border-color": "#0C1320",
            "transition-property": "opacity",
            "transition-duration": 150,
          },
        },
        {
          selector: 'node[node_type = "evidence"]',
          style: { width: 42, height: 28 },
        },
        {
          selector: "edge",
          style: {
            width: 2.1,
            "line-color": "#38BDF8",
            "target-arrow-color": "#38BDF8",
            "target-arrow-shape": "triangle",
            "arrow-scale": 0.85,
            "curve-style": "bezier",
            label: denseGraph ? "" : "data(label)",
            "font-size": "8.5px",
            "font-weight": 500,
            color: "#CBD5E1",
            "text-rotation": "autorotate",
            "text-margin-y": -7,
            "text-background-color": "#090F1A",
            "text-background-opacity": 0.9,
            "text-background-padding": "2px",
            "text-background-shape": "roundrectangle",
            "transition-property": "opacity",
            "transition-duration": 150,
          },
        },
        {
          selector: 'edge[relationship_origin = "inferred"]',
          style: {
            "line-style": "dashed",
            "line-dash-pattern": [6, 4],
            "line-color": "#F59E0B",
            "target-arrow-color": "#F59E0B",
            width: 1.5,
            opacity: denseGraph ? 0.65 : 0.9,
          },
        },
        {
          selector: "edge.highlighted",
          style: {
            label: "data(label)",
            width: 3,
            opacity: 1,
            "z-index": 999,
          },
        },
        {
          selector: "node.highlighted",
          style: {
            opacity: 1,
            "border-width": 3,
            "border-color": "#22D3EE",
            "z-index": 999,
          },
        },
        {
          selector: ".dimmed",
          style: {
            opacity: 0.18,
          },
        },
        {
          selector: ":selected",
          style: {
            "border-width": 3.5,
            "border-color": "#22D3EE",
            "line-color": "#22D3EE",
            "target-arrow-color": "#22D3EE",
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
      cy.animate({ fit: { eles: trio, padding: 80 } }, { duration: 250 });
      onSelect({ kind: "edge", data: edge.data() });
    } else if (elem.group() === "nodes") {
      const node = elem as cytoscape.NodeSingular;
      const hood = node.closedNeighborhood();
      cy.elements().not(hood).addClass("dimmed");
      hood.addClass("highlighted");
      cy.animate({ fit: { eles: hood, padding: 80 } }, { duration: 250 });
      onSelect({ kind: "node", data: node.data() });
    }
  }, [focusElementId, onSelect]);

  return <div ref={containerRef} className="w-full h-[540px] bg-[#090f1a] rounded-xl border border-[#1f2f47]" />;
};
