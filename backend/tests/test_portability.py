"""Tests for owner-scoped Export All / Import All investigation bundles & prompt ID substitution."""
from __future__ import annotations

import hashlib
import json
import uuid
from io import BytesIO

from PIL import Image
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base, get_db
from app.core.security import create_access_token, hash_password
from app.main import app
from app.models import AnalystAnnotation, Entity, Evidence, Hypothesis, Investigation, Relationship, User
from app.services.ai_mode import build_task_prompts
from app.services import portability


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
            db.add(AnalystAnnotation(
                owner_id=user.id, investigation_id=inv.id, target_kind="evidence", target_id=ev.id,
                note="Evidence annotation", tags_json='["reviewed"]',
            ))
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
        with Session() as db:
            other_user = User(email="other@example.org", password_hash=hash_password("OtherStrongPassword123!"))
            db.add(other_user)
            db.commit()
            db.refresh(other_user)
            other_headers = {"Authorization": f"Bearer {create_access_token(other_user.id, other_user.auth_token_version)}"}
        original_id = bundle["investigations"][0]["legacy_id"]
        assert client.get(f"/api/v1/investigations/{original_id}/export", headers=other_headers).status_code == 404
        assert client.get("/api/v1/investigations/export", headers=other_headers).json()["total_investigations"] == 0
        unsigned = {key: value for key, value in bundle.items() if key != "integrity"}
        canonical = json.dumps(unsigned, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
        assert bundle["integrity"] == {"algorithm": "sha256", "digest": hashlib.sha256(canonical).hexdigest()}

        single_export = client.get(f"/api/v1/investigations/{bundle['investigations'][0]['legacy_id']}/export", headers=headers)
        assert single_export.status_code == 200
        assert single_export.json()["total_investigations"] == 1
        assert client.get("/api/v1/investigations/99999/export", headers=headers).status_code == 404

        assert client.post(f"/api/v1/investigations/{original_id}/duplicate", headers=other_headers).status_code == 404
        copied = client.post(f"/api/v1/investigations/{original_id}/duplicate", headers=headers)
        assert copied.status_code == 201
        clone = copied.json()
        assert clone["id"] != original_id and clone["title"] == "Backup Domain (copy)"
        assert clone["evidence_imported"] == 1
        copied_detail = client.get(f"/api/v1/investigations/{clone['id']}", headers=headers).json()
        assert copied_detail["investigation"]["exclude_from_correlation"]
        assert not copied_detail["tasks"]

        tampered = json.loads(json.dumps(bundle))
        tampered["investigations"][0]["title"] = "modified after export"
        rejected = client.post("/api/v1/investigations/import", headers=headers, json=tampered)
        assert rejected.status_code == 422
        assert "integrity check failed" in rejected.json()["detail"].lower()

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
        old_evidence_id = bundle["investigations"][0]["evidence"][0]["legacy_id"]
        assert d["relationships"][0]["evidence_ids"] == [d["evidence"][0]["id"]]
        assert d["relationships"][0]["evidence_ids"] != [old_evidence_id]
        imported_annotation = next(a for a in d["annotations"] if a["note"] == "Evidence annotation")
        assert imported_annotation["target_id"] == d["evidence"][0]["id"]
        assert imported_annotation["target_id"] != old_evidence_id
        assert imported_annotation["tags"] == ["reviewed"]
        assert d["evidence"][0]["collected_at"] == bundle["investigations"][0]["evidence"][0]["collected_at"]
    finally:
        app.dependency_overrides.clear()
