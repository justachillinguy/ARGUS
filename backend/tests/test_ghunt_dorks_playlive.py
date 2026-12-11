"""Tests for GHunt-style Google OSINT, Live Play Store Search, GHDB Dorks & expanded Sherlock/Holehe checks."""
from __future__ import annotations

import json
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.collectors.apps_osint as apps_mod
import app.collectors.google_osint as google_mod
import app.collectors.email_osint as email_mod
import app.collectors.social as social_mod
import app.services.dorks as dorks_svc
from app.collectors.apps_osint import fetch_live_play_app, search_all_play_store
from app.collectors.dorks_osint import DorksOSINTCollector
from app.collectors.email_osint import EmailPlatformsCollector
from app.collectors.google_osint import (
    GoogleDrivePublicCollector, GoogleEcosystemCollector, GoogleGaiaCollector, GoogleSpiderDALCollector,
)
from app.collectors.registry import COLLECTORS
from app.collectors.social import UsernamePlatformsCollector
from app.core.config import settings
from app.core.database import Base, get_db
from app.main import app
from app.services.targets import parse_universal_target


def _setup_test_client():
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
    client = TestClient(app)
    client.post(
        "/api/v1/auth/register",
        json={"email": "dorktester@example.com", "password": "StrongPassword123!", "display_name": "Analyst"},
    )
    tok = client.post(
        "/api/v1/auth/login",
        json={"email": "dorktester@example.com", "password": "StrongPassword123!"},
    ).json()["access_token"]
    return client, {"Authorization": f"Bearer {tok}"}


def test_spiderdal_and_google_drive_collectors(monkeypatch):
    def fake_get(url: str, *args, **kwargs):
        if "/.well-known/assetlinks.json" in url:
            payload = [
                {
                    "relation": ["delegate_permission/common.handle_all_urls"],
                    "target": {
                        "namespace": "android_app",
                        "package_name": "com.example.mobileapp",
                        "sha256_cert_fingerprints": ["AA:BB:CC:11:22:33"],
                    },
                }
            ]
            return 200, {}, json.dumps(payload).encode()
        if "digitalassetlinks.googleapis.com" in url:
            payload = {
                "statements": [
                    {
                        "relation": "delegate_permission/common.handle_all_urls",
                        "target": {
                            "androidApp": {
                                "packageName": "com.example.tv",
                                "certificate": {"sha256Fingerprint": "DD:EE:FF:44:55:66"},
                            }
                        },
                    }
                ]
            }
            return 200, {}, json.dumps(payload).encode()
        return 404, {}, b""

    monkeypatch.setattr(google_mod, "safe_http_get", fake_get)
    dal_res = GoogleSpiderDALCollector().collect("example.com")
    pkg_names = {e["data"].get("play_package") for e in dal_res.entities if e["entity_type"] == "app"}
    assert "com.example.mobileapp" in pkg_names
    assert "com.example.tv" in pkg_names
    assert any(r["type"] == "verifies_android_app" for r in dal_res.relationships)

    def fake_drive_get(url: str, *args, **kwargs):
        return 200, {}, b"<html><head><title>Public Roadmap - Google Docs</title></head></html>"

    monkeypatch.setattr(google_mod, "safe_http_get", fake_drive_get)
    drv_res = GoogleDrivePublicCollector().collect("https://docs.google.com/document/d/1AbCdEfGhIjKlMnOpQrStUvWxYz/edit")
    assert drv_res.evidence[0]["normalized"]["publicly_accessible"] is True
    assert drv_res.evidence[0]["normalized"]["title"] == "Public Roadmap - Google Docs"


def test_google_ecosystem_calendar_and_oauth(monkeypatch):
    monkeypatch.setattr(settings, "ghunt_oauth_token", "dummy-user-token")

    def fake_get(url: str, *args, **kwargs):
        if "people.googleapis.com" in url:
            return 200, {}, json.dumps({
                "results": [{
                    "person": {
                        "resourceName": "people/10987654321",
                        "names": [{"displayName": "Ada Lovelace"}],
                        "photos": [{"url": "https://lh3.googleusercontent.com/a/example"}],
                    }
                }]
            }).encode()
        if "games.googleapis.com" in url:
            return 200, {}, json.dumps({
                "displayName": "AdaGamer42",
                "playerId": "g12345",
                "experienceInfo": {"currentLevel": {"level": 17}},
            }).encode()
        if "calendar.google.com" in url:
            return 200, {}, b"BEGIN:VCALENDAR\r\nSUMMARY:Work Schedule\r\nEND:VCALENDAR"
        return 404, {}, b""

    monkeypatch.setattr(google_mod, "safe_http_get", fake_get)
    try:
        res = GoogleEcosystemCollector().collect("ada@example.com")
    finally:
        monkeypatch.setattr(settings, "ghunt_oauth_token", "")

    assert not any(e["entity_type"] == "person" for e in res.entities)
    assert any(e["entity_type"] == "app" and "Google Play Games" in e["value"] for e in res.entities)
    assert any(e["entity_type"] == "social_profile" and "Google Calendar" in e["label"] for e in res.entities)
    assert any("owner binding" in warning for warning in res.warnings)


