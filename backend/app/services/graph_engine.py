"""Intelligence Knowledge Graph 2.0 analytics, filtering, pathfinding, and drill-down."""
from __future__ import annotations

from collections import deque
import json
from sqlalchemy.orm import Session

from app.models import AnalystAnnotation, Contradiction, Entity, EntityResolution, Evidence, Investigation, Relationship
from app.services.breach_intel import build_breach_remediation
from app.services.discovery_guide import build_how_to_find
from app.services.ip_classification import classify_public_ip
from app.services.probability import probability_assessment


def _safe_json(raw: str | None) -> dict:
    try:
        parsed = json.loads(raw or "{}")
        return parsed if isinstance(parsed, dict) else {}
    except json.JSONDecodeError:
        return {}


def _safe_list(raw: str | None) -> list:
    try:
        parsed = json.loads(raw or "[]")
        return parsed if isinstance(parsed, list) else []
    except json.JSONDecodeError:
        return []


INFRA_TYPES = {"domain", "subdomain", "ip", "network", "asn", "nameserver", "port", "technology", "cert", "url", "vulnerability", "threat_indicator"}
IDENTITY_TYPES = {"person", "username", "social_profile", "email", "phone", "organization", "app", "breach", "pgp_key"}


def _brandes_betweenness(node_ids: list[str], adj: dict[str, set[str]]) -> dict[str, float]:
    """Pure-Python Brandes algorithm for unweighted undirected betweenness centrality."""
    cb = {v: 0.0 for v in node_ids}
    if len(node_ids) < 3:
        return cb
    for s in node_ids:
        stack: list[str] = []
        pred: dict[str, list[str]] = {w: [] for w in node_ids}
        sigma: dict[str, float] = {w: 0.0 for w in node_ids}
        sigma[s] = 1.0
        dist: dict[str, int] = {w: -1 for w in node_ids}
        dist[s] = 0
        q = deque([s])
        while q:
            v = q.popleft()
            stack.append(v)
            for w in adj.get(v, ()):
                if dist[w] < 0:
                    q.append(w)
                    dist[w] = dist[v] + 1
                if dist[w] == dist[v] + 1:
                    sigma[w] += sigma[v]
                    pred[w].append(v)
        delta: dict[str, float] = {w: 0.0 for w in node_ids}
        while stack:
            w = stack.pop()
            for v in pred[w]:
                if sigma[w]:
                    delta[v] += (sigma[v] / sigma[w]) * (1.0 + delta[w])
            if w != s:
                cb[w] += delta[w]
    n = len(node_ids)
    norm = 1.0 / ((n - 1) * (n - 2)) if n > 2 else 1.0
    return {k: round(v * norm, 4) for k, v in cb.items()}


def _connected_components(node_ids: list[str], adj: dict[str, set[str]]) -> list[list[str]]:
    visited: set[str] = set()
    comps: list[list[str]] = []
    for n in node_ids:
        if n in visited:
            continue
        comp = []
        q = deque([n])
        visited.add(n)
        while q:
            cur = q.popleft()
            comp.append(cur)
            for nb in adj.get(cur, ()):
                if nb not in visited:
                    visited.add(nb)
                    q.append(nb)
        comps.append(comp)
    comps.sort(key=len, reverse=True)
    return comps


def compute_graph_metrics(nodes: list[dict], edges: list[dict]) -> dict:
    node_ids = [n["id"] for n in nodes]
    node_map = {n["id"]: n for n in nodes}
    adj: dict[str, set[str]] = {nid: set() for nid in node_ids}
    for e in edges:
        s, t = e["source"], e["target"]
        if s in adj and t in adj and s != t:
            adj[s].add(t)
            adj[t].add(s)

    n = len(node_ids)
    degrees = {nid: len(adj[nid]) for nid in node_ids}
    betweenness = _brandes_betweenness(node_ids, adj)
    components = _connected_components(node_ids, adj)
    orphans = [
        {"id": nid, "label": node_map[nid]["data"]["label"], "type": node_map[nid]["data"]["entityType"]}
        for nid in node_ids
        if degrees[nid] == 0
    ]
    possible_edges = n * (n - 1) / 2 if n > 1 else 1
    density = round(len(edges) / possible_edges, 4) if n > 1 else 0.0

    top_degree = [
        {"id": nid, "label": node_map[nid]["data"]["label"], "type": node_map[nid]["data"]["entityType"], "degree": deg}
        for nid, deg in sorted(degrees.items(), key=lambda x: (-x[1], x[0]))[:8]
        if deg > 0
    ]
    bridges = [
        {"id": nid, "label": node_map[nid]["data"]["label"], "type": node_map[nid]["data"]["entityType"], "betweenness": bc}
        for nid, bc in sorted(betweenness.items(), key=lambda x: (-x[1], x[0]))[:6]
        if bc > 0
    ]

    # Simple cluster communities by semantic category + component
    communities: list[dict] = []
    for idx, comp in enumerate(components[:10]):
        types_present = sorted({str(node_map[nid]["data"]["entityType"]) for nid in comp})
        communities.append({
            "cluster_id": f"cluster-{idx + 1}",
            "size": len(comp),
            "node_ids": comp,
            "entity_types": types_present,
        })

    return {
        "node_count": n,
        "edge_count": len(edges),
        "density": density,
        "connected_components": len(components),
        "orphan_count": len(orphans),
        "orphans": orphans[:20],
        "top_degree_hubs": top_degree,
        "bridge_entities": bridges,
        "communities": communities,
        "degrees": degrees,
        "betweenness": betweenness,
    }


