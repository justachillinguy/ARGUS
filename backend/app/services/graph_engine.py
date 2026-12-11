"""Intelligence Knowledge Graph 2.0 analytics, filtering, pathfinding, and drill-down."""
from __future__ import annotations

from collections import defaultdict, deque
import hashlib
import json
import math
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


def relationship_family(relationship_type: str) -> str:
    """Coarse, transparent display family; exact relation type is never collapsed."""
    rel = relationship_type.strip().lower().replace("-", "_")
    if any(token in rel for token in ("authored", "comment", "repl", "mention", "repost", "quote", "follow", "social", "content")):
        return "social"
    if any(token in rel for token in ("identity", "profile", "match", "identifier", "linked")):
        return "identity"
    if any(token in rel for token in ("resolve", "subdomain", "nameserver", "hosted", "certificate", "registered", "technology", "dns", "asn", "ip_")):
        return "infrastructure"
    if any(token in rel for token in ("package", "repository", "developer", "published", "application", "app_")):
        return "application_developer"
    if any(token in rel for token in ("evidence", "source", "cited", "observed_in", "derived_from", "supported_by")):
        return "evidence"
    if any(token in rel for token in ("inferred", "candidate", "contradict", "analyst", "assert")):
        return "analytical"
    return "other"


def aggregate_relationships(edges: list[dict], investigation_id: int | str, *, group_by_family: bool = False) -> list[dict]:
    """Build display-only bundles; family bundles retain an explicit exact-type breakdown."""
    groups: dict[tuple[str, str, str, str, str], list[dict]] = defaultdict(list)
    for edge in edges:
        data = edge.get("data") or {}
        if data.get("cross_match"):
            continue
        rel_type = str(data.get("relationshipType") or edge.get("label") or "unknown").strip()
        family = str(data.get("relationshipFamily") or relationship_family(rel_type))
        direction = str(data.get("direction") or "directed")
        type_key = "*" if group_by_family else rel_type
        groups[(str(edge["source"]), str(edge["target"]), direction, family, type_key)].append(edge)

    output = []
    for (source, target, direction, family, group_type), members in groups.items():
        rel_type = family if group_type == "*" else group_type
        seed = f"{investigation_id}|{source}|{target}|{direction}|{family}|{group_type}"
        digest = hashlib.sha256(seed.encode("utf-8")).hexdigest()[:16]
        confidences = [float((member.get("data") or {}).get("confidence") or 0.0) for member in members]
        verifications: dict[str, int] = {}
        type_breakdown: dict[str, int] = {}
        provenance_ids: set[str] = set()
        evidence_ids: set[int] = set()
        for member in members:
            data = member.get("data") or {}
            verification = str(data.get("verificationStatus") or "unknown")
            verifications[verification] = verifications.get(verification, 0) + 1
            member_type = str(data.get("relationshipType") or member.get("label") or "unknown")
            type_breakdown[member_type] = type_breakdown.get(member_type, 0) + 1
            provenance_ids.update(str(value) for value in data.get("sourceIds", []) if value)
            evidence_ids.update(int(value) for value in data.get("evidenceIds", []) if str(value).isdigit())
        first_seen = [str((m.get("data") or {}).get("firstSeen")) for m in members if (m.get("data") or {}).get("firstSeen")]
        last_seen = [str((m.get("data") or {}).get("lastSeen")) for m in members if (m.get("data") or {}).get("lastSeen")]
        output.append({
            "id": f"bundle-{digest}", "source": source, "target": target, "direction": direction,
            "relationshipFamily": family, "relationshipType": rel_type,
            "memberRelationshipIds": [str((m.get("data") or {}).get("relationshipId") or m["id"]) for m in members],
            "count": len(members), "typeBreakdown": type_breakdown,
            "evidenceCount": len(evidence_ids), "distinctProvenanceSourceIds": len(provenance_ids),
            # Source IDs are provenance labels, not proof of independent corroboration.
            "independentSourceCount": None,
            "confidenceDistribution": {
                "min": round(min(confidences), 4), "max": round(max(confidences), 4),
                "mean": round(sum(confidences) / len(confidences), 4), "values": confidences,
            },
            "verificationBreakdown": verifications,
            "firstSeen": min(first_seen) if first_seen else None,
            "lastSeen": max(last_seen) if last_seen else None,
            "members": members,
        })
    return sorted(output, key=lambda item: (item["source"], item["target"], item["relationshipFamily"], item["relationshipType"]))


