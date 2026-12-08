import io
import json
from PIL import Image
from PIL.TiffImagePlugin import IFDRational
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from app.core.database import Base, get_db
from app.core.config import Settings, settings
from app.main import app
from app.collectors import domain as domain_mod
from app.collectors import email_osint as email_mod
from app.collectors import image_osint as image_mod
from app.collectors import network as network_mod
from app.collectors import social as social_mod
from app.collectors.registry import collectors_for
from app.services.targets import UPLOADS_DIR, normalize_target


def test_active_tcp_checks_are_opt_in_and_disabled_by_default(monkeypatch):
    assert Settings(_env_file=None).enable_active_port_checks is False
    monkeypatch.setattr(settings, "enable_active_port_checks", False)
    monkeypatch.setattr(network_mod, "_probe_tcp_port", lambda *_args: pytest.fail("disabled port checks must not open sockets"))
    result = network_mod.IPOpenPortsCollector().collect("8.8.8.8")
    assert not result.entities and not result.relationships and not result.evidence
    assert any("disabled by server configuration" in warning for warning in result.warnings)


def test_new_target_types_validation():
    assert normalize_target("username", "@Octo_Cat-1") == "Octo_Cat-1"
    with pytest.raises(ValueError):
        normalize_target("username", "bad/user")
    with pytest.raises(ValueError):
        normalize_target("username", "a")
    assert normalize_target("image", "https://example.com/photo.jpg") == "https://example.com/photo.jpg"
    with pytest.raises(ValueError):
        normalize_target("image", "http://127.0.0.1/secret.png")
    with pytest.raises(ValueError):
        normalize_target("image", "upload://nonexistent00000000000000000000.png")


def test_collector_registry_coverage():
    assert {c.module_id for c in collectors_for("ip")} >= {"network.rdap", "ip.geolocation", "ip.internetdb", "ip.ports"}
    assert {c.module_id for c in collectors_for("email")} >= {"email.dns", "email.breaches", "email.platforms"}
    assert {c.module_id for c in collectors_for("username")} >= {"username.platforms", "username.connections"}
    assert {c.module_id for c in collectors_for("image")} >= {"image.metadata"}
    assert {c.module_id for c in collectors_for("domain")} >= {"web.social"}


def test_ip_geolocation_and_internetdb(monkeypatch):
    def fake_get(url, headers=None, max_redirects=0, max_bytes=None):
        if "ip-api.com" in url:
            payload = {
                "status": "success",
                "country": "Australia",
                "countryCode": "AU",
                "regionName": "Queensland",
                "city": "South Brisbane",
                "lat": -27.4766,
                "lon": 153.0166,
                "timezone": "Australia/Brisbane",
                "isp": "Cloudflare, Inc",
                "org": "Cloudflare, Inc",
                "as": "AS13335 Cloudflare, Inc.",
                "asname": "CLOUDFLARENET",
            }
            return 200, {}, json.dumps(payload).encode()
        if "internetdb.shodan.io" in url:
            payload = {
                "ports": [80, 443],
                "cpes": ["cpe:/a:cloudflare:cloudflare"],
                "hostnames": ["one.one.one.one"],
                "vulns": ["CVE-2024-0001"],
                "tags": ["cdn"],
            }
            return 200, {}, json.dumps(payload).encode()
        raise AssertionError(f"Unexpected URL: {url}")

    monkeypatch.setattr(network_mod, "safe_http_get", fake_get)
    geo_res = network_mod.IPGeolocationCollector().collect("1.1.1.1")
    types = {e["entity_type"]: e["value"] for e in geo_res.entities}
    assert "South Brisbane, Queensland, Australia" in types.values()
    assert "AS13335 Cloudflare, Inc." in types.values()

    idb_res = network_mod.IPInternetDBCollector().collect("1.1.1.1")
    idb_values = {(e["entity_type"], e["value"]) for e in idb_res.entities}
    assert ("port", "443/tcp") in idb_values
    assert ("vulnerability", "CVE-2024-0001") in idb_values
    assert ("domain", "one.one.one.one") in idb_values


