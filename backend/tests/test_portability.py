"""Tests for owner-scoped Export All / Import All investigation bundles & prompt ID substitution."""
from __future__ import annotations

import json
import uuid
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base, get_db
from app.main import app
from app.models import Entity, Evidence, Hypothesis, Investigation, Relationship, User
from app.services.ai_mode import build_task_prompts


def _setup_test_db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)

    def override_db():
        s = TestingSession()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_db] = override_db
    return engine, TestingSession


def test_export_all_and_import_bundle_with_id_remapping():
    _, Session = _setup_test_db()
    try:
        client = TestClient(app)
        reg = client.post(
            "/api/v1/auth/register",
            json={"email": "backup@example.com", "password": "StrongPassword123!", "display_name": "BackupLead"},
        )
        headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}
        with Session() as db:
            user = db.query(User).first()
            inv = Investigation(
                public_id=uuid.uuid4().hex,
                owner_id=user.id,
                title="Backup Domain",
                target="example.org",
                target_type="domain",
                ai_mode="ai_only",
                status="completed",
            )
            db.add(inv)
            db.flush()
            e1 = Entity(investigation_id=inv.id, entity_type="domain", value="example.org", normalized_value="example.org", label="example.org", confidence=1.0)
            e2 = Entity(investigation_id=inv.id, entity_type="ip", value="93.184.216.34", normalized_value="93.184.216.34", label="93.184.216.34", confidence=0.95)
            db.add_all([e1, e2])
            db.flush()
            ev = Evidence(
                investigation_id=inv.id,
                entity_id=e1.id,
                module_id="domain.dns",
                source_name="DNS",
                source_url="https://example.org",
                confidence=0.95,
                evidence_hash="a" * 64,
                normalized_json=json.dumps({"a": ["93.184.216.34"]}),
            )
            db.add(ev)
            db.flush()
            rel = Relationship(
                investigation_id=inv.id,
                source_entity_id=e1.id,
                target_entity_id=e2.id,
                relationship_type="resolves_to",
                explanation="DNS A record",
                confidence=0.95,
                evidence_ids_json=json.dumps([ev.id]),
            )
            hyp = Hypothesis(
                investigation_id=inv.id,
                title="Primary origin IP",
                description="Matches DNS A record",
                supporting_evidence_ids_json=json.dumps([ev.id]),
                confidence=0.9,
            )
            db.add_all([rel, hyp])
            db.commit()

            prompts = build_task_prompts(db, inv, task_keys=["pivot_planner"])
            assert len(prompts) == 1
            assert f"argus ai submit {inv.id} {prompts[0].id}" in prompts[0].prompt_text
            assert "<TASK_ID>" not in prompts[0].prompt_text

        exp_resp = client.get("/api/v1/investigations/export", headers=headers)
        assert exp_resp.status_code == 200
        bundle = exp_resp.json()
        assert bundle["schema"] == "argus.investigations.bundle.v1"
        assert bundle["total_investigations"] == 1
        assert len(bundle["investigations"][0]["entities"]) == 2
        assert len(bundle["investigations"][0]["relationships"]) == 1

        imp_resp = client.post("/api/v1/investigations/import", headers=headers, json=bundle)
        assert imp_resp.status_code == 201
        imp_data = imp_resp.json()
        assert imp_data["imported_count"] == 1
        new_id = imp_data["investigations"][0]["id"]
        assert new_id != bundle["investigations"][0]["legacy_id"]

        detail = client.get(f"/api/v1/investigations/{new_id}", headers=headers)
        assert detail.status_code == 200
        d = detail.json()
        assert len(d["entities"]) == 2
        assert len(d["relationships"]) == 1
        assert len(d["evidence"]) == 1
        assert len(d["hypotheses"]) == 1
    finally:
        app.dependency_overrides.clear()
