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

    vals = {e["entity_type"]: e["value"] for e in res.entities}
    assert vals.get("person") == "Ada Lovelace"
    assert any(e["entity_type"] == "app" and "Google Play Games" in e["value"] for e in res.entities)
    assert any(e["entity_type"] == "social_profile" and "Google Calendar" in e["label"] for e in res.entities)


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

        r3 = client.post("/api/v1/dorks/search", headers=headers, json={"query": "site:acme.org", "limit": 5})
        assert r3.status_code == 200 and len(r3.json()["results"]) >= 1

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


def test_google_gaia_id_and_play_profile_apps_correlation(monkeypatch):
    gaia_num = "109876543210987654321"
    parsed = parse_universal_target(gaia_num)
    assert parsed["target_type"] == "gaia" and parsed["normalized"] == gaia_num

    monkeypatch.setattr(settings, "ghunt_oauth_token", "dummy-gaia-oauth")

    def fake_gaia_get(url: str, *args, **kwargs):
        if "people.googleapis.com" in url and ":searchContacts" in url:
            return 200, {}, json.dumps({
                "results": [{"person": {"resourceName": f"people/{gaia_num}", "names": [{"displayName": "Ada Google"}]}}]
            }).encode()
        if "games.googleapis.com/games/v1/players/me/applications/played" in url:
            return 200, {}, json.dumps({
                "items": [{"applicationId": "app-1", "displayName": "Roblox", "packageName": "com.roblox.client"}]
            }).encode()
        if "www.google.com/maps/contrib/" in url:
            return 200, {}, b'<html><head><meta property="og:title" content="Contributions by Ada LocalGuide"></head></html>'
        if "www.blogger.com/profile/" in url:
            return 200, {}, b"<html><h1>Ada Blogger</h1></html>"
        if "play.google.com/store/apps/dev" in url:
            return 200, {}, b'<a href="/store/apps/details?id=com.whatsapp">WhatsApp</a>'
        return 404, {}, b""

    monkeypatch.setattr(google_mod, "safe_http_get", fake_gaia_get)
    monkeypatch.setattr(apps_mod, "safe_http_get", lambda *a, **kw: (404, {}, b""))
    try:
        res = GoogleGaiaCollector().collect("ada@gmail.com")
    finally:
        monkeypatch.setattr(settings, "ghunt_oauth_token", "")

    ev_norm = res.evidence[0]["normalized"]
    assert ev_norm["gaia_id"] == gaia_num
    assert ev_norm["maps_contributor"]["name"] == "Ada LocalGuide"
    assert ev_norm["blogger_profile"]["name"] == "Ada Blogger"
    assert any(a["play_package"] == "com.whatsapp" for a in ev_norm.get("gaia_play_apps", []))
    assert any(a["play_package"] == "com.roblox.client" for a in ev_norm.get("play_games_played_apps", []))
    rel_types = {r["type"] for r in res.relationships}
    assert {"has_gaia_id", "maps_contributor_profile", "blogger_profile", "publishes_app", "plays_app"} <= rel_types