def test_ip_open_ports_rejects_private():
    with pytest.raises(ValueError, match="non-global"):
        network_mod.IPOpenPortsCollector().collect("192.168.1.1")


def test_email_breaches_and_platforms(monkeypatch):
    def fake_get(url, headers=None, max_redirects=0, max_bytes=None):
        if "breach-analytics" in url:
            return 200, {}, json.dumps({
                "ExposedBreaches": {"breaches_details": [{"breach": "ExampleBreach", "xposed_date": "2023", "xposed_data": "Email addresses; Passwords", "domain": "example.com"}]}
            }).encode()
        if "hudsonrock" in url:
            return 200, {}, json.dumps({"stealers": []}).encode()
        if "gravatar.com" in url:
            return 200, {}, json.dumps({
                "entry": [{"displayName": "Jane Doe", "profileUrl": "https://gravatar.com/jane", "thumbnailUrl": "https://gravatar.com/avatar/1.png", "accounts": [{"shortname": "github", "url": "https://github.com/janedoe", "username": "janedoe"}]}]
            }).encode()
        if "api.github.com" in url:
            return 200, {}, json.dumps({"items": [{"login": "janedoe", "html_url": "https://github.com/janedoe", "avatar_url": "https://avatars.githubusercontent.com/u/1"}]}).encode()
        if "spotify.com" in url:
            return 200, {}, json.dumps({"status": 20, "errors": {"email": "That email is already registered"}}).encode()
        if "chess.com" in url:
            return 226, {}, json.dumps({"isEmailAvailable": False}).encode()
        if "duolingo.com" in url:
            return 200, {}, json.dumps({"users": []}).encode()
        return 404, {}, b""

    monkeypatch.setattr(email_mod, "safe_http_get", fake_get)
    breach_res = email_mod.EmailBreachCollector().collect("jane@example.com")
    assert any(e["entity_type"] == "breach" and e["value"] == "ExampleBreach" for e in breach_res.entities)

    plat_res = email_mod.EmailPlatformsCollector().collect("jane@example.com")
    vals = {(e["entity_type"], e["value"]) for e in plat_res.entities}
    assert ("username", "jane") in vals
    assert ("social_profile", "https://github.com/janedoe") in vals
    assert ("social_profile", "https://www.spotify.com/") in vals


def test_email_provider_domain_is_not_misreported_as_a_registered_mailbox(monkeypatch):
    def fake_get(url, headers=None, max_redirects=0, max_bytes=None):
        if "dns.google" in url:
            return 200, {}, json.dumps({"Answer": [{"data": "10 aspmx.l.google.com."}]}).encode()
        return 404, {}, b""
    monkeypatch.setattr(email_mod, "safe_http_get", fake_get)
    result = email_mod.EmailPlatformsCollector().collect("researcher@custom.example")
    report = result.evidence[0]["normalized"]
    workspace = next(item for item in report["platforms"] if item["platform"] == "Google Workspace")
    assert workspace["registered"] is None
    assert workspace["matched_by"] == "email_domain"
    assert "do not verify" in workspace["account_note"]
    assert not any(rel["target"] == "Google Workspace" and rel["type"] == "registered_on" for rel in result.relationships)


def test_email_breach_collector_keeps_password_exposure_as_boolean_only(monkeypatch):
    monkeypatch.setattr(settings, "hibp_api_key", "")
    secret_detail = "provider supplied credential fragment"
    def fake_get(url, headers=None, max_redirects=0, max_bytes=None):
        if "breach-analytics" in url:
            return 200, {}, json.dumps({"ExposedBreaches": {"breaches_details": [{
                "breach": "Example", "xposed_date": "2025-01-01", "xposed_data": "Emails;Passwords",
                "password_risk": "plaintext", "details": secret_detail,
            }]}}).encode()
        if "hudsonrock" in url:
            return 404, {}, b""
        return 404, {}, b""
    monkeypatch.setattr(email_mod, "safe_http_get", fake_get)
    result = email_mod.EmailBreachCollector().collect("researcher@example.com")
    item = result.evidence[0]["normalized"]["breaches"][0]
    assert item["password_data_implicated"] is True
    assert "password_risk" not in item
    assert secret_detail not in json.dumps(result.evidence)
    assert any("Password data was implicated" in action for action in item["remediation"]["immediate_actions"])