def find_shortest_path(db: Session, investigation: Investigation, source_id: int, target_id: int) -> dict:
    entities = db.query(Entity).filter_by(investigation_id=investigation.id).all()
    relationships = db.query(Relationship).filter_by(investigation_id=investigation.id).all()
    ent_map = {e.id: e for e in entities}
    if source_id not in ent_map or target_id not in ent_map:
        return {"found": False, "reason": "Source or target entity not found in this investigation", "nodes": [], "edges": []}
    if source_id == target_id:
        e = ent_map[source_id]
        return {"found": True, "length": 0, "nodes": [{"id": e.id, "value": e.value, "type": e.entity_type}], "edges": []}

    adj: dict[int, list[tuple[int, Relationship]]] = {e.id: [] for e in entities}
    for r in relationships:
        if r.source_entity_id in adj and r.target_entity_id in adj:
            adj[r.source_entity_id].append((r.target_entity_id, r))
            adj[r.target_entity_id].append((r.source_entity_id, r))

    q = deque([source_id])
    parent: dict[int, tuple[int, Relationship] | None] = {source_id: None}
    while q:
        cur = q.popleft()
        if cur == target_id:
            break
        for nxt, rel in adj.get(cur, []):
            if nxt not in parent:
                parent[nxt] = (cur, rel)
                q.append(nxt)

    if target_id not in parent:
        return {"found": False, "reason": "No relationship path connects these entities yet", "nodes": [], "edges": []}

    path_nodes = []
    path_edges = []
    cur = target_id
    while cur is not None:
        e = ent_map[cur]
        path_nodes.append({"id": e.id, "value": e.value, "label": e.label or e.value, "type": e.entity_type})
        step = parent[cur]
        if step is None:
            break
        prev_id, rel = step
        path_edges.append({
            "id": rel.id,
            "source_id": rel.source_entity_id,
            "target_id": rel.target_entity_id,
            "type": rel.relationship_type,
            "confidence": rel.confidence,
            "explanation": rel.explanation,
            "evidence_ids": _safe_list(rel.evidence_ids_json),
        })
        cur = prev_id

    path_nodes.reverse()
    path_edges.reverse()
    return {"found": True, "length": len(path_edges), "nodes": path_nodes, "edges": path_edges}


