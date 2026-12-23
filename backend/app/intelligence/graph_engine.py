"""NetworkX relationship graph builder and Cytoscape.js exporter for CASEWEAVE v2."""

from __future__ import annotations

import json
import uuid
from typing import Any

import networkx as nx
from sqlalchemy.orm import Session

from ..models import Entity, EntityResolutionProposal, EvidenceFile, InvestigationEvent, RelationshipEdge


NOISE_ENTITY_VALUES = {"unknown", "none", "n/a", "na", "null", "-", "unnamed", "anonymous"}

RELATIONSHIP_LABELS: dict[str, str] = {
    "FOUND_IN_FILE": "Extracted From File",
    "COMMUNICATED_WITH": "Called / Messaged",
    "USED_DEVICE": "Used Device",
    "LOCATED_AT": "Observed At Location",
    "CAPTURED_AT": "Captured At",
    "SSH_ACCEPTED_FROM": "Logged In From IP",
    "SSH_FAILED_FROM": "Failed Login From IP",
    "SENT_EMAIL_TO": "Emailed",
    "EMAILED": "Emailed",
    "OWNS_PHONE": "Phone Listed For",
    "HAS_EMAIL": "Email Listed For",
    "CONNECTED_TO": "Network Connection To",
    "OBSERVED_WITH_IP": "Observed With IP",
    "ACCESSED_FROM": "Web Access From IP",
    "SERVED_URL": "Served URL",
    "REFERENCED_IN_MESSAGE": "Referenced In Message",
    "LINKED_TO": "Recorded Link",
    "MENTIONED_TOGETHER": "Co-occurred (Unverified)",
    "POSSIBLE_MATCH": "Possible Same Entity",
    "CONFIRMED_SAME": "Confirmed Same Entity",
}

SYMMETRIC_REL_TYPES = {"MENTIONED_TOGETHER", "LINKED_TO", "POSSIBLE_MATCH", "CONFIRMED_SAME"}


def _is_noise_label(label: str | None) -> bool:
    s = (label or "").strip().lower()
    return not s or s in NOISE_ENTITY_VALUES


def _is_self_mirror_edge(src_label: str, dst_label: str, rel_type: str) -> bool:
    if rel_type == "FOUND_IN_FILE":
        return False
    a = (src_label or "").strip().lower()
    b = (dst_label or "").strip().lower()
    return bool(a and a == b)


def _human_rel_label(rel_type: str) -> str:
    return RELATIONSHIP_LABELS.get(rel_type, rel_type.replace("_", " ").title())


def _confidence_metadata(rel_type: str, origin: str, raw_confidence: float | None) -> tuple[float | None, str]:
    """Expose numeric percentage ONLY where backed by an actual similarity score; never invent % on deterministic or co-occurrence edges."""
    if rel_type == "POSSIBLE_MATCH" and raw_confidence is not None:
        return round(float(raw_confidence), 2), "calibrated_similarity"
    if rel_type == "CONFIRMED_SAME":
        return None, "investigator_verified"
    if origin == "direct":
        return None, "direct_record"
    return None, "unverified_cooccurrence"