def test_email_breach_collector_never_persists_infostealer_credentials(monkeypatch):
    monkeypatch.setattr(settings, "hibp_api_key", "")
    secret = "simulated-cleartext-password-do-not-store"
    def fake_get(url, headers=None, max_redirects=0, max_bytes=None):
        if "breach-analytics" in url:
            return 404, {}, b""
        if "hudsonrock" in url:
            return 200, {}, json.dumps({"stealers": [{
                "date_compromised": "2026-01-01", "stealer_family": "ExampleStealer",
                "operating_system": "Android", "computer_name": "private-host",
                "malware_path": "/private/path", "ip": "203.0.113.9",
                "top_logins": ["service.example", secret], "password": secret,
            }]}).encode()
        return 404, {}, b""
    monkeypatch.setattr(email_mod, "safe_http_get", fake_get)
    result = email_mod.EmailBreachCollector().collect("researcher@example.com")
    evidence_text = json.dumps(result.evidence, ensure_ascii=False)
    assert secret not in evidence_text
    assert "private-host" not in evidence_text
    assert "/private/path" not in evidence_text
    assert "203.0.113.9" not in evidence_text
    assert result.evidence[0]["normalized"]["infostealer_hits"] == 1
    item = result.evidence[0]["normalized"]["breaches"][0]
    assert item["name"] == "Infostealer exposure #1"
    assert item["data_classes"] == ["infostealer_telemetry"]


def test_username_platforms_and_connections(monkeypatch):
    def fake_get(url, headers=None, max_redirects=0, max_bytes=None):
        if "api.github.com/users/octocat/orgs" in url:
            return 200, {}, json.dumps([{"login": "github"}]).encode()
        if "api.github.com/users/octocat" in url:
            return 200, {}, json.dumps({
                "login": "octocat",
                "name": "The Octocat",
                "twitter_username": "octocat_x",
                "blog": "https://github.blog",
                "company": "@github",
                "location": "San Francisco",
                "avatar_url": "https://avatars.githubusercontent.com/u/583231",
            }).encode()
        if "keybase.io" in url:
            return 200, {}, json.dumps({
                "status": {"code": 0},
                "them": {
                    "id": "kb1",
                    "profile": {"full_name": "Octo"},
                    "proofs_summary": {"all": [{"proof_type": "twitter", "nametag": "octocat_x", "service_url": "https://twitter.com/octocat_x"}]},
                },
            }).encode()
        return 404, {}, b""

    monkeypatch.setattr(social_mod, "safe_http_get", fake_get)
    p_res = social_mod.UsernamePlatformsCollector().collect("octocat")
    assert any(e["entity_type"] == "social_profile" and e["value"] == "https://github.com/octocat" for e in p_res.entities)

    c_res = social_mod.UsernameConnectionsCollector().collect("octocat")
    vals = {(e["entity_type"], e["value"]) for e in c_res.entities}
    assert ("social_profile", "https://x.com/octocat_x") in vals
    assert ("domain", "github.blog") in vals
    assert ("organization", "github") in vals


def test_web_social_collector(monkeypatch):
    html = b"""
    <html><head>
      <meta property="og:image" content="https://example.com/og.png">
    </head><body>
      <a href="https://github.com/exampleorg">GH</a>
      <a href="mailto:osint@example.com">Contact</a>
    </body></html>
    """
    monkeypatch.setattr(domain_mod, "safe_http_get", lambda url, headers=None, max_redirects=0: (200, {"x-argus-final-url": url}, html))
    res = domain_mod.WebSocialCollector().collect("example.com")
    vals = {(e["entity_type"], e["value"]) for e in res.entities}
    assert ("social_profile", "https://github.com/exampleorg") in vals
    assert ("email", "osint@example.com") in vals
    assert ("image", "https://example.com/og.png") in vals


