import json
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from app.core.database import Base
from app.models import Investigation, Entity, Evidence, Relationship
from app.collectors.base import CollectionResult
from app.services.correlation import persist_result


class FakeCollector:
    module_id = "test.collector"
    name = "Test collector"


def test_entities_are_deduplicated_and_edges_are_evidence_linked():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, expire_on_commit=False)
    with Session() as db:
        investigation = Investigation(public_id="test-id", owner_id=1, title="Test", description="", target_type="domain", target="example.com", status="pending")
        db.add(investigation); db.commit(); db.refresh(investigation)
        db.add(Entity(investigation_id=investigation.id, entity_type="domain", value="example.com", normalized_value="example.com", label="example.com", data_json="{}", confidence=1.0))
        db.commit()
        result = CollectionResult(
            entities=[{"entity_type":"ip","value":"1.1.1.1","label":"Public IP","data":{},"confidence":0.9}],
            relationships=[{"source":"example.com","target":"1.1.1.1","type":"resolves_to","explanation":"DNS answer observed","confidence":0.9}],
            evidence=[{"module_id":"test.collector","source_name":"Test source","source_url":"https://example.com","normalized":{"a":"1.1.1.1"},"confidence":0.9,"verification_status":"directly_observed"}],
        )
        added, evidence_count = persist_result(db, investigation.id, FakeCollector(), result)
        assert added == 1 and evidence_count == 1
        assert db.query(Relationship).one().observation_count == 1
        persist_result(db, investigation.id, FakeCollector(), result)
        assert db.query(Entity).filter_by(investigation_id=investigation.id).count() == 2
        assert db.query(Relationship).filter_by(investigation_id=investigation.id).count() == 1
        evidence = db.query(Evidence).filter_by(investigation_id=investigation.id).first()
        assert len(evidence.evidence_hash) == 64
        assert json.loads(evidence.normalized_json)["a"] == "1.1.1.1"
        edge = db.query(Relationship).one()
        assert edge.observation_count == 1
        assert json.loads(edge.evidence_ids_json) == [evidence.id]

        db.add(Entity(investigation_id=investigation.id, entity_type="organization",
                      value="example.com", normalized_value="example.com", label="Same label"))
        db.flush()
        ambiguous = CollectionResult(relationships=[
            {"source": "example.com", "target": "1.1.1.1", "type": "ambiguous"}
        ])
        persist_result(db, investigation.id, FakeCollector(), ambiguous)
        assert not db.query(Relationship).filter_by(relationship_type="ambiguous").count()
        ambiguous.relationships[0]["source_type"] = "domain"
        persist_result(db, investigation.id, FakeCollector(), ambiguous)
        candidate = db.query(Relationship).filter_by(relationship_type="ambiguous").one()
        assert candidate.source_entity_id == db.query(Entity).filter_by(entity_type="domain").one().id
        assert candidate.is_inferred and candidate.verification_status == "inferred"
    Base.metadata.drop_all(engine)
