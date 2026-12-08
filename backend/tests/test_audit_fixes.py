"""Regression tests for engineering audit fixes: planner IDs, Play Store HTML parser,
fan-out bounds & caching, structured log redaction, route dedup, dashboard telemetry, and pagination.
"""
from __future__ import annotations

import json
import secrets
from io import BytesIO

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.collectors.apps_osint as apps_mod
import app.main as main_mod
from app.collectors.registry import COLLECTORS
from app.core.config import Settings
from app.core.database import Base, get_db
from app.core.logging import redact_sensitive
from app.core.security import resolve_bearer_user
from app.main import app
from app.models import ChangeEvent, Entity, Investigation, InvestigationEvent, ModuleRun
from app.services.planner import MODULE_PRIORITY


def _client_with_db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)

    def override_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_db
    client = TestClient(app)
    client.post(
        "/api/v1/auth/register",
        json={"email": "auditor@example.com", "password": "StrongPassword123!", "display_name": "Auditor"},
    )
    tok = client.post(
        "/api/v1/auth/login",
        json={"email": "auditor@example.com", "password": "StrongPassword123!"},
    ).json()["access_token"]
    return client, {"Authorization": f"Bearer {tok}"}, TestingSession, engine


def test_planner_module_priorities_match_registered_collectors():
    missing_from_registry = set(MODULE_PRIORITY) - set(COLLECTORS)
    assert not missing_from_registry, f"Stale MODULE_PRIORITY keys: {missing_from_registry}"
    for key in ("web.metadata", "email.dns", "social.search", "network.rdap", "web.mentions"):
        assert key in MODULE_PRIORITY


def test_play_listing_parser_handles_reversed_meta_attributes_and_caching(monkeypatch):
    apps_mod.clear_app_lookup_cache()
    calls = {"count": 0}

    def fake_get(url: str, *args, **kwargs):
        calls["count"] += 1
        return 200, {}, (
            '<html><head>'
            '<meta content="Signal Messenger - Apps on Google Play" property="og:title">'
            '<meta content="Private encrypted messaging" name="description">'
            '<meta content="https://cdn.example.com/icon.png" property="og:image">'
            '<script type="application/ld+json">{"@type":"SoftwareApplication","author":{"name":"Signal Foundation"}}</script>'
            '<a href="mailto:support@signal.org">Support</a>'
            '</head></html>'
        ).encode("utf-8")

    monkeypatch.setattr(apps_mod, "safe_http_get", fake_get)
    first = apps_mod.fetch_live_play_app("org.example.reversed")
    second = apps_mod.fetch_live_play_app("org.example.reversed")
    assert first is not None and second is not None
    assert first["name"] == "Signal Messenger"
    assert first["developer"] == "Signal Foundation"
    assert first["icon_url"] == "https://cdn.example.com/icon.png"
    assert first["developer_email"] == "support@signal.org"
    assert calls["count"] == 1, "Repeated live Play Store listing lookup should hit bounded TTL cache"


def test_search_play_bounds_live_listing_fanout(monkeypatch):
    apps_mod.clear_app_lookup_cache()
    fetched_details: list[str] = []

    def fake_get(url: str, *args, **kwargs):
        if "play.google.com/store/search" in url:
            ids = [f"com.unlisted.app{i}" for i in range(10)]
            html = "".join(f'<a href="/store/apps/details?id={pkg}">{pkg}</a>' for pkg in ids)
            return 200, {}, html.encode("utf-8")
        if "details?id=" in url:
            fetched_details.append(url)
            return 404, {}, b""
        return 404, {}, b""

    monkeypatch.setattr(apps_mod, "safe_http_get", fake_get)
    apps_mod._search_play("zzzzunlistedquery999", limit=1)
    assert len(fetched_details) <= 3


def test_structured_log_redacts_secrets():
    raw = "Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.secretpayload api_key=sk-1234567890 password=mysecret"
    masked = redact_sensitive(raw)
    assert "secretpayload" not in masked
    assert "sk-1234567890" not in masked
    assert "mysecret" not in masked
    assert masked.count("[REDACTED]") >= 3