def test_image_upload_exif_gps_and_media_serving():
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
    uploaded_filename = None
    try:
        # Build a valid JPEG with EXIF Make/Model & GPSInfo in memory
        img = Image.new("RGB", (32, 24), color=(20, 120, 220))
        exif = img.getexif()
        exif[0x010F] = "ArgusCam"  # Make
        exif[0x0110] = "ModelX"    # Model
        exif[0x8825] = {           # GPSInfo
            1: "N",
            2: (IFDRational(38, 1), IFDRational(43, 1), IFDRational(0, 1)),
            3: "W",
            4: (IFDRational(9, 1), IFDRational(8, 1), IFDRational(0, 1)),
        }
        buf = io.BytesIO()
        img.save(buf, format="JPEG", exif=exif)
        buf.seek(0)

        with TestClient(app) as client:
            reg = client.post("/api/v1/auth/register", json={
                "email": "admin@example.com", "password": "CorrectHorse2026", "display_name": "Admin"
            })
            token = reg.json()["access_token"]
            headers = {"Authorization": f"Bearer {token}"}

            up = client.post("/api/v1/investigations/upload-image", headers=headers, files={"file": ("test.jpg", buf.getvalue(), "image/jpeg")})
            assert up.status_code == 201
            target = up.json()["target"]
            uploaded_filename = up.json()["filename"]
            assert target.startswith("upload://")

            media_resp = client.get(f"/api/v1/media/{uploaded_filename}", headers=headers)
            assert media_resp.status_code == 200
            assert "token=" not in str(media_resp.request.url)
            assert client.get(f"/api/v1/media/{uploaded_filename}?token={token}").status_code == 401
            assert client.get(f"/api/v1/media/{uploaded_filename}").status_code == 401

            from app.core.security import create_access_token
            from app.models import User
            with TestingSession() as db:
                other_user = User(email="other@example.com", password_hash="unused")
                db.add(other_user)
                db.commit()
                other_headers = {"Authorization": f"Bearer {create_access_token(other_user.id, other_user.auth_token_version)}"}
            assert client.get(f"/api/v1/media/{uploaded_filename}", headers=other_headers).status_code == 404

            with TestingSession() as db:
                owner = db.query(User).filter_by(email="admin@example.com").one()
                owner.auth_token_version += 1
                db.commit()
            assert client.get(f"/api/v1/media/{uploaded_filename}", headers=headers).status_code == 401

            res = image_mod.ImageOSINTCollector().collect(target)
            vals = {(e["entity_type"], e["value"]) for e in res.entities}
            assert ("device", "ArgusCam ModelX") in vals
            assert any(kind == "location" and val.startswith("38.716667, -9.133333") for kind, val in vals)
            ev_data = res.evidence[0]["normalized"]
            assert len(ev_data["hashes"]["dhash"]) == 16
            assert ev_data["exif"]["Make"] == "ArgusCam"
    finally:
        app.dependency_overrides.clear()
        Base.metadata.drop_all(engine)
        engine.dispose()
        if uploaded_filename:
            (UPLOADS_DIR / uploaded_filename).unlink(missing_ok=True)


