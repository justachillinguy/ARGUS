from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base
from app.models import Entity, Investigation, Relationship, User
from app.services.graph_engine import (
    aggregate_relationships, build_filtered_graph, compute_graph_metrics, find_shortest_path,
)


def test_aggregate_edges_keep_exact_types_direction_and_original_confidences():
    def edge(edge_id, source, target, kind, confidence):
        return {"id": f"r{edge_id}", "source": source, "target": target, "label": kind,
                "data": {"relationshipId": edge_id, "relationshipType": kind,
                         "relationshipFamily": "social", "direction": "directed",
                         "confidence": confidence, "verificationStatus": "directly_observed",
                         "evidenceIds": [edge_id], "sourceIds": ["provider-a"]}}

    source_edges = [edge(1, "a", "b", "authored", .35), edge(2, "a", "b", "authored", .91),
                    edge(3, "a", "b", "commented_on", .6), edge(4, "b", "a", "authored", .8)]
    compact = aggregate_relationships(source_edges, 9)
    assert len(compact) == 3
    authored = next(group for group in compact if group["source"] == "a" and group["relationshipType"] == "authored")
    assert authored["count"] == 2
    assert authored["confidenceDistribution"]["values"] == [.35, .91]
    assert authored["memberRelationshipIds"] == ["1", "2"]
    assert authored["independentSourceCount"] is None

    family = aggregate_relationships(source_edges[:3], 9, group_by_family=True)
    assert len(family) == 1
    assert family[0]["typeBreakdown"] == {"authored": 2, "commented_on": 1}


def test_graph_density_uses_unique_pairs_and_bounded_brandes_approximation():
    nodes = [{"id": str(index), "data": {"label": str(index), "entityType": "username"}} for index in range(3)]
    edges = ([{"source": "0", "target": "1"}] * 5 +
             [{"source": "1", "target": "0"}, {"source": "1", "target": "2"}])
    metrics = compute_graph_metrics(nodes, edges)
    assert metrics["relationship_record_count"] == 7
    assert metrics["unique_undirected_node_pairs"] == 2
    assert metrics["unique_directed_connections"] == 3
    assert metrics["parallel_relationship_records"] == 4
    assert metrics["undirected_density"] == round(2 / 3, 6)
    assert 0 <= metrics["directed_density"] <= 1

    large_nodes = [{"id": str(index), "data": {"label": str(index), "entityType": "username"}} for index in range(80)]
    chain = [{"source": str(index), "target": str(index + 1)} for index in range(79)]
    large = compute_graph_metrics(large_nodes, chain)
    assert large["betweenness_approximate"] is True
    assert large["betweenness_sources_used"] == 64
    assert all(0 <= score <= 1 for score in large["betweenness"].values())


def test_directed_and_undirected_paths_and_filters():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, expire_on_commit=False)
    try:
        with Session() as db:
            owner = User(email="graph51@example.test", password_hash="unused")
            db.add(owner)
            db.flush()
            investigation = Investigation(owner_id=owner.id, public_id="graph51-test", title="Graph 5.1",
                                          target_type="domain", target="example.org")
            db.add(investigation)
            db.flush()
            entities = [Entity(investigation_id=investigation.id, entity_type="username", value=value,
                               normalized_value=value, label=value) for value in ("a", "b", "c")]
            db.add_all(entities)
            db.flush()
            first, middle, last = entities
            db.add_all([
                Relationship(investigation_id=investigation.id, source_entity_id=first.id,
                             target_entity_id=middle.id, relationship_type="authored", confidence=.8,
                             verification_status="directly_observed"),
                Relationship(investigation_id=investigation.id, source_entity_id=middle.id,
                             target_entity_id=last.id, relationship_type="resolves_to", confidence=.9,
                             verification_status="inferred", is_inferred=True),
            ])
            db.flush()
            assert find_shortest_path(db, investigation, last.id, first.id)["found"] is True
            assert find_shortest_path(db, investigation, last.id, first.id, directed=True)["found"] is False
            assert find_shortest_path(db, investigation, first.id, last.id, directed=True,
                                      relationship_types=["authored"], max_hops=3)["found"] is False
            assert find_shortest_path(db, investigation, first.id, last.id, directed=True,
                                      min_confidence=.85)["found"] is False
            directed = find_shortest_path(db, investigation, first.id, last.id, directed=True)
            assert [edge["direction"] for edge in directed["edges"]] == ["source_to_target"] * 2
            assert directed["edges"][1]["verification_status"] == "inferred"
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()


def test_graph_filters_focus_facets_and_transparent_node_pagination():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, expire_on_commit=False)
    try:
        with Session() as db:
            owner = User(email="graph-filters@example.test", password_hash="unused")
            db.add(owner)
            db.flush()
            investigation = Investigation(owner_id=owner.id, public_id="graph-filter-test", title="Filters",
                                          target_type="domain", target="example.org")
            db.add(investigation)
            db.flush()
            nodes = [Entity(investigation_id=investigation.id, entity_type="username", value=f"u{i}",
                            normalized_value=f"u{i}", label=f"u{i}") for i in range(4)]
            db.add_all(nodes)
            db.flush()
            a, b, c, d = nodes
            db.add_all([
                Relationship(investigation_id=investigation.id, source_entity_id=a.id, target_entity_id=b.id,
                             relationship_type="authored", confidence=.9, verification_status="directly_observed"),
                Relationship(investigation_id=investigation.id, source_entity_id=b.id, target_entity_id=c.id,
                             relationship_type="commented_on", confidence=.8, verification_status="directly_observed"),
                Relationship(investigation_id=investigation.id, source_entity_id=d.id, target_entity_id=a.id,
                             relationship_type="resolves_to", confidence=.4, verification_status="inferred", is_inferred=True),
            ])
            db.flush()
            result = build_filtered_graph(db, investigation, {}, focus_entity_id=b.id, neighbor_depth=1,
                                          relationship_types=["authored", "commented_on"], limit=2)
            assert {node["id"] for node in result["nodes"]} == {str(a.id), str(b.id)}
            assert result["facets"]["relationship_types"] == [
                {"value": "authored", "count": 1}, {"value": "commented_on", "count": 1},
            ]
            assert result["pagination"]["eligible_relationships"] == 2
            assert result["pagination"]["omitted_relationships_due_to_node_page"] == 1
            assert result["pagination"]["all_relationships_loaded"] is False
            filtered = build_filtered_graph(db, investigation, {}, relationship_families=["infrastructure"])
            assert len(filtered["edges"]) == 1
            assert filtered["edges"][0]["data"]["relationshipFamily"] == "infrastructure"
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()