def test_delete_investigation_route_is_unique_and_cleans_events_and_dashboard_telemetry():
    delete_routes = [
        r for r in app.routes
        if getattr(r, "path", None) == "/api/v1/investigations/{investigation_id}" and "DELETE" in getattr(r, "methods", set())
    ]
    assert len(delete_routes) == 1

    client, headers, TestingSession, engine = _client_with_db()
    try:
        res = client.post(
            "/api/v1/investigations",
            headers=headers,
            json={"title": "Audit Case", "target_type": "domain", "target": "example.com", "mode": "standard"},
        )
        assert res.status_code == 201
        inv_id = res.json()["id"]

        with TestingSession() as db:
            db.add(InvestigationEvent(investigation_id=inv_id, event_type="task.started", payload_json="{}"))
            db.add(Entity(
                investigation_id=inv_id, entity_type="ip", value="93.184.216.34",
                normalized_value="93.184.216.34", label="93.184.216.34", confidence=0.92,
                is_primary_target=False, source_count=2,
            ))
            db.add(ModuleRun(
                investigation_id=inv_id, module_id="domain.ct", status="failed",
                target_value="example.com", error_message="Timeout upstream",
            ))
            db.add(ChangeEvent(
                investigation_id=inv_id, change_type="new_entity", severity="medium",
                summary="Discovered IP 93.184.216.34",
            ))
            db.commit()

        dash = client.get("/api/v1/dashboard", headers=headers)
        assert dash.status_code == 200
        d = dash.json()
        assert d["source_summary"]["registered_collectors"] == len(COLLECTORS)
        assert len(d["recent_findings"]) == 1
        assert len(d["recent_failed_runs"]) == 1
        assert len(d["recent_graph_changes"]) == 1
        assert "agent_activity" in d and "task_queue" in d

        ents_page = client.get("/api/v1/entities?limit=1&offset=1", headers=headers)
        assert ents_page.status_code == 200
        assert ents_page.json()["total"] == 2
        assert len(ents_page.json()["items"]) == 1

        # Upload image and fetch via Authorization header (not query token)
        buf = BytesIO()
        Image.new("RGB", (8, 8), (255, 48, 70)).save(buf, format="PNG")
        up = client.post(
            "/api/v1/investigations/upload-image",
            headers=headers,
            files={"file": ("eye.png", buf.getvalue(), "image/png")},
        )
        assert up.status_code == 201
        media_resp = client.get(f"/api/v1/media/{up.json()['filename']}", headers=headers)
        assert media_resp.status_code == 200

        del_res = client.delete(f"/api/v1/investigations/{inv_id}", headers=headers)
        assert del_res.status_code == 200
        assert del_res.json()["deleted"] is True

        with TestingSession() as db:
            assert db.query(Investigation).filter_by(id=inv_id).first() is None
            assert db.query(InvestigationEvent).filter_by(investigation_id=inv_id).count() == 0
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def test_resolve_sse_user_and_events_replay(monkeypatch):
    client, headers, TestingSession, engine = _client_with_db()
    monkeypatch.setattr(main_mod, "SessionLocal", TestingSession)
    try:
        tok = headers["Authorization"].split(" ", 1)[1]
        with TestingSession() as db:
            with pytest.raises(HTTPException):
                resolve_bearer_user(db)
            assert resolve_bearer_user(db, authorization=f"Bearer {tok}").email == "auditor@example.com"

        res = client.post(
            "/api/v1/investigations",
            headers=headers,
            json={"title": "SSE Case", "target_type": "domain", "target": "example.com", "mode": "standard"},
        )
        inv_id = res.json()["id"]
        with TestingSession() as db:
            db.add(InvestigationEvent(investigation_id=inv_id, event_type="task.started", payload_json='{"ok": true}'))
            db.commit()

        # URL query token must not authenticate SSE
        assert client.get(f"/api/v1/investigations/{inv_id}/events?token={tok}").status_code == 401

        with client.stream("GET", f"/api/v1/investigations/{inv_id}/events", headers=headers) as resp:
            assert resp.status_code == 200
            lines = []
            for line in resp.iter_lines():
                lines.append(line)
                if "task.started" in line:
                    break
            assert any("task.started" in line for line in lines)
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def test_installer_env_defaults_pass_settings_validation(tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text(
        "\n".join([
            "APP_NAME=ARGUS",
            "ENVIRONMENT=development",
            f"SECRET_KEY={secrets.token_hex(32)}",
            "DATABASE_URL=sqlite:///./argus.db",
            "TRUSTED_HOSTS=127.0.0.1,localhost",
            "CORS_ORIGINS=http://127.0.0.1:8000,http://localhost:8000,http://127.0.0.1:5173,http://localhost:5173",
            "ARGUS_BOOTSTRAP_DEFAULT_ADMIN=true",
        ]),
        encoding="utf-8",
    )
    settings = Settings(_env_file=env_file)
    assert settings.environment == "development"
    assert "127.0.0.1" in settings.trusted_host_list
    assert "http://localhost:8000" in settings.cors_list