def test_cross_investigation_correlation_and_ai_summary():
    from app.models import Entity, Evidence, Investigation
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
            reg = client.post("/api/v1/auth/register", json={
                "email": "analyst@example.com", "password": "CorrectHorse2026", "display_name": "Analyst"
            })
            headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}
            inv1 = client.post("/api/v1/investigations", headers=headers, json={
                "title": "Domain scope", "target_type": "domain", "target": "example.com"
            }).json()["id"]
            inv2 = client.post("/api/v1/investigations", headers=headers, json={
                "title": "Username scope", "target_type": "username", "target": "octocat"
            }).json()["id"]

            with TestingSession() as db:
                db.add(Entity(investigation_id=inv1, entity_type="username", value="octocat", normalized_value="octocat", label="@octocat", data_json="{}", confidence=0.9))
                db.add(Entity(investigation_id=inv1, entity_type="breach", value="DemoLeak", normalized_value="demoleak", label="DemoLeak", data_json="{}", confidence=0.9))
                db.add(Entity(investigation_id=inv1, entity_type="ip", value="1.1.1.1", normalized_value="1.1.1.1", label="1.1.1.1", data_json="{}", confidence=0.95))
                db.add(Evidence(investigation_id=inv1, module_id="domain.dns", source_name="DNS", source_url="https://dns.google/", normalized_json='{"A":["1.1.1.1"]}', evidence_hash="a" * 64, confidence=0.99))
                db.commit()

            detail = client.get(f"/api/v1/investigations/{inv1}", headers=headers).json()
            ai_summary = detail["ai_summary"]
            assert "EXECUTIVE BRIEF" in ai_summary["summary_text"]
            assert any(m["value"] == "octocat" and m["investigation_id"] == inv2 for m in ai_summary["correlations"]["cross_investigation_matches"])
            assert any(r["category"] == "Breach Exposure" for r in ai_summary["correlations"]["risk_signals"])
            assert any(p["target"] == "1.1.1.1" and p["target_type"] == "ip" for p in ai_summary["correlations"]["recommended_pivots"])

            refreshed = client.post(f"/api/v1/investigations/{inv1}/summary", headers=headers)
            assert refreshed.status_code == 200
            qa = client.post(f"/api/v1/investigations/{inv1}/analyst", headers=headers, json={"question": "Correlate everything"})
            assert qa.status_code == 200
            assert "octocat" in qa.json()["answer"]

            graph_resp = client.get(f"/api/v1/investigations/{inv1}/graph", headers=headers)
            assert graph_resp.status_code == 200
            gdata = graph_resp.json()
            assert any(n["data"]["entityType"] == "cross_investigation" for n in gdata["nodes"])
            assert any(e["data"].get("cross_match") for e in gdata["edges"])
    finally:
        app.dependency_overrides.clear()
        Base.metadata.drop_all(engine)
        engine.dispose()


def test_web_footprint_mentions_and_commit_loose_dots(monkeypatch):
    from app.collectors import web_osint as web_mod

    def fake_web_get(url, headers=None, max_redirects=0, max_bytes=None):
        if url.endswith("/robots.txt"):
            return 200, {}, b"User-agent: *\nDisallow: /secret\nSitemap: https://sub.example.com/sitemap.xml\n"
        if url.endswith("/.well-known/security.txt"):
            return 200, {}, b"Contact: mailto:sec@example.com\nEncryption: https://example.com/pgp.asc\n"
        if url.endswith("/humans.txt"):
            return 200, {}, b"Author: Jane Doe\nTwitter: @janedoe\nContact: team@example.com\n"
        if "duckduckgo.com" in url:
            return 200, {}, b'<a class="result__a" href="https://github.com/janedoe">Jane GitHub</a>'
        if "commons.wikimedia.org" in url:
            return 200, {}, json.dumps({
                "query": {"pages": {"1": {"title": "File:Jane.jpg", "imageinfo": [{"url": "https://upload.wikimedia.org/jane.jpg", "width": 800, "height": 600, "mime": "image/jpeg"}]}}}
            }).encode()
        return 404, {}, b""

    monkeypatch.setattr(web_mod, "safe_http_get", fake_web_get)
    fp = web_mod.WebFootprintCollector().collect("example.com")
    fp_vals = {(e["entity_type"], e["value"]) for e in fp.entities}
    assert ("subdomain", "sub.example.com") in fp_vals
    assert ("email", "sec@example.com") in fp_vals
    assert ("social_profile", "https://x.com/janedoe") in fp_vals

    mentions = web_mod.PublicWebDiscoveryCollector().collect("janedoe")
    m_vals = {(e["entity_type"], e["value"]) for e in mentions.entities}
    assert ("social_profile", "https://github.com/janedoe") in m_vals
    assert ("image", "https://upload.wikimedia.org/jane.jpg") in m_vals

    def fake_social_get(url, headers=None, max_redirects=0, max_bytes=None):
        if "events/public" in url:
            return 200, {}, json.dumps([{"payload": {"commits": [{"author": {"name": "Jane Doe", "email": "jane.real@example.com"}}]}}]).encode()
        if "api.github.com/users/janedoe/orgs" in url:
            return 200, {}, b"[]"
        if "api.github.com/users/janedoe" in url:
            return 200, {}, json.dumps({"login": "janedoe", "name": "Jane Doe"}).encode()
        return 404, {}, b""

    monkeypatch.setattr(social_mod, "safe_http_get", fake_social_get)
    conn = social_mod.UsernameConnectionsCollector().collect("janedoe")
    c_vals = {(e["entity_type"], e["value"]) for e in conn.entities}
    assert ("person", "Jane Doe") in c_vals
    assert ("email", "jane.real@example.com") in c_vals
    assert ("username", "jane.doe") in c_vals