def test_live_play_store_search_and_catalog_merge(monkeypatch):
    def fake_apps_get(url: str, *args, **kwargs):
        if "details?id=com.custom.indieapp" in url:
            return 200, {}, (
                '<html><head>'
                '<meta property="og:title" content="Indie Scanner - Apps on Google Play">'
                '<meta property="og:description" content="Scan docs cleanly">'
                '<a href="mailto:support@indiescanner.org">Email</a>'
                '</head></html>'
            ).encode()
        if "play.google.com/store/search" in url:
            return 200, {}, b'<a href="/store/apps/details?id=com.custom.indieapp">App</a>'
        return 404, {}, b""

    monkeypatch.setattr(apps_mod, "safe_http_get", fake_apps_get)
    live = fetch_live_play_app("com.custom.indieapp")
    assert live is not None
    assert live["name"] == "Indie Scanner"
    assert live["developer_email"] == "support@indiescanner.org"

    items = search_all_play_store("indie", limit=10)
    assert any(i["play_package"] == "com.custom.indieapp" for i in items)


def test_ghdb_dorks_compiler_builder_collector_and_api(monkeypatch):
    compiled = dorks_svc.compile_dorks_for_target("acme.org", target_type="domain")
    assert len(compiled) >= 20
    assert any("site:acme.org" in d["compiled_query"] for d in compiled)
    assert any("drive.google.com" in d["compiled_query"] for d in compiled)

    custom = dorks_svc.build_custom_dork(
        site="github.com",
        intext="api_key",
        filetype="json",
        exact="acme.org",
        exclude="test example",
    )
    assert custom["compiled_query"] == 'site:github.com intext:api_key filetype:json "acme.org" -test -example'
    assert custom["google_url"].startswith("https://www.google.com/search?q=")

    def fake_ddg_get(url: str, *args, **kwargs):
        if "html.duckduckgo.com" in url:
            return 200, {}, (
                '<a class="result__a" href="https://duckduckgo.com/l/?uddg=https%3A%2F%2Fdocs.google.com%2Fdocument%2Fd%2F123">Public Doc</a>'
            ).encode()
        return 404, {}, b""

    monkeypatch.setattr(dorks_svc, "safe_http_get", fake_ddg_get)
    dork_res = DorksOSINTCollector().collect("acme.org")
    assert "dorks.osint_search" in COLLECTORS
    assert any(e["entity_type"] == "url" and "docs.google.com/document/d/123" in e["value"] for e in dork_res.entities)

    try:
        client, headers = _setup_test_client()
        r1 = client.get("/api/v1/dorks?target=acme.org&target_type=domain", headers=headers)
        assert r1.status_code == 200 and r1.json()["total"] >= 15

        r2 = client.post("/api/v1/dorks/build", headers=headers, json={"site": "acme.org", "filetype": "pdf"})
        assert r2.status_code == 200 and r2.json()["compiled_query"] == "site:acme.org filetype:pdf"

        monkeypatch.setattr("app.main.run_search_fabric", lambda query, providers, filters: {
            "query": query, "query_kind": "general", "plan": ["fixture"], "selected_providers": providers,
            "provider_outcomes": {"searxng": {"status": "completed", "count": 1}},
            "results": [{"title": "Public Doc", "url": "https://docs.google.com/document/d/123",
                         "canonical_url": "https://docs.google.com/document/d/123", "description": "Fixture",
                         "provider": "searxng", "providers": ["searxng"], "engine": "fixture", "engines": ["fixture"],
                         "query": query, "search_position": 1, "published_at": None, "relevance": 0.9,
                         "domain": "docs.google.com", "language": "en", "retrieved_at": "2026-12-07T00:00:00Z",
                         "verification_status": "search_index_reference", "indexed_by_providers": ["searxng"],
                         "independent_sources": 1, "metadata": {}}],
            "result_count": 1, "verification_status": "search_index_reference", "limitations": [],
            "paid_spend_estimate_usd": 0.0, "paid_provider_fallback": False, "execution_mode": "fixture",
        })
        r3 = client.post("/api/v1/dorks/search", headers=headers,
                         json={"query": "site:acme.org", "limit": 5, "confirm_external_search": True})
        assert r3.status_code == 200 and len(r3.json()["results"]) == 1

        # Verify live Play Store API route (monkeypatching apps_mod)
        monkeypatch.setattr(apps_mod, "safe_http_get", lambda *a, **kw: (404, {}, b""))
        r4 = client.get("/api/v1/apps/play-live?q=whatsapp&limit=5", headers=headers)
        assert r4.status_code == 200 and r4.json()["catalog_size"] >= 25000
    finally:
        app.dependency_overrides.clear()


