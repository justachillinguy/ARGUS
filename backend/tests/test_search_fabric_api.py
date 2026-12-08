from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base, get_db
from app.core.security import create_access_token
from app.main import app
from app.models import User


def _fixture_response(query, providers, filters):
    return {
        "query": query, "query_kind": filters.get("query_kind", "general"),
        "plan": ["explicit provider plan"], "selected_providers": providers,
        "provider_outcomes": {provider: {"status": "completed", "count": 1} for provider in providers},
        "results": [{"title": "Public reference", "url": "https://example.org/reference",
                     "canonical_url": "https://example.org/reference", "description": "Fixture result",
                     "provider": providers[0], "providers": providers, "engine": providers[0], "engines": [providers[0]],
                     "query": query, "search_position": 1, "published_at": None, "relevance": .9,
                     "domain": "example.org", "language": "en", "retrieved_at": "2026-12-07T00:00:00+00:00",
                     "verification_status": "search_index_reference", "indexed_by_providers": providers,
                     "independent_sources": 1, "metadata": {}}],
        "result_count": 1, "verification_status": "search_index_reference",
        "limitations": ["fixture results are not verified"], "paid_spend_estimate_usd": 0.0,
        "paid_provider_fallback": False, "execution_mode": "selected adapters only",
    }


def test_search_fabric_requires_explicit_query_disclosure_and_persists_owner_scoped_run(monkeypatch):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)

    def override_db():
        with TestingSession() as session:
            yield session

    calls = []
    monkeypatch.setattr("app.main.run_search_fabric", lambda query, providers, filters: calls.append((query, providers, filters)) or _fixture_response(query, providers, filters))
    app.dependency_overrides[get_db] = override_db
    try:
        client = TestClient(app)
        registered = client.post("/api/v1/auth/register", json={
            "email": "fabric@example.test", "password": "CorrectHorse2026", "display_name": "Fabric Tester",
        })
        assert registered.status_code == 200
        headers = {"Authorization": f"Bearer {registered.json()['access_token']}"}
        payload = {"query": "public reference", "providers": ["searxng"], "query_kind": "general"}
        assert client.post("/api/v1/search-fabric/search", headers=headers, json=payload).status_code == 400
        assert calls == []

        response = client.post("/api/v1/search-fabric/search", headers=headers,
                               json={**payload, "confirm_external_search": True})
        assert response.status_code == 201
        body = response.json()
        assert body["run_id"] > 0 and body["results"][0]["verification_status"] == "search_index_reference"
        assert body["paid_provider_fallback"] is False
        assert calls[0][0:2] == ("public reference", ["searxng"])
        history = client.get("/api/v1/search-fabric/runs", headers=headers)
        assert history.status_code == 200 and history.json()["items"][0]["query"] == "public reference"
        detail = client.get(f"/api/v1/search-fabric/runs/{body['run_id']}", headers=headers)
        assert detail.status_code == 200 and detail.json()["results"][0]["canonical_url"] == "https://example.org/reference"
        with TestingSession() as session:
            other = User(email="other-fabric@example.test", password_hash="not-a-real-password", display_name="Other Tester")
            session.add(other)
            session.commit()
            other_token = create_access_token(other.id)
        other_headers = {"Authorization": f"Bearer {other_token}"}
        assert client.get(f"/api/v1/search-fabric/runs/{body['run_id']}", headers=other_headers).status_code == 404
        assert client.get("/api/v1/search-fabric/runs/99999", headers=headers).status_code == 404
    finally:
        app.dependency_overrides.clear()
        Base.metadata.drop_all(engine)
        engine.dispose()


def test_dork_execution_requires_consent_and_routes_through_searxng(monkeypatch):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)

    def override_db():
        with TestingSession() as session:
            yield session

    calls = []
    monkeypatch.setattr("app.main.run_search_fabric", lambda query, providers, filters: calls.append((query, providers, filters)) or _fixture_response(query, providers, filters))
    app.dependency_overrides[get_db] = override_db
    try:
        client = TestClient(app)
        registered = client.post("/api/v1/auth/register", json={
            "email": "dork-fabric@example.test", "password": "CorrectHorse2026", "display_name": "Dork Tester",
        })
        headers = {"Authorization": f"Bearer {registered.json()['access_token']}"}
        payload = {"query": 'site:example.org "public reference"', "limit": 5}
        assert client.post("/api/v1/dorks/search", headers=headers, json=payload).status_code == 400
        assert calls == []
        response = client.post("/api/v1/dorks/search", headers=headers,
                               json={**payload, "confirm_external_search": True})
        assert response.status_code == 200
        assert calls[0][1] == ["searxng"]
        assert "site:example.org" in calls[0][0]
    finally:
        app.dependency_overrides.clear()
        Base.metadata.drop_all(engine)
        engine.dispose()