def test_phone_crypto_threat_and_autodetect(monkeypatch):
    from app.collectors import crypto_osint as crypto_mod
    from app.collectors import phone_osint as phone_mod
    from app.collectors import threat_intel as threat_mod
    from app.services.targets import detect_target_type

    assert detect_target_type("1.1.1.1")["target_type"] == "ip"
    assert detect_target_type("example.com")["target_type"] == "domain"
    assert detect_target_type("a@example.com")["target_type"] == "email"
    assert detect_target_type("@octocat")["target_type"] == "username"
    assert detect_target_type("+14155552671")["target_type"] == "phone"
    assert detect_target_type("1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa")["target_type"] == "crypto"
    assert detect_target_type("0xd8dA6BF26964aF9D7eEd9e03E53415D37aA96045")["target_type"] == "crypto"

    monkeypatch.setattr(phone_mod, "safe_http_get", lambda url, headers=None, max_redirects=0: (200, {}, b'<a class="result__a" href="https://example.org/contact">Contact Page</a>'))
    ph = phone_mod.PhoneIntelCollector().collect("+14155552671")
    ph_vals = {(e["entity_type"], e["value"]) for e in ph.entities}
    assert ("domain", "example.org") in ph_vals
    assert any(k == "numbering_region" for k, _ in ph_vals)
    phone_summary = ph.evidence[0]["normalized"]
    assert phone_summary["numbering_region_is_subscriber_location"] is False
    assert phone_summary["current_carrier_verified"] is False

    def fake_crypto_get(url, headers=None, max_redirects=0, max_bytes=None):
        if "/txs" in url:
            return 200, {}, json.dumps([{"vin": [{"prevout": {"scriptpubkey_address": "1CounterpartyAddress000000000000000"}}], "vout": []}]).encode()
        if "mempool.space" in url:
            return 200, {}, json.dumps({"chain_stats": {"funded_txo_sum": 100000000, "spent_txo_sum": 0, "tx_count": 2}}).encode()
        return 404, {}, b""

    monkeypatch.setattr(crypto_mod, "safe_http_get", fake_crypto_get)
    cr = crypto_mod.CryptoBlockchainCollector().collect("1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa")
    cr_vals = {(e["entity_type"], e["value"]) for e in cr.entities}
    assert ("crypto", "1CounterpartyAddress000000000000000") in cr_vals

    def fake_threat_get(url, headers=None, max_redirects=0, max_bytes=None):
        if "otx.alienvault.com" in url:
            return 200, {}, json.dumps({"pulse_info": {"count": 1, "pulses": [{"name": "Suspicious Scanner Pulse", "tags": ["scanner"]}]}}).encode()
        if "abuse-contact-finder" in url:
            return 200, {}, json.dumps({"data": {"abuse_contacts": ["abuse@example.net"]}}).encode()
        if "feodotracker" in url:
            return 200, {}, json.dumps([{"ip_address": "1.1.1.1", "malware": "QakBot"}]).encode()
        if "torbulkexitlist" in url:
            return 200, {}, b"1.1.1.1\n"
        return 404, {}, b""

    monkeypatch.setattr(threat_mod, "safe_http_get", fake_threat_get)
    th = threat_mod.ThreatIntelCollector().collect("1.1.1.1")
    th_vals = {(e["entity_type"], e["value"]) for e in th.entities}
    assert ("threat_indicator", "Suspicious Scanner Pulse") in th_vals
    assert ("threat_indicator", "FeodoTracker: QakBot") in th_vals
    assert ("threat_indicator", "Tor Exit Node") in th_vals
    assert ("email", "abuse@example.net") in th_vals