def test_expanded_sherlock_and_holehe_modules(monkeypatch):
    def fake_social_get(url: str, *args, **kwargs):
        if "gitea.com" in url:
            return 200, {}, b"<html><title>alice - gitea</title></html>"
        return 404, {}, b""

    monkeypatch.setattr(social_mod, "safe_http_get", fake_social_get)
    u_res = UsernamePlatformsCollector().collect("alice")
    checks = u_res.evidence[0]["normalized"]["checked_count"]
    assert checks >= 100
    assert any(e["entity_type"] == "social_profile" and "Gitea" in e["label"] for e in u_res.entities)
    assert hasattr(EmailPlatformsCollector, "collect")
    assert "google.assetlinks" in COLLECTORS and "google.drive" in COLLECTORS and "dorks.osint_search" in COLLECTORS and "google.gaia" in COLLECTORS


def test_google_gaia_does_not_conflate_identifier_namespaces_or_query_private_data(monkeypatch):
    gaia_num = "109876543210987654321"
    parsed = parse_universal_target(gaia_num)
    assert parsed["target_type"] == "gaia" and parsed["normalized"] == gaia_num

    monkeypatch.setattr(settings, "ghunt_oauth_token", "dummy-gaia-oauth")

    def unexpected_private_request(*args, **kwargs):
        raise AssertionError("Private Google endpoints must not be queried without target-owner scope")

    monkeypatch.setattr(google_mod, "safe_http_get", unexpected_private_request)
    try:
        result = GoogleGaiaCollector().collect(gaia_num)
        email_result = GoogleGaiaCollector().collect("ada@gmail.com")
    finally:
        monkeypatch.setattr(settings, "ghunt_oauth_token", "")

    gaia_report = result.evidence[0]["normalized"]
    assert gaia_report["gaia_validation"] == "numeric_shape_only_unverified_namespace"
    assert gaia_report["private_data_accessed"] is False
    assert gaia_report["gaia_id_verified"] is False
    assert gaia_report["gaia_alone_can_retrieve_all_requested_fields"] is False
    assert len(gaia_report["requested_fields"]) == 10
    assert {field["id"] for field in gaia_report["requested_fields"]} >= {
        "gaia_from_email", "profile_photos", "last_profile_edit", "account_user_types",
        "google_chat_extended_data", "google_plus_extended_data", "play_games_profile",
        "maps_review_statistics", "public_calendar_events", "json_export",
    }
    assert any("distinct namespaces" in warning for warning in result.warnings)
    assert not result.relationships
    assert not any(entity["entity_type"] in {"social_profile", "app", "person"} for entity in result.entities)
    assert any("owner-bound authorization" in warning for warning in email_result.warnings)
    assert email_result.evidence[0]["normalized"]["gaia_id"] == ""
    assert email_result.evidence[0]["normalized"]["private_data_accessed"] is False


def test_google_ecosystem_does_not_attach_operator_oauth_data_to_target(monkeypatch):
    monkeypatch.setattr(settings, "ghunt_oauth_token", "operator-token")

    def fake_public_get(url: str, *args, **kwargs):
        if "youtube.com/@alice" in url:
            return 404, {}, b""
        if "play.google.com/store/search" in url:
            return 404, {}, b""
        return 404, {}, b""

    monkeypatch.setattr(google_mod, "safe_http_get", fake_public_get)
    try:
        result = GoogleEcosystemCollector().collect("alice@gmail.com")
    finally:
        monkeypatch.setattr(settings, "ghunt_oauth_token", "")

    assert any("owner binding" in warning for warning in result.warnings)
    assert not any(rel["type"] in {"plays_app", "has_gaia_id", "google_profile_name"} for rel in result.relationships)


def test_google_oauth_module_status_is_honest_when_token_is_present(monkeypatch):
    monkeypatch.setattr(settings, "google_play_oauth_token", "operator-token")
    client, headers = _setup_test_client()
    try:
        response = client.get("/api/v1/modules", headers=headers)
    finally:
        client.close()
        app.dependency_overrides.clear()
        monkeypatch.setattr(settings, "google_play_oauth_token", "")
    assert response.status_code == 200
    payload = response.json()
    integration = next(item for item in payload["provider_integrations"] if item["id"] == "google_play_games")
    assert integration["configured"] is True
    assert integration["status"] == "configured_but_not_used"
    assert integration["runtime_health"] == "not_checked"
    assert integration["health_checked_at"] is None
    assert "informational only" in integration["scope"]
    assert payload["modules"]
    assert all(module["runtime_health"] == "not_checked" for module in payload["modules"])
    disabled = [module for module in payload["modules"] if module["status"] == "unavailable"]
    assert [module["id"] for module in disabled] == ["email.breaches"]
    assert disabled[0]["supported_operations"] == []
    assert "account-owner verification" in disabled[0]["execution_disabled_reason"]
    assert all(
        module["supported_operations"] == ["collect"] for module in payload["modules"]
        if module["status"] == "implemented_not_health_checked"
    )
    assert all("recent_run_summary" in module for module in payload["modules"])