def _friendly_reason(
    rel_type: str,
    origin: str,
    src_label: str,
    dst_label: str,
    ev_ids: list[str],
    raw_reason: str,
    raw_desc: str,
) -> str:
    ev_str = ", ".join(ev_ids[:3]) if ev_ids else "source records"
    if rel_type == "COMMUNICATED_WITH":
        return f"{src_label} communicated with {dst_label} as recorded in {ev_str}."
    if rel_type == "USED_DEVICE":
        return f"{src_label} was linked to device {dst_label} in {ev_str}."
    if rel_type == "LOCATED_AT":
        return f"{src_label} was observed at location {dst_label} in {ev_str}."
    if rel_type == "CAPTURED_AT":
        return f"{src_label} was captured at {dst_label} per metadata in {ev_str}."
    if rel_type == "SSH_ACCEPTED_FROM":
        return f"Account {src_label} had an accepted SSH login from IP {dst_label} in {ev_str}."
    if rel_type == "SSH_FAILED_FROM":
        return f"Account {src_label} had a failed SSH login attempt from IP {dst_label} in {ev_str}."
    if rel_type in {"SENT_EMAIL_TO", "EMAILED"}:
        return f"{src_label} sent an email to {dst_label} recorded in {ev_str}."
    if rel_type == "OWNS_PHONE":
        return f"Contact record in {ev_str} lists phone {dst_label} for {src_label}."
    if rel_type == "HAS_EMAIL":
        return f"Contact record in {ev_str} lists email {dst_label} for {src_label}."
    if rel_type == "CONNECTED_TO":
        return f"Network packet metadata in {ev_str} shows {src_label} communicating with {dst_label}."
    if rel_type == "OBSERVED_WITH_IP":
        return f"System artefact record in {ev_str} observes {src_label} alongside IP {dst_label}."
    if rel_type == "ACCESSED_FROM":
        return f"Web/HTTP log in {ev_str} records {src_label} accessed from IP {dst_label}."
    if rel_type == "SERVED_URL":
        return f"HTTP/HAR capture in {ev_str} shows IP {src_label} serving {dst_label}."
    if rel_type == "REFERENCED_IN_MESSAGE":
        return f"{src_label} referenced {dst_label} in message content ({ev_str})."
    if rel_type == "MENTIONED_TOGETHER":
        return f"{src_label} and {dst_label} appeared in the same extracted record ({ev_str}); co-occurrence alone does not confirm a direct link."
    if rel_type == "LINKED_TO":
        return f"{src_label} and {dst_label} appear in the same structured row/record in {ev_str}."
    if rel_type == "POSSIBLE_MATCH":
        return raw_reason or f"{src_label} may refer to the same entity as {dst_label}; human verification required."
    if rel_type == "CONFIRMED_SAME":
        return raw_reason or f"Investigator confirmed {src_label} and {dst_label} represent the same entity."
    if rel_type == "FOUND_IN_FILE":
        return f"{dst_label} was directly extracted from {src_label} ({ev_str})."
    return raw_reason or raw_desc or f"Connected in {ev_str} ({origin})."