def _brandes_betweenness(node_ids: list[str], adj: dict[str, set[str]], *, max_sources: int = 64) -> tuple[dict[str, float], int, bool]:
    """Unweighted undirected Brandes; deterministically sample sources above max_sources."""
    cb = {v: 0.0 for v in node_ids}
    if len(node_ids) < 3:
        return cb, len(node_ids), False
    source_count = min(len(node_ids), max_sources)
    if source_count == len(node_ids):
        sources = node_ids
    else:
        # Evenly spaced deterministic sample, reproducible across requests.
        sources = [node_ids[(i * len(node_ids)) // source_count] for i in range(source_count)]
    for s in sources:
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
    norm = (len(node_ids) / source_count) / ((n - 1) * (n - 2)) if n > 2 else 1.0
    return {k: round(v * norm, 4) for k, v in cb.items()}, source_count, source_count < n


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
    undirected_pairs: set[tuple[str, str]] = set()
    directed_pairs: set[tuple[str, str]] = set()
    valid_records = 0
    for edge in edges:
        source, target = str(edge["source"]), str(edge["target"])
        if source not in adj or target not in adj or source == target:
            continue
        valid_records += 1
        directed_pairs.add((source, target))
        undirected_pairs.add(tuple(sorted((source, target))))
        adj[source].add(target)
        adj[target].add(source)

    n = len(node_ids)
    degrees = {nid: len(adj[nid]) for nid in node_ids}
    betweenness, betweenness_sources, betweenness_approximate = _brandes_betweenness(node_ids, adj)
    components = _connected_components(node_ids, adj)
    orphans = [
        {"id": nid, "label": node_map[nid].get("data", {}).get("label", nid),
         "type": node_map[nid].get("data", {}).get("entityType", "unknown")}
        for nid in node_ids if degrees[nid] == 0
    ]
    possible_undirected = n * (n - 1) / 2
    possible_directed = n * (n - 1)
    undirected_density = len(undirected_pairs) / possible_undirected if possible_undirected else 0.0
    directed_density = len(directed_pairs) / possible_directed if possible_directed else 0.0

    top_degree = [
        {"id": nid, "label": node_map[nid].get("data", {}).get("label", nid),
         "type": node_map[nid].get("data", {}).get("entityType", "unknown"), "degree": degree}
        for nid, degree in sorted(degrees.items(), key=lambda item: (-item[1], item[0]))[:8] if degree > 0
    ]
    bridges = [
        {"id": nid, "label": node_map[nid].get("data", {}).get("label", nid),
         "type": node_map[nid].get("data", {}).get("entityType", "unknown"), "betweenness": score}
        for nid, score in sorted(betweenness.items(), key=lambda item: (-item[1], item[0]))[:6] if score > 0
    ]
    communities: list[dict] = []
    for idx, component in enumerate(components[:10]):
        types_present = sorted({str(node_map[nid].get("data", {}).get("entityType", "unknown")) for nid in component})
        communities.append({"cluster_id": f"cluster-{idx + 1}", "size": len(component),
                            "node_ids": component, "entity_types": types_present,
                            "algorithm": "connected_components_by_entity_type_summary"})

    return {
        "node_count": n,
        "edge_count": valid_records,
        "relationship_record_count": len(edges),
        "unique_undirected_node_pairs": len(undirected_pairs),
        "unique_directed_connections": len(directed_pairs),
        "parallel_relationship_records": max(0, valid_records - len(directed_pairs)),
        "density": round(min(1.0, undirected_density), 6),
        "undirected_density": round(min(1.0, undirected_density), 6),
        "directed_density": round(min(1.0, directed_density), 6),
        "density_semantics": "Unique non-self node pairs; parallel relationship records do not increase density.",
        "connected_components": len(components),
        "orphan_count": len(orphans), "orphans": orphans[:20],
        "top_degree_hubs": top_degree, "bridge_entities": bridges, "communities": communities,
        "degrees": degrees, "betweenness": betweenness,
        "betweenness_algorithm": "unweighted_undirected_brandes", "betweenness_approximate": betweenness_approximate,
        "betweenness_sources_used": betweenness_sources,
    }


def find_shortest_path(
    db: Session, investigation: Investigation, source_id: int, target_id: int, *,
    directed: bool = False, relationship_types: list[str] | None = None,
    verification_status: str | None = None, min_confidence: float = 0.0,
    max_hops: int = 12,
) -> dict:
    entities = db.query(Entity).filter_by(investigation_id=investigation.id).all()
    relationships = db.query(Relationship).filter_by(investigation_id=investigation.id).all()
    ent_map = {entity.id: entity for entity in entities}
    settings = {"directed": directed, "relationship_types": relationship_types or [],
                "verification_status": verification_status, "min_confidence": min_confidence,
                "max_hops": max_hops}
    if source_id not in ent_map or target_id not in ent_map:
        return {"found": False, "reason": "Source or target entity not found in this investigation", "nodes": [], "edges": [], "settings": settings}
    if source_id == target_id:
        entity = ent_map[source_id]
        return {"found": True, "length": 0, "nodes": [{"id": entity.id, "value": entity.value, "type": entity.entity_type}], "edges": [], "settings": settings}

    allowed_types = set(relationship_types or [])
    adjacency: dict[int, list[tuple[int, Relationship]]] = {entity.id: [] for entity in entities}
    for relation in relationships:
        if relation.confidence < min_confidence:
            continue
        if allowed_types and relation.relationship_type not in allowed_types:
            continue
        if verification_status and relation.verification_status != verification_status:
            continue
        if relation.source_entity_id not in adjacency or relation.target_entity_id not in adjacency:
            continue
        adjacency[relation.source_entity_id].append((relation.target_entity_id, relation))
        if not directed:
            adjacency[relation.target_entity_id].append((relation.source_entity_id, relation))

    queue = deque([source_id])
    parent: dict[int, tuple[int, Relationship] | None] = {source_id: None}
    depth = {source_id: 0}
    while queue:
        current = queue.popleft()
        if current == target_id:
            break
        if depth[current] >= max_hops:
            continue
        for neighbor, relation in adjacency.get(current, []):
            if neighbor not in parent:
                parent[neighbor] = (current, relation)
                depth[neighbor] = depth[current] + 1
                queue.append(neighbor)

    if target_id not in parent:
        reason = "No relationship path satisfies the selected direction and filters within the hop limit"
        return {"found": False, "reason": reason, "nodes": [], "edges": [], "settings": settings}

    path_nodes = []
    path_edges = []
    current_id: int | None = target_id
    while current_id is not None:
        entity = ent_map[current_id]
        path_nodes.append({"id": entity.id, "value": entity.value, "label": entity.label or entity.value, "type": entity.entity_type})
        step = parent[current_id]
        if step is None:
            break
        previous_id, relation = step
        path_edges.append({
            "id": relation.id, "source_id": relation.source_entity_id,
            "target_id": relation.target_entity_id, "type": relation.relationship_type,
            "direction": "source_to_target", "confidence": relation.confidence,
            "verification_status": relation.verification_status, "is_inferred": relation.is_inferred,
            "collection_source": relation.collection_source,
            "first_seen": relation.first_seen.isoformat() if relation.first_seen else None,
            "last_seen": relation.last_seen.isoformat() if relation.last_seen else None,
            "explanation": relation.explanation, "evidence_ids": _safe_list(relation.evidence_ids_json),
        })
        current_id = previous_id

    path_nodes.reverse()
    path_edges.reverse()
    return {"found": True, "length": len(path_edges), "nodes": path_nodes, "edges": path_edges, "settings": settings}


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
    relationship_types: list[str] | None = None,
    relationship_families: list[str] | None = None,
    focus_entity_id: int | None = None,
    neighbor_depth: int = 1,
    focus_direction: str = "both",
    limit: int = 250,
    offset: int = 0,
) -> dict:
    entities = db.query(Entity).filter_by(investigation_id=investigation.id).order_by(Entity.id.asc()).all()
    relationships = db.query(Relationship).filter_by(investigation_id=investigation.id).all()
    evidence_rows = db.query(Evidence).filter_by(investigation_id=investigation.id).all()
    ev_by_id = {ev.id: ev for ev in evidence_rows}

    filtered_entities = []
    for entity in entities:
        if entity.confidence < min_confidence:
            continue
        if entity_types and entity.entity_type not in entity_types:
            continue
        if mode == "infrastructure" and entity.entity_type not in INFRA_TYPES:
            continue
        if mode == "identity" and entity.entity_type not in IDENTITY_TYPES:
            continue
        entity_data = _safe_json(entity.data_json)
        if source_module and source_module not in (entity_data.get("_sources") or []):
            continue
        filtered_entities.append(entity)

    eligible_entity_ids = {entity.id for entity in filtered_entities}
    base_relationships = []
    for relation in relationships:
        if relation.source_entity_id not in eligible_entity_ids or relation.target_entity_id not in eligible_entity_ids:
            continue
        if relation.confidence < min_confidence:
            continue
        if verification_status and relation.verification_status != verification_status:
            continue
        if source_module and relation.collection_source and relation.collection_source != source_module:
            continue
        base_relationships.append(relation)

    focus_edge_ids: set[int] | None = None
    if focus_entity_id is not None:
        if focus_entity_id not in eligible_entity_ids:
            filtered_entities = []
            eligible_entity_ids = set()
            focus_edge_ids = set()
        else:
            depth_by_id = {focus_entity_id: 0}
            queue = deque([focus_entity_id])
            focus_edge_ids = set()
            while queue:
                current = queue.popleft()
                if depth_by_id[current] >= neighbor_depth:
                    continue
                for relation in base_relationships:
                    if focus_direction in {"both", "outgoing"} and relation.source_entity_id == current:
                        neighbor = relation.target_entity_id
                    elif focus_direction in {"both", "incoming"} and relation.target_entity_id == current:
                        neighbor = relation.source_entity_id
                    else:
                        continue
                    focus_edge_ids.add(relation.id)
                    if neighbor not in depth_by_id:
                        depth_by_id[neighbor] = depth_by_id[current] + 1
                        queue.append(neighbor)
            eligible_entity_ids = set(depth_by_id)
            filtered_entities = [entity for entity in filtered_entities if entity.id in eligible_entity_ids]

    focused_relationships = [relation for relation in base_relationships
                             if relation.source_entity_id in eligible_entity_ids
                             and relation.target_entity_id in eligible_entity_ids
                             and (focus_edge_ids is None or relation.id in focus_edge_ids)]
    relationship_type_facets: dict[str, int] = {}
    relationship_family_facets: dict[str, int] = {}
    for relation in focused_relationships:
        relationship_type_facets[relation.relationship_type] = relationship_type_facets.get(relation.relationship_type, 0) + 1
        family = relationship_family(relation.relationship_type)
        relationship_family_facets[family] = relationship_family_facets.get(family, 0) + 1

    selected_types = set(relationship_types or [])
    selected_families = set(relationship_families or [])
    filtered_relationships = [relation for relation in focused_relationships
                              if (not selected_types or relation.relationship_type in selected_types)
                              and (not selected_families or relationship_family(relation.relationship_type) in selected_families)]

    total_entities = len(filtered_entities)
    paged_entities = filtered_entities[offset: offset + limit]
    allowed_ids = {entity.id for entity in paged_entities}
    loaded_relationships = [relation for relation in filtered_relationships
                            if relation.source_entity_id in allowed_ids and relation.target_entity_id in allowed_ids]
    omitted_relationship_count = len(filtered_relationships) - len(loaded_relationships)
    entity_type_facets: dict[str, int] = {}
    for entity in filtered_entities:
        entity_type_facets[entity.entity_type] = entity_type_facets.get(entity.entity_type, 0) + 1

    nodes = []
    displayed_entity_ids = {str(e.id) for e in paged_entities}
    for index, e in enumerate(paged_entities):
        edata = _safe_json(e.data_json)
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
    for r in loaded_relationships:
        ev_ids = _safe_list(r.evidence_ids_json)
        linked_evidence = [ev_by_id[eid] for eid in ev_ids if eid in ev_by_id]
        ev_sources = [ev.source_name for ev in linked_evidence]
        ev_source_ids = [ev.source_id or ev.module_id for ev in linked_evidence]
        rprob = probability_assessment(r.confidence, source_count=max(1, len(set(ev_source_ids))), verification_status=r.verification_status or "directly_observed")
        edges.append({
            "id": f"r{r.id}",
            "source": str(r.source_entity_id),
            "target": str(r.target_entity_id),
            "label": r.relationship_type.replace("_", " "),
            "animated": bool(r.is_inferred),
            "data": {
                "relationshipId": r.id,
                "relationshipType": r.relationship_type,
                "relationshipFamily": relationship_family(r.relationship_type),
                "direction": "directed",
                "collectionSource": r.collection_source,
                "explanation": r.explanation,
                "confidence": r.confidence,
                "probabilityLevel": rprob["probability_level"],
                "probabilityLabel": rprob["probability_label"],
                "probabilityFactors": rprob["probability_factors"],
                "verificationStatus": r.verification_status,
                "isInferred": r.is_inferred,
                "evidenceIds": ev_ids,
                "sources": list(dict.fromkeys(ev_sources)),
                "sourceIds": list(dict.fromkeys(ev_source_ids)),
                "evidenceProvenance": [{"id": ev.id, "module_id": ev.module_id, "source_id": ev.source_id,
                                        "source_name": ev.source_name, "source_url": ev.source_url,
                                        "collected_at": ev.collected_at.isoformat() if ev.collected_at else None,
                                        "publication_at": ev.publication_at.isoformat() if ev.publication_at else None,
                                        "verification_status": ev.verification_status} for ev in linked_evidence],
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
        added_candidates: set[tuple[str, int]] = set()
        for match in corr.get("cross_investigation_matches") or []:
            other_id = match["investigation_id"]
            src_node_id = str(match.get("source_entity_id"))
            if src_node_id not in displayed_entity_ids or (src_node_id, other_id) in added_candidates:
                continue
            added_candidates.add((src_node_id, other_id))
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
                        "cross_match": True,
                        "meta": {"investigation_id": other_id},
                    },
                })
            edges.append({
                "id": f"x-{src_node_id}-{bridge_node_id}",
                "source": src_node_id,
                "target": bridge_node_id,
                "label": "cross-case candidate",
                "animated": False,
                "data": {"explanation": match["reason"], "verificationStatus": "inferred",
                         "isInferred": True, "cross_match": True},
            })

    metrics = compute_graph_metrics(nodes, edges)
    return {
        "nodes": nodes,
        "edges": edges,
        "relationship_bundles": aggregate_relationships(edges, investigation.id),
        "relationship_family_bundles": aggregate_relationships(edges, investigation.id, group_by_family=True),
        "facets": {
            "entity_types": [{"value": key, "count": value} for key, value in sorted(entity_type_facets.items())],
            "relationship_types": [{"value": key, "count": value} for key, value in sorted(relationship_type_facets.items())],
            "relationship_families": [{"value": key, "count": value} for key, value in sorted(relationship_family_facets.items())],
        },
        "correlations": corr,
        "metrics": metrics,
        "pagination": {
            "total_entities": total_entities, "limit": limit, "offset": offset,
            "has_more": offset + limit < total_entities,
            "eligible_relationships": len(filtered_relationships),
            "loaded_relationships": len([edge for edge in edges if (edge.get("data") or {}).get("relationshipId") is not None]),
            "omitted_relationships_due_to_node_page": omitted_relationship_count,
            "all_relationships_loaded": omitted_relationship_count == 0,
        },
        "focus": {"entity_id": focus_entity_id, "neighbor_depth": neighbor_depth if focus_entity_id else None,
                  "direction": focus_direction if focus_entity_id else None,
                  "visible_entity_ids": sorted(eligible_entity_ids) if focus_entity_id else None},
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
        if ev.entity_id == entity_id:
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