def test_app_store_and_dynamic_breach_app_correlation(monkeypatch):
    from app.collectors import apps_osint as apps_mod
    from app.models import Entity, Investigation
    from app.services import enrichment as enrich_mod
    from app.services.analysis import build_app_matrix

    def fake_app_get(url, headers=None, max_redirects=0, max_bytes=None):
        if "itunes.apple.com" in url:
            return 200, {}, json.dumps({
                "results": [{
                    "trackName": "Spotify: Music and Podcasts",
                    "bundleId": "com.spotify.client",
                    "sellerName": "Spotify AB",
                    "primaryGenreName": "Music",
                    "artworkUrl100": "https://is1-ssl.mzstatic.com/spotify.png",
                    "trackViewUrl": "https://apps.apple.com/app/spotify",
                    "sellerUrl": "https://spotify.com",
                }]
            }).encode()
        if "play.google.com" in url:
            return 200, {}, b'<a href="/store/apps/details?id=com.spotify.music">Spotify</a>'
        return 404, {}, b""

    monkeypatch.setattr(apps_mod, "safe_http_get", fake_app_get)
    app_res = apps_mod.AppStoreCollector().collect("spotify.com")
    assert any(e["entity_type"] == "app" and "Spotify" in e["value"] for e in app_res.entities)
    assert any(e["entity_type"] == "image" and e["value"] == "https://is1-ssl.mzstatic.com/spotify.png" for e in app_res.entities)
    assert any(r["type"] == "has_official_app" for r in app_res.relationships)

    candidate_res = apps_mod.AppStoreCollector().collect("spotify.org")
    candidate = next(e for e in candidate_res.entities if e["entity_type"] == "app" and "Spotify" in e["value"])
    assert candidate["data"]["target_association_verified"] is False
    assert candidate["confidence"] == 0.35
    assert any(r["type"] == "returned_by_public_store_search" for r in candidate_res.relationships)

    # Test dynamic breach->app enrichment & unified app_matrix
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    try:
        with TestingSession() as db:
            inv = Investigation(public_id="dyn-1", owner_id=1, title="Email Dynamic", target_type="email", target="jane@example.com", status="completed")
            db.add(inv)
            db.commit()
            db.refresh(inv)
            db.add(Entity(investigation_id=inv.id, entity_type="email", value="jane@example.com", normalized_value="jane@example.com", label="jane@example.com", data_json="{}", confidence=1.0))
            db.add(Entity(investigation_id=inv.id, entity_type="breach", value="Spotify", normalized_value="spotify", label="Spotify (2020)", data_json='{"date":"2020","data_classes":["Email addresses","Passwords"]}', confidence=0.9))
            db.add(Entity(investigation_id=inv.id, entity_type="social_profile", value="https://www.spotify.com/", normalized_value="https://www.spotify.com/", label="Spotify", data_json='{"platform":"Spotify","handle":"janedoe"}', confidence=0.92))
            db.commit()

            enrich_mod.run_dynamic_enrichment(db, inv)
            all_ents = db.query(Entity).filter_by(investigation_id=inv.id).all()
            assert any(e.entity_type == "app" and "Spotify" in e.value for e in all_ents)

            ent_dicts = [{"type": e.entity_type, "value": e.value, "label": e.label, "data": json.loads(e.data_json or "{}")} for e in all_ents]
            matrix = build_app_matrix(ent_dicts, [])
            spotify_rows = [r for r in matrix if r["service"] == "Spotify"]
            assert len(spotify_rows) == 1
            assert spotify_rows[0]["registered"] is True
            assert spotify_rows[0]["breached"] is True
            assert spotify_rows[0]["play_url"].endswith("com.spotify.music")
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()