def build_filtered_graph(
    db: Session,
    investigation: Investigation,
    corr: dict,
    *,
    mode: str = "standard",
    min_confidence: float = 0.0,
    entity_types: list[str] | None = None,
    source_module: str | None = None,
    verification_status: str | None = None,
    limit: int = 250,
    offset: int = 0,
) -> dict:
    entities = db.query(Entity).filter_by(investigation_id=investigation.id).order_by(Entity.id.asc()).all()
    relationships = db.query(Relationship).filter_by(investigation_id=investigation.id).all()
    evidence_rows = db.query(Evidence).filter_by(investigation_id=investigation.id).all()
    ev_by_id = {ev.id: ev for ev in evidence_rows}

    filtered_entities = []
    for e in entities:
        if e.confidence < min_confidence:
            continue
        if entity_types and e.entity_type not in entity_types:
            continue
        if mode == "infrastructure" and e.entity_type not in INFRA_TYPES:
            continue
        if mode == "identity" and e.entity_type not in IDENTITY_TYPES:
            continue
        edata = _safe_json(e.data_json)
        if source_module and source_module not in (edata.get("_sources") or []):
            continue
        filtered_entities.append(e)

    total_entities = len(filtered_entities)
    paged_entities = filtered_entities[offset: offset + limit]
    allowed_ids = {e.id for e in paged_entities}

    nodes = []
    entity_id_by_norm: dict[str, str] = {}
    for index, e in enumerate(paged_entities):
        edata = _safe_json(e.data_json)
        entity_id_by_norm[e.normalized_value] = str(e.id)
        prob = probability_assessment(e.confidence, source_count=e.source_count or 1)
        nodes.append({
            "id": str(e.id),
            "type": "entity",
            "position": {"x": (index % 4) * 260, "y": (index // 4) * 150},
            "data": {
                "label": e.label or e.value,
                "entityType": e.entity_type,
                "value": e.value,
                "confidence": e.confidence,
                "probabilityLevel": prob["probability_level"],
                "probabilityLabel": prob["probability_label"],
                "sourceCount": e.source_count or 1,
                "firstSeen": e.first_seen.isoformat() if e.first_seen else None,
                "lastSeen": e.last_seen.isoformat() if e.last_seen else None,
                "meta": edata,
            },
        })

    edges = []
    for r in relationships:
        if r.source_entity_id not in allowed_ids or r.target_entity_id not in allowed_ids:
            continue
        if r.confidence < min_confidence:
            continue
        if verification_status and r.verification_status != verification_status:
            continue
        if source_module and r.collection_source and r.collection_source != source_module:
            continue
        ev_ids = _safe_list(r.evidence_ids_json)
        ev_sources = [ev_by_id[eid].source_name for eid in ev_ids if eid in ev_by_id]
        rprob = probability_assessment(r.confidence, source_count=max(1, len(ev_sources)), verification_status=r.verification_status or "directly_observed")
        edges.append({
            "id": f"r{r.id}",
            "source": str(r.source_entity_id),
            "target": str(r.target_entity_id),
            "label": r.relationship_type.replace("_", " "),
            "animated": bool(r.is_inferred),
            "data": {
                "relationshipId": r.id,
                "relationshipType": r.relationship_type,
                "explanation": r.explanation,
                "confidence": r.confidence,
                "probabilityLevel": rprob["probability_level"],
                "probabilityLabel": rprob["probability_label"],
                "probabilityFactors": rprob["probability_factors"],
                "verificationStatus": r.verification_status,
                "isInferred": r.is_inferred,
                "evidenceIds": ev_ids,
                "sources": list(dict.fromkeys(ev_sources)),
                "firstSeen": r.first_seen.isoformat() if r.first_seen else None,
                "lastSeen": r.last_seen.isoformat() if r.last_seen else None,
            },
        })

    # In evidence mode, include evidence nodes directly attached to relationships/entities
    if mode == "evidence":
        for ev in evidence_rows[:40]:
            ev_node_id = f"ev-{ev.id}"
            nodes.append({
                "id": ev_node_id,
                "type": "entity",
                "position": {"x": 0, "y": 0},
                "data": {
                    "label": f"E{ev.id}: {ev.source_name}",
                    "entityType": "evidence",
                    "value": ev.module_id,
                    "confidence": ev.confidence,
                    "meta": {"source_url": ev.source_url, "verification": ev.verification_status, "reliability": ev.source_reliability},
                },
            })
            if ev.entity_id and ev.entity_id in allowed_ids:
                edges.append({
                    "id": f"ev-edge-{ev.id}",
                    "source": ev_node_id,
                    "target": str(ev.entity_id),
                    "label": "supports",
                    "animated": False,
                    "data": {"explanation": f"Evidence E{ev.id} ({ev.verification_status}) supports this entity.", "confidence": ev.confidence, "evidenceIds": [ev.id]},
                })

    # Cross-investigation bridge nodes
    if mode in {"standard", "clusters"}:
        added_bridges: set[int] = set()
        for match in corr.get("cross_investigation_matches") or []:
            other_id = match["investigation_id"]
            bridge_node_id = f"inv-{other_id}"
            if other_id not in added_bridges:
                added_bridges.add(other_id)
                nodes.append({
                    "id": bridge_node_id,
                    "type": "entity",
                    "position": {"x": 0, "y": 0},
                    "data": {
                        "label": f"Investigation: {match['investigation_title']}",
                        "entityType": "cross_investigation",
                        "value": match["investigation_target"],
                        "confidence": 0.9,
                        "meta": {"investigation_id": other_id},
                    },
                })
            src_node_id = entity_id_by_norm.get(str(match["value"]).strip().lower().rstrip("."))
            if src_node_id:
                edges.append({
                    "id": f"x-{src_node_id}-{bridge_node_id}",
                    "source": src_node_id,
                    "target": bridge_node_id,
                    "label": "linked in workspace",
                    "animated": True,
                    "data": {"explanation": match["reason"], "confidence": 0.9, "cross_match": True},
                })

    metrics = compute_graph_metrics(nodes, edges)
    return {
        "nodes": nodes,
        "edges": edges,
        "correlations": corr,
        "metrics": metrics,
        "pagination": {"total_entities": total_entities, "limit": limit, "offset": offset, "has_more": offset + limit < total_entities},
        "mode": mode,
    }


def entity_drilldown(db: Session, investigation: Investigation, entity_id: int) -> dict | None:
    """Full provenance drill-down: Entity -> Relationships -> Evidence -> Source -> Related Entity."""
    ent = db.query(Entity).filter_by(investigation_id=investigation.id, id=entity_id).first()
    if not ent:
        return None
    all_entities = {e.id: e for e in db.query(Entity).filter_by(investigation_id=investigation.id).all()}
    rels = db.query(Relationship).filter(
        Relationship.investigation_id == investigation.id,
        (Relationship.source_entity_id == entity_id) | (Relationship.target_entity_id == entity_id),
    ).all()
    evidence_rows = db.query(Evidence).filter_by(investigation_id=investigation.id).all()
    ev_map = {ev.id: ev for ev in evidence_rows}

    linked_ev_ids: set[int] = set()
    rel_items = []
    for r in rels:
        ev_ids = _safe_list(r.evidence_ids_json)
        linked_ev_ids.update(ev_ids)
        other_id = r.target_entity_id if r.source_entity_id == entity_id else r.source_entity_id
        other = all_entities.get(other_id)
        rel_items.append({
            "id": r.id,
            "direction": "outgoing" if r.source_entity_id == entity_id else "incoming",
            "type": r.relationship_type,
            "confidence": r.confidence,
            "verification_status": r.verification_status,
            "explanation": r.explanation,
            "evidence_ids": ev_ids,
            "related_entity": {"id": other.id, "type": other.entity_type, "value": other.value, "label": other.label} if other else None,
        })

    for ev in evidence_rows:
        if ev.entity_id == entity_id or ent.normalized_value in (ev.normalized_json or "").lower():
            linked_ev_ids.add(ev.id)

    supporting_ev_objs = [ev_map[eid] for eid in sorted(linked_ev_ids) if eid in ev_map]
    supporting_evidence = [
        {
            "id": ev_obj.id,
            "module_id": ev_obj.module_id,
            "source_name": ev_obj.source_name,
            "source_url": ev_obj.source_url,
            "confidence": ev_obj.confidence,
            "source_reliability": ev_obj.source_reliability,
            "verification_status": ev_obj.verification_status,
            "freshness_status": ev_obj.freshness_status,
            "collected_at": ev_obj.collected_at.isoformat() if ev_obj.collected_at else None,
        }
        for ev_obj in supporting_ev_objs
    ]

    contradictions = db.query(Contradiction).filter_by(investigation_id=investigation.id, entity_id=entity_id).all()
    resolutions = db.query(EntityResolution).filter(
        EntityResolution.investigation_id == investigation.id,
        (EntityResolution.source_entity_id == entity_id) | (EntityResolution.target_entity_id == entity_id),
    ).all()
    annotations = db.query(AnalystAnnotation).filter_by(
        investigation_id=investigation.id, target_kind="entity", target_id=entity_id
    ).all()
    edata = _safe_json(ent.data_json)
    prob = probability_assessment(
        ent.confidence,
        source_count=ent.source_count or 1,
        contradictions_count=len([c for c in contradictions if c.status == "unresolved"]),
    )
    how_to_find = build_how_to_find(ent, supporting_ev_objs, rels)
    if ent.entity_type == "breach" and "remediation" not in edata:
        edata["remediation"] = build_breach_remediation({"name": ent.value, **edata})
    elif ent.entity_type == "ip" and "breach_status" not in edata:
        ip_cls = classify_public_ip(
            ent.value,
            org=edata.get("org"),
            isp=edata.get("isp"),
            asn=edata.get("asn"),
            rdap_name=edata.get("name"),
        )
        if ip_cls["is_google_ip"]:
            edata["breach_status"] = "non_applicable"
            edata["breach_status_label"] = ip_cls["breach_status_label"]
            edata["infrastructure_provider"] = "Google"
            edata["reasons"] = ip_cls["reasons"]

    return {
        "entity": {
            "id": ent.id,
            "type": ent.entity_type,
            "value": ent.value,
            "label": ent.label,
            "confidence": ent.confidence,
            **prob,
            "source_count": ent.source_count,
            "first_seen": ent.first_seen.isoformat() if ent.first_seen else None,
            "last_seen": ent.last_seen.isoformat() if ent.last_seen else None,
            "data": edata,
        },
        "how_to_find": how_to_find,
        "relationships": rel_items,
        "supporting_evidence": supporting_evidence,
        "sources": sorted({ev["source_name"] for ev in supporting_evidence}),
        "contradictions": [{"id": c.id, "title": c.title, "severity": c.severity, "status": c.status, "explanation": c.explanation} for c in contradictions],
        "resolutions": [{"id": res.id, "classification": res.classification, "confidence": res.confidence, "decision_state": res.decision_state, "explanation": res.explanation} for res in resolutions],
        "annotations": [{"id": a.id, "note": a.note, "tags": _safe_list(a.tags_json), "created_at": a.created_at.isoformat() if a.created_at else None} for a in annotations],
    }