def rebuild_case_graph(db: Session, case_id: str, direct_links_by_event: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    db.query(RelationshipEdge).filter(RelationshipEdge.case_id == case_id).delete()

    entities = db.query(Entity).filter(Entity.case_id == case_id).all()
    events = db.query(InvestigationEvent).filter(InvestigationEvent.case_id == case_id).all()
    evidence_files = db.query(EvidenceFile).filter(EvidenceFile.case_id == case_id).all()
    proposals = db.query(EntityResolutionProposal).filter(EntityResolutionProposal.case_id == case_id).all()

    entity_by_norm = {(e.entity_type, e.normalized_value): e for e in entities}
    entity_by_id = {e.entity_id: e for e in entities}
    graph = nx.MultiDiGraph()

    for ev_file in evidence_files:
        graph.add_node(f"evidence::{ev_file.evidence_id}", node_type="evidence", label=ev_file.original_filename)
    for ent in entities:
        if not _is_noise_label(ent.display_label):
            graph.add_node(ent.entity_id, node_type=ent.entity_type, label=ent.display_label)

    edge_agg: dict[tuple[str, str, str, str], dict[str, Any]] = {}

    def register_edge(
        *,
        src_id: str,
        src_type: str,
        src_label: str,
        dst_id: str,
        dst_type: str,
        dst_label: str,
        rel_type: str,
        origin: str,
        evidence_id: str | None = None,
        event_id: str | None = None,
        ts: str | None = None,
        description: str = "",
        confidence: float = 0.85,
        match_reason: str = "",
    ) -> None:
        if src_id == dst_id:
            return
        if src_type != "evidence" and _is_noise_label(src_label):
            return
        if dst_type != "evidence" and _is_noise_label(dst_label):
            return
        if _is_self_mirror_edge(src_label, dst_label, rel_type):
            return
        # Canonicalize symmetric relationships so A->B and B->A don't produce duplicate mirror clutter
        if rel_type in SYMMETRIC_REL_TYPES and src_id > dst_id:
            src_id, dst_id = dst_id, src_id
            src_type, dst_type = dst_type, src_type
            src_label, dst_label = dst_label, src_label

        key = (src_id, dst_id, rel_type, origin)
        rec = edge_agg.get(key)
        if rec is None:
            rec = {
                "source_node_id": src_id,
                "source_node_type": src_type,
                "source_label": src_label,
                "target_node_id": dst_id,
                "target_node_type": dst_type,
                "target_label": dst_label,
                "relationship_type": rel_type,
                "relationship_origin": origin,
                "weight": 0,
                "evidence_ids": set(),
                "event_ids": set(),
                "timestamps": [],
                "description": description,
                "confidence": confidence,
                "match_reason": match_reason or description,
            }
            edge_agg[key] = rec
        rec["weight"] += 1
        rec["confidence"] = max(float(rec["confidence"]), float(confidence))
        if evidence_id:
            rec["evidence_ids"].add(evidence_id)
        if event_id:
            rec["event_ids"].add(event_id)
        if ts:
            rec["timestamps"].append(ts)

    for ev in events:
        ent_ids = json.loads(ev.entities_json or "[]")
        ev_node = f"evidence::{ev.source_evidence_id}"
        ev_file = next((f for f in evidence_files if f.evidence_id == ev.source_evidence_id), None)
        ev_label = ev_file.original_filename if ev_file else ev.source_evidence_id
        for eid in ent_ids:
            ent = entity_by_id.get(eid)
            if ent:
                register_edge(
                    src_id=ev_node,
                    src_type="evidence",
                    src_label=ev_label,
                    dst_id=ent.entity_id,
                    dst_type=ent.entity_type,
                    dst_label=ent.display_label,
                    rel_type="FOUND_IN_FILE",
                    origin="direct",
                    evidence_id=ev.source_evidence_id,
                    event_id=ev.event_id,
                    ts=ev.timestamp_normalized,
                    description=f"Directly extracted at {ev.source_location}",
                    confidence=0.96,
                    match_reason=f"Direct extraction in {ev.source_evidence_id} ({ev.source_location})",
                )

    if direct_links_by_event:
        for item in direct_links_by_event:
            src_ent = entity_by_norm.get((item["source_type"], item["source_norm"]))
            dst_ent = entity_by_norm.get((item["target_type"], item["target_norm"]))
            if src_ent and dst_ent:
                register_edge(
                    src_id=src_ent.entity_id,
                    src_type=src_ent.entity_type,
                    src_label=src_ent.display_label,
                    dst_id=dst_ent.entity_id,
                    dst_type=dst_ent.entity_type,
                    dst_label=dst_ent.display_label,
                    rel_type=item["relationship_type"],
                    origin="direct",
                    evidence_id=item.get("evidence_id"),
                    event_id=item.get("event_id"),
                    ts=item.get("timestamp"),
                    description=item.get("description", "Directly recorded in source evidence."),
                    confidence=0.94,
                    match_reason=f"Direct structured record in {item.get('evidence_id', 'source')}: {item.get('description', '')}",
                )

    for ev in events:
        eids = json.loads(ev.entities_json or "[]")
        ents = [entity_by_id[eid] for eid in eids if eid in entity_by_id and not _is_noise_label(entity_by_id[eid].display_label)]
        if len(ents) >= 2:
            for i in range(len(ents)):
                for j in range(i + 1, len(ents)):
                    a, b = sorted((ents[i], ents[j]), key=lambda x: x.entity_id)
                    register_edge(
                        src_id=a.entity_id,
                        src_type=a.entity_type,
                        src_label=a.display_label,
                        dst_id=b.entity_id,
                        dst_type=b.entity_type,
                        dst_label=b.display_label,
                        rel_type="MENTIONED_TOGETHER",
                        origin="inferred",
                        evidence_id=ev.source_evidence_id,
                        event_id=ev.event_id,
                        ts=ev.timestamp_normalized,
                        description=f"Mentioned together in {ev.source_evidence_id} ({ev.source_location})",
                        confidence=0.62,
                        match_reason=f"Co-occurred in same event {ev.event_id} ({ev.source_evidence_id} {ev.source_location}); unverified link.",
                    )

    for prop in proposals:
        if prop.status == "rejected_distinct":
            continue
        a, b = entity_by_id.get(prop.entity_a_id), entity_by_id.get(prop.entity_b_id)
        if a and b:
            is_conf = prop.status == "confirmed_same"
            register_edge(
                src_id=a.entity_id,
                src_type=a.entity_type,
                src_label=a.display_label,
                dst_id=b.entity_id,
                dst_type=b.entity_type,
                dst_label=b.display_label,
                rel_type="CONFIRMED_SAME" if is_conf else "POSSIBLE_MATCH",
                origin="direct" if is_conf else "inferred",
                description=prop.reason,
                confidence=0.95 if is_conf else round(float(prop.similarity_score), 2),
                match_reason=(
                    f"Confirmed same by {prop.reviewed_by or 'investigator'}: {prop.reason}"
                    if is_conf
                    else f"Unverified similarity match ({prop.similarity_score:.0%}): {prop.reason}"
                ),
            )

    persisted: list[RelationshipEdge] = []
    for idx, rec in enumerate(edge_agg.values(), start=1):
        ts_sorted = sorted(rec["timestamps"])
        edge_obj = RelationshipEdge(
            edge_id=f"EDG-{uuid.uuid4().hex[:10].upper()}",
            case_id=case_id,
            source_node_id=rec["source_node_id"],
            target_node_id=rec["target_node_id"],
            source_node_type=rec["source_node_type"],
            target_node_type=rec["target_node_type"],
            source_label=rec["source_label"],
            target_label=rec["target_label"],
            relationship_type=rec["relationship_type"],
            relationship_origin=rec["relationship_origin"],
            weight=rec["weight"],
            supporting_evidence_ids_json=json.dumps(sorted(rec["evidence_ids"])),
            supporting_event_ids_json=json.dumps(sorted(rec["event_ids"])[:50]),
            first_seen=ts_sorted[0] if ts_sorted else None,
            last_seen=ts_sorted[-1] if ts_sorted else None,
            description=rec["description"],
            confidence=round(float(rec["confidence"]), 2),
            match_reason=rec["match_reason"][:500],
        )
        db.add(edge_obj)
        persisted.append(edge_obj)
        graph.add_edge(rec["source_node_id"], rec["target_node_id"], key=idx)

    db.flush()
    return {
        "node_count": graph.number_of_nodes(),
        "edge_count": len(persisted),
        "direct_edges": sum(1 for e in persisted if e.relationship_origin == "direct"),
        "inferred_edges": sum(1 for e in persisted if e.relationship_origin == "inferred"),
    }


def export_cytoscape_graph(
    db: Session,
    case_id: str,
    *,
    include_evidence_nodes: bool = True,
    origin_filter: str | None = None,
    entity_type_filter: str | None = None,
    relationship_type_filter: str | None = None,
    evidence_id_filter: str | None = None,
    include_cooccurrence: bool = True,
    search: str | None = None,
) -> dict[str, Any]:
    entities = db.query(Entity).filter(Entity.case_id == case_id).all()
    evidence_files = db.query(EvidenceFile).filter(EvidenceFile.case_id == case_id).all()
    events = db.query(InvestigationEvent).filter(InvestigationEvent.case_id == case_id).all()
    all_case_edges = db.query(RelationshipEdge).filter(RelationshipEdge.case_id == case_id).all()

    valid_ev_ids = {f.evidence_id for f in evidence_files}
    entity_map = {e.entity_id: e for e in entities}
    ev_map = {f"evidence::{f.evidence_id}": f for f in evidence_files}
    ev_by_id = {f.evidence_id: f for f in evidence_files}
    event_map = {ev.event_id: ev for ev in events}

    # Read-time noise suppression (does not modify stored DB rows) & mirror deduplication
    clean_edges: list[RelationshipEdge] = []
    seen_sym: set[tuple[str, str, str, str]] = set()
    for e in all_case_edges:
        if e.source_node_type != "evidence" and _is_noise_label(e.source_label):
            continue
        if e.target_node_type != "evidence" and _is_noise_label(e.target_label):
            continue
        if _is_self_mirror_edge(e.source_label, e.target_label, e.relationship_type):
            continue
        if e.relationship_type in SYMMETRIC_REL_TYPES:
            pair = tuple(sorted((e.source_node_id, e.target_node_id)))
            sig = (pair[0], pair[1], e.relationship_type, e.relationship_origin)
            if sig in seen_sym:
                continue
            seen_sym.add(sig)
        clean_edges.append(e)

    # Available facets strictly scoped to this case
    available_entity_types = sorted({e.entity_type for e in entities if not _is_noise_label(e.display_label)})
    available_relationship_types = sorted({e.relationship_type for e in clean_edges if e.relationship_type != "FOUND_IN_FILE"})
    available_evidence_sources = sorted(
        [{"evidence_id": f.evidence_id, "filename": f.original_filename} for f in evidence_files],
        key=lambda x: x["evidence_id"],
    )

    edges = list(clean_edges)
    if origin_filter in {"direct", "inferred"}:
        edges = [e for e in edges if e.relationship_origin == origin_filter]
    if not include_evidence_nodes:
        edges = [e for e in edges if e.source_node_type != "evidence" and e.target_node_type != "evidence"]
    if not include_cooccurrence:
        edges = [e for e in edges if e.relationship_type != "MENTIONED_TOGETHER"]
    if relationship_type_filter and relationship_type_filter != "all":
        edges = [e for e in edges if e.relationship_type == relationship_type_filter]
    if evidence_id_filter and evidence_id_filter != "all":
        edges = [
            e for e in edges
            if evidence_id_filter in json.loads(e.supporting_evidence_ids_json or "[]")
            or e.source_node_id == f"evidence::{evidence_id_filter}"
            or e.target_node_id == f"evidence::{evidence_id_filter}"
        ]
    if entity_type_filter and entity_type_filter != "all":
        allowed = {e.entity_id for e in entities if e.entity_type == entity_type_filter}
        edges = [e for e in edges if e.source_node_id in allowed or e.target_node_id in allowed]
    if search:
        q = search.strip().lower()
        edges = [
            e for e in edges
            if q in e.source_label.lower()
            or q in e.target_label.lower()
            or q in e.relationship_type.lower()
            or q in _human_rel_label(e.relationship_type).lower()
            or q in (e.description or "").lower()
            or any(q in eid.lower() for eid in json.loads(e.supporting_evidence_ids_json or "[]"))
        ]

    nx_graph = nx.Graph()
    active_node_ids: set[str] = set()
    for e in edges:
        active_node_ids.add(e.source_node_id)
        active_node_ids.add(e.target_node_id)
        nx_graph.add_edge(e.source_node_id, e.target_node_id, weight=e.weight)

    degree_cent = nx.degree_centrality(nx_graph) if nx_graph.number_of_nodes() > 1 else {}
    degree_raw = dict(nx_graph.degree())

    def _edge_payload(e: RelationshipEdge) -> dict[str, Any]:
        ev_ids = [eid for eid in json.loads(e.supporting_evidence_ids_json or "[]") if eid in valid_ev_ids]
        evt_ids = json.loads(e.supporting_event_ids_json or "[]")
        supp_events = []
        for xid in evt_ids[:5]:
            ev_obj = event_map.get(xid)
            if ev_obj and ev_obj.source_evidence_id in valid_ev_ids:
                sf = ev_by_id.get(ev_obj.source_evidence_id)
                supp_events.append({
                    "event_id": ev_obj.event_id,
                    "evidence_id": ev_obj.source_evidence_id,
                    "filename": sf.original_filename if sf else ev_obj.source_evidence_id,
                    "source_location": ev_obj.source_location,
                    "timestamp": ev_obj.timestamp_normalized or ev_obj.timestamp_original,
                    "description": (ev_obj.description or "")[:240],
                })
        conf_val, conf_basis = _confidence_metadata(
            e.relationship_type,
            e.relationship_origin,
            getattr(e, "confidence", None),
        )
        friendly_lbl = _human_rel_label(e.relationship_type)
        reason = _friendly_reason(
            e.relationship_type,
            e.relationship_origin,
            e.source_label,
            e.target_label,
            ev_ids,
            getattr(e, "match_reason", "") or "",
            e.description or "",
        )
        return {
            "id": e.edge_id,
            "source": e.source_node_id,
            "target": e.target_node_id,
            "source_label": e.source_label,
            "source_type": e.source_node_type,
            "target_label": e.target_label,
            "target_type": e.target_node_type,
            "label": friendly_lbl,
            "relationship_type": e.relationship_type,
            "relationship_origin": e.relationship_origin,
            "weight": e.weight,
            "supporting_evidence_ids": ev_ids,
            "supporting_event_ids": evt_ids[:20],
            "supporting_events": supp_events,
            "first_seen": e.first_seen,
            "last_seen": e.last_seen,
            "description": reason,
            "confidence": conf_val,
            "confidence_basis": conf_basis,
            "match_reason": reason,
        }

    nodes = []
    for nid in sorted(active_node_ids):
        if nid in ev_map:
            ef = ev_map[nid]
            nodes.append(
                {
                    "data": {
                        "id": nid,
                        "label": ef.original_filename,
                        "short_label": ef.original_filename[:22],
                        "node_type": "evidence",
                        "evidence_id": ef.evidence_id,
                        "status": ef.status,
                        "degree": degree_raw.get(nid, 0),
                        "centrality": round(degree_cent.get(nid, 0.0), 3),
                    }
                }
            )
        elif nid in entity_map:
            ent = entity_map[nid]
            src_ids = [eid for eid in json.loads(ent.source_evidence_ids_json or "[]") if eid in valid_ev_ids]
            nodes.append(
                {
                    "data": {
                        "id": nid,
                        "label": ent.display_label,
                        "short_label": ent.display_label[:24] + ("…" if len(ent.display_label) > 24 else ""),
                        "node_type": ent.entity_type,
                        "mention_count": ent.mention_count,
                        "source_evidence_ids": src_ids,
                        "first_seen": ent.first_seen,
                        "last_seen": ent.last_seen,
                        "degree": degree_raw.get(nid, 0),
                        "centrality": round(degree_cent.get(nid, 0.0), 3),
                    }
                }
            )

    edge_payloads = [_edge_payload(e) for e in edges]
    cy_edges = [{"data": ep} for ep in edge_payloads]
    connections_table = [
        {
            "edge_id": ep["id"],
            "source_label": ep["source_label"],
            "source_type": ep["source_type"],
            "relationship": ep["label"],
            "relationship_type": ep["relationship_type"],
            "target_label": ep["target_label"],
            "target_type": ep["target_type"],
            "origin": ep["relationship_origin"],
            "weight": ep["weight"],
            "confidence": ep["confidence"],
            "confidence_basis": ep["confidence_basis"],
            "match_reason": ep["match_reason"],
            "supporting_evidence_ids": ep["supporting_evidence_ids"],
            "supporting_events": ep["supporting_events"],
            "first_seen": ep["first_seen"],
            "last_seen": ep["last_seen"],
            "description": ep["description"],
        }
        for ep in edge_payloads
        if ep["relationship_type"] != "FOUND_IN_FILE"
    ]
    connections_table.sort(key=lambda c: (0 if c["origin"] == "direct" else 1, -c["weight"], c["source_label"]))

    total_clean_cooc = sum(1 for e in clean_edges if e.relationship_type == "MENTIONED_TOGETHER")

    return {
        "nodes": nodes,
        "edges": cy_edges,
        "connections": connections_table,
        "available_entity_types": available_entity_types,
        "available_relationship_types": [
            {"value": rt, "label": _human_rel_label(rt)} for rt in available_relationship_types
        ],
        "available_evidence_sources": available_evidence_sources,
        "stats": {
            "node_count": len(nodes),
            "edge_count": len(cy_edges),
            "direct_count": sum(1 for e in edges if e.relationship_origin == "direct"),
            "inferred_count": sum(1 for e in edges if e.relationship_origin == "inferred"),
            "hidden_cooccurrence_count": 0 if include_cooccurrence else total_clean_cooc,
            "connected_components": nx.number_connected_components(nx_graph) if nx_graph.number_of_nodes() else 0,
        },
    }
