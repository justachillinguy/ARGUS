from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from app.core.database import Base, get_db
from app.main import app
from app.models import Investigation
from app.services.events import event_bus


def test_first_run_auth_and_investigation_flow():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)

    def override_db():
        session = TestingSession()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = override_db
    try:
        with TestClient(app) as client:
            assert client.get("/api/v1/auth/status").json()["registration_open"] is True
            response = client.post("/api/v1/auth/register", json={
                "email": "first@example.com", "password": "CorrectHorse2026", "display_name": "First Admin"
            })
            assert response.status_code == 200
            token = response.json()["access_token"]
            headers = {"Authorization": f"Bearer {token}"}
            variants = client.post("/api/v1/usernames/variants", headers=headers, json={"username": "randomname", "limit": 100})
            assert variants.status_code == 200
            candidate_values = {item["candidate"] for item in variants.json()["candidates"]}
            assert {"random_name", "random.name", "randomname123"} <= candidate_values
            assert variants.json()["lookup_performed"] is False
            assert client.post("/api/v1/usernames/variants", json={"username": "randomname"}).status_code == 401
            dork_result = client.post("/api/v1/dorks/contextual", headers=headers, json={"username": "randomname", "platform": "reddit", "phrase": "public phrase"})
            assert dork_result.status_code == 200
            assert all(item["executed"] is False for item in dork_result.json()["queries"])
            assert any("site:reddit.com" in item["query"] for item in dork_result.json()["queries"])
            assert client.post("/api/v1/auth/register", json={
                "email": "second@example.com", "password": "CorrectHorse2026", "display_name": "Second User"
            }).status_code == 403
            created = client.post("/api/v1/investigations", headers=headers, json={
                "title": "Authorized domain review", "description": "Test scope", "target_type": "domain", "target": "Example.COM"
            })
            assert created.status_code == 201
            investigation_id = created.json()["id"]
            assert created.json()["target"] == "example.com"
            url_created = client.post("/api/v1/investigations", headers=headers, json={
                "title": "Promoted URL target", "description": "Path URL normalization", "target_type": "domain", "target": "https://example.com/about"
            })
            assert url_created.status_code == 201
            assert url_created.json()["target_type"] == "url"
            with TestingSession() as db:
                url_investigation_id = url_created.json()["id"]
                assert db.query(Investigation).filter_by(id=url_investigation_id).one().target_type == "url"
                from app.models import Entity, InvestigationTarget
                assert db.query(Entity).filter_by(investigation_id=url_investigation_id).one().entity_type == "url"
                assert db.query(InvestigationTarget).filter_by(investigation_id=url_investigation_id).one().target_type == "url"
            detail = client.get(f"/api/v1/investigations/{investigation_id}", headers=headers)
            assert detail.status_code == 200 and len(detail.json()["entities"]) == 1
            with TestingSession() as db:
                investigation = db.query(Investigation).filter_by(id=investigation_id).one()
                event_bus.publish(investigation_id, "test.replay", {"message": "persisted"}, db=db)
            query_only_events = client.get(
                f"/api/v1/investigations/{investigation_id}/events?token={token}"
            )
            assert query_only_events.status_code == 401
            with client.stream("GET", f"/api/v1/investigations/{investigation_id}/events", headers=headers) as response:
                assert response.status_code == 200
                lines = iter(response.iter_lines())
                assert next(lines).startswith("id: ")
                assert next(lines) == "event: test.replay"
                assert next(lines).startswith("data: ")
            assert client.get(f"/api/v1/investigations/{investigation_id}/events?after_id=-1", headers=headers).status_code == 422
            assert client.get("/api/v1/investigations/99999", headers=headers).status_code == 404
            assert client.get("/api/v1/dashboard", headers=headers).json()["active_investigations"] == 2
            pdf = client.get(f"/api/v1/investigations/{investigation_id}/report.pdf", headers=headers).content
            assert pdf.startswith(b"%PDF-1.4")
            assert b"/F1 3 0 R" in pdf and b"3 0 obj" in pdf and b"xref" in pdf
            assert client.get("/api/v1/audit-logs", headers=headers).status_code == 200
            assert client.get("/api/v1/investigations").status_code == 401
            logout_response = client.post("/api/v1/auth/logout", headers=headers)
            assert logout_response.status_code == 200
            assert logout_response.json() == {"ok": True, "scope": "all_sessions"}
            assert client.get("/api/v1/auth/me", headers=headers).status_code == 401
            assert client.get("/api/v1/auth/me", headers=headers).status_code == 401
    finally:
        app.dependency_overrides.clear()
        Base.metadata.drop_all(engine)
        engine.dispose()