def test_name_social_search_memorylol_and_play_import(monkeypatch):
    from app.collectors import apps_osint as apps_mod
    from app.collectors import name_osint as name_mod
    from app.models import Entity
    from app.services.targets import detect_target_type

    assert detect_target_type("Linus Torvalds") == {"target_type": "name", "normalized": "Linus Torvalds"}

    def fake_name_get(url, headers=None, max_redirects=0, max_bytes=None):
        if "api.github.com/search/users" in url:
            return 200, {}, json.dumps({"items": [{"login": "torvalds", "html_url": "https://github.com/torvalds", "avatar_url": "https://avatars.githubusercontent.com/u/1024025"}]}).encode()
        if "en.wikipedia.org" in url:
            return 200, {}, json.dumps({"query": {"search": [{"title": "Linus Torvalds", "snippet": "Creator of Linux"}]}}).encode()
        if "duckduckgo.com" in url:
            return 200, {}, b'<a class="result__a" href="https://www.instagram.com/linustorvalds/">Linus IG</a>'
        return 404, {}, b""

    monkeypatch.setattr(name_mod, "safe_http_get", fake_name_get)
    n_res = name_mod.NameIdentityCollector().collect("Linus Torvalds")
    assert any(e["entity_type"] == "username" and e["value"] == "linustorvalds" for e in n_res.entities)
    assert any(e["entity_type"] == "social_profile" and e["value"] == "https://github.com/torvalds" for e in n_res.entities)

    s_res = name_mod.SocialSearchCollector().collect("linustorvalds")
    assert any(e["entity_type"] == "social_profile" and "instagram.com/linustorvalds" in e["value"] for e in s_res.entities)

    # Test Memory.lol Twitter handle history
    monkeypatch.setattr(social_mod, "safe_http_get", lambda url, headers=None, max_redirects=0, max_bytes=None: (
        (200, {}, json.dumps({"accounts": [{"id": 12, "screen_names": {"jack": ["2011-09-28", "2026-07-15"]}}]}).encode())
        if "memory.lol" in url else (404, {}, b"")
    ))
    c_res = social_mod.UsernameConnectionsCollector().collect("jack")
    assert any(e["entity_type"] == "social_profile" and e["value"] == "https://x.com/jack" for e in c_res.entities)

    # Test Google Play Library JSON import endpoint + breach correlation
    monkeypatch.setattr(apps_mod, "safe_http_get", lambda url, headers=None, max_redirects=0, max_bytes=None: (
        (200, {}, json.dumps({"results": [{"trackName": "Canva", "bundleId": "com.canva.canvaeditor", "sellerName": "Canva Pty Ltd", "primaryGenreName": "Design", "artworkUrl100": "https://is1.mzstatic.com/canva.png", "trackViewUrl": "https://apps.apple.com/canva"}]}).encode())
        if "itunes.apple.com" in url else (404, {}, b"")
    ))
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
            reg = client.post("/api/v1/auth/register", json={"email": "a@example.com", "password": "CorrectHorse2026", "display_name": "Analyst"})
            headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}
            inv_id = client.post("/api/v1/investigations", headers=headers, json={
                "title": "Play test", "target_type": "email", "target": "user@example.com", "authorization_confirmed": True
            }).json()["id"]
            with TestingSession() as db:
                db.add(Entity(investigation_id=inv_id, entity_type="breach", value="Canva", normalized_value="canva", label="Canva", data_json='{"date":"2019"}', confidence=0.9))
                db.commit()

            imp = client.post(f"/api/v1/investigations/{inv_id}/import-play-apps", headers=headers, json={"raw_text": '[{"doc": {"title": "Canva"}}]'})
            assert imp.status_code == 200
            assert imp.json()["imported_count"] == 1
            matrix = imp.json()["ai_summary"]["correlations"]["app_matrix"]
            canva_row = next(r for r in matrix if r["service"] == "Canva")
            assert canva_row["registered"] is True and canva_row["breached"] is True
    finally:
        app.dependency_overrides.clear()
        Base.metadata.drop_all(engine)
        engine.dispose()
