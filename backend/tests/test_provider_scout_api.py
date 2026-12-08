from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base, get_db
from app.main import app
from app.models import ProviderScoutCandidate, User


def test_provider_scout_requires_explicit_external_search_confirmation(monkeypatch):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)

    def override_db():
        with TestingSession() as session:
            yield session

    calls = []
    monkeypatch.setattr("app.main.scout_discover", lambda db, owner, query, sources: calls.append((query, sources)) or {
        "outcomes": {"github": {"status": "completed", "candidates": 0}},
        "candidates_upserted": 0, "execution": "none",
        "note": "recommendation only",
    })
    app.dependency_overrides[get_db] = override_db
    try:
        client = TestClient(app)
        registered = client.post("/api/v1/auth/register", json={
            "email": "provider-scout@example.test", "password": "CorrectHorse2026", "display_name": "Scout Tester",
        })
        assert registered.status_code == 200
        headers = {"Authorization": f"Bearer {registered.json()['access_token']}"}
        payload = {"query": "public profile provider", "sources": ["github"]}
        blocked = client.post("/api/v1/provider-scout/search", headers=headers, json=payload)
        assert blocked.status_code == 400
        assert calls == []

        accepted = client.post("/api/v1/provider-scout/search", headers=headers,
                               json={**payload, "confirm_external_search": True})
        assert accepted.status_code == 200
        assert calls == [("public profile provider", ["github"])]
        assert accepted.json()["execution"] == "none"
        assert client.get("/api/v1/provider-scout/candidates", headers=headers).json() == {
            "items": [], "total": 0, "execution_enabled": False,
        }
        with TestingSession() as db:
            owner = db.query(User).filter_by(email="provider-scout@example.test").one()
            candidate = ProviderScoutCandidate(owner_id=owner.id, source="github", candidate_key="review-test",
                                               title="review test", url="https://github.com/example/review-test")
            db.add(candidate)
            db.commit()
            candidate_id = candidate.id
        reviewed = client.patch(f"/api/v1/provider-scout/candidates/{candidate_id}", headers=headers,
                                json={"decision": "reviewed", "note": "Inspected manually."})
        assert reviewed.status_code == 200
        assert reviewed.json()["review_state"] == "reviewed"
        assert reviewed.json()["execution_enabled"] is False
        assert client.patch("/api/v1/provider-scout/candidates/99999", headers=headers,
                            json={"decision": "reviewed"}).status_code == 404
    finally:
        app.dependency_overrides.clear()
        Base.metadata.drop_all(engine)
        engine.dispose()
