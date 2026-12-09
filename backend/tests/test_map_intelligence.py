"""Comprehensive tests for ARGUS Map Intelligence extraction, scoring, clustering, and API."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import json
import uuid

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base, get_db
from app.main import app
from app.models import Entity, Evidence, Investigation, User
import app.services.map_intelligence as map_svc
from app.services.map_intelligence import (
    build_investigation_map_intelligence,
    geocode_unresolved_investigation_locations,
)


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


def _make_user_and_inv(db, email: str = "geo@example.com", target: str = "acme.example") -> tuple[User, Investigation, Entity]:
    user = User(email=email, password_hash="x", display_name="Analyst", role="admin")
    db.add(user)
    db.flush()
    inv = Investigation(
        public_id=uuid.uuid4().hex,
        owner_id=user.id,
        title=f"Map Case {target}",
        target=target,
        target_type="organization",
        status="completed",
    )
    db.add(inv)
    db.flush()
    primary = Entity(
        investigation_id=inv.id,
        entity_type="organization",
        value=target,
        normalized_value=target.lower(),
        label=target,
        is_primary_target=True,
        confidence=1.0,
    )
    db.add(primary)
    db.flush()
    return user, inv, primary


def _add_ev(db, inv_id: int, entity_id: int | None, module_id: str, source_name: str, source_url: str, payload: dict, *,
            confidence: float = 0.85, reliability: float = 0.85, verification_status: str = "third_party_reported",
            collected_at: datetime | None = None, freshness: str = "fresh") -> Evidence:
    raw = json.dumps(payload, sort_keys=True)
    digest = hashlib.sha256((module_id + source_url + raw + uuid.uuid4().hex).encode()).hexdigest()
    ev = Evidence(
        investigation_id=inv_id,
        entity_id=entity_id,
        module_id=module_id,
        source_name=source_name,
        source_url=source_url,
        normalized_json=raw,
        evidence_hash=digest,
        confidence=confidence,
        source_reliability=reliability,
        verification_status=verification_status,
        collected_at=collected_at or datetime.now(timezone.utc),
        freshness_status=freshness,
    )
    db.add(ev)
    db.flush()
    return ev


def test_three_independent_sources_increase_support_score():
    _, Session = _setup_test_db()
    try:
        with Session() as db:
            _, inv_one, ent_one = _make_user_and_inv(db, "one@example.com", "SingleSourceOrg")
            _add_ev(db, inv_one.id, ent_one.id, "github.deep", "GitHub", "https://github.com/org",
                    {"profile": {"location": "Porto, Portugal"}}, reliability=0.82)
            db.commit()
            res_one = build_investigation_map_intelligence(db, inv_one)

            _, inv_three, ent_three = _make_user_and_inv(db, "three@example.com", "MultiSourceOrg")
            _add_ev(db, inv_three.id, ent_three.id, "github.deep", "GitHub", "https://github.com/org",
                    {"profile": {"location": "Porto, Portugal"}}, reliability=0.82)
            _add_ev(db, inv_three.id, ent_three.id, "org.public_profile", "Companies Registry", "https://registry.pt/acme",
                    {"city": "Porto", "country": "Portugal", "registered_address": "Rua da Boavista 10, Porto", "lat": 41.1579, "lon": -8.6291},
                    reliability=0.95, verification_status="verified_record")
            _add_ev(db, inv_three.id, ent_three.id, "domain.tls", "Live TLS", "https://acme.pt/",
                    {"subject": [["countryName=Portugal", "localityName=Porto"]]}, reliability=0.92, verification_status="verified_record")
            db.commit()
            res_three = build_investigation_map_intelligence(db, inv_three)

            score_one = res_one["areas"][0]["support_score"]
            score_three = res_three["areas"][0]["support_score"]
            assert res_three["areas"][0]["independent_source_count"] == 3
            assert score_three > score_one
            assert score_three >= 80
            assert res_three["areas"][0]["confidence_level"] == "very_strong"
    finally:
        app.dependency_overrides.clear()


def test_fifty_duplicate_findings_from_one_provider_do_not_inflate_score():
    _, Session = _setup_test_db()
    try:
        with Session() as db:
            _, inv_single, ent_single = _make_user_and_inv(db, "dup1@example.com", "DupOne")
            _add_ev(db, inv_single.id, ent_single.id, "web.mentions", "DuckDuckGo Search", "https://duckduckgo.com/?q=1",
                    {"city": "Porto", "country": "Portugal", "lat": 41.1579, "lon": -8.6291}, reliability=0.65)

            _, inv_fifty, ent_fifty = _make_user_and_inv(db, "dup50@example.com", "DupFifty")
            for idx in range(50):
                _add_ev(db, inv_fifty.id, ent_fifty.id, "web.mentions", "DuckDuckGo Search", f"https://duckduckgo.com/?q={idx}",
                        {"city": "Porto", "country": "Portugal", "lat": 41.1579, "lon": -8.6291}, reliability=0.65)
            db.commit()

            r1 = build_investigation_map_intelligence(db, inv_single)
            r50 = build_investigation_map_intelligence(db, inv_fifty)
            assert r50["areas"][0]["independent_source_count"] == 1
            assert r50["areas"][0]["collapsed_duplicate_count"] == 49
            assert r50["areas"][0]["support_score"] == r1["areas"][0]["support_score"]
    finally:
        app.dependency_overrides.clear()


def test_verified_address_outweighs_approximate_ip_location():
    _, Session = _setup_test_db()
    try:
        with Session() as db:
            _, inv_a, ent_a = _make_user_and_inv(db, "ver@example.com", "VerifiedEnt")
            _add_ev(db, inv_a.id, ent_a.id, "org.public_profile", "Official Business Registry", "https://registry.example/1",
                    {"registered_address": "Av. dos Aliados 100, Porto, Portugal", "city": "Porto", "country": "Portugal",
                     "lat": 41.1489, "lon": -8.6108}, reliability=0.95, verification_status="verified_record")

            _, inv_b, ent_b = _make_user_and_inv(db, "ip@example.com", "IPEnt")
            _add_ev(db, inv_b.id, ent_b.id, "ip.geolocation", "Public IP Geolocation", "http://ip-api.com/json/1.2.3.4",
                    {"city": "Lisbon", "region": "Lisbon", "country": "Portugal", "lat": 38.7223, "lon": -9.1393, "query": "1.2.3.4"},
                    reliability=0.70, verification_status="third_party_reported")
            db.commit()

            ra = build_investigation_map_intelligence(db, inv_a)
            rb = build_investigation_map_intelligence(db, inv_b)
            assert ra["areas"][0]["support_score"] > rb["areas"][0]["support_score"]
            assert ra["areas"][0]["observations"][0]["weight_breakdown"]["evidence_weight"] > rb["areas"][0]["observations"][0]["weight_breakdown"]["evidence_weight"]
    finally:
        app.dependency_overrides.clear()


def test_phone_numbering_plan_never_becomes_map_marker():
    _, Session = _setup_test_db()
    try:
        with Session() as db:
            _, inv, ent = _make_user_and_inv(db, "phone@example.com", "+351912345678")
            _add_ev(db, inv.id, ent.id, "phone.intel", "Phone numbering & public web intelligence", "https://www.google.com/search?q=351",
                    {"e164": "+351912345678", "country_code": 351, "region_code": "PT", "numbering_region": "Portugal",
                     "timezones": ["Europe/Lisbon"], "numbering_region_is_subscriber_location": False})
            db.add(Entity(investigation_id=inv.id, entity_type="numbering_region", value="Portugal (PT)",
                          normalized_value="portugal (pt)", label="Numbering-plan region",
                          data_json=json.dumps({"region_code": "PT"})))
            db.commit()

            res = build_investigation_map_intelligence(db, inv)
            assert res["areas"] == []
            assert res["heatmap_points"] == []
            assert len(res["telecom_context"]) == 1
            assert res["telecom_context"][0]["is_map_marker"] is False
            assert "never establish" in res["telecom_context"][0]["limitation"].lower()
    finally:
        app.dependency_overrides.clear()


def test_contradictory_observations_penalize_support_score_and_remain_visible():
    _, Session = _setup_test_db()
    try:
        with Session() as db:
            _, inv_clean, ent_clean = _make_user_and_inv(db, "clean@example.com", "CleanTarget")
            _add_ev(db, inv_clean.id, ent_clean.id, "org.public_profile", "Registry", "https://reg.pt/1",
                    {"city": "Porto", "country": "Portugal", "lat": 41.1579, "lon": -8.6291},
                    reliability=0.9, verification_status="verified_record")

            _, inv_conflict, ent_conflict = _make_user_and_inv(db, "conflict@example.com", "ConflictTarget")
            _add_ev(db, inv_conflict.id, ent_conflict.id, "org.public_profile", "Registry", "https://reg.pt/1",
                    {"city": "Porto", "country": "Portugal", "lat": 41.1579, "lon": -8.6291},
                    reliability=0.9, verification_status="verified_record")
            _add_ev(db, inv_conflict.id, ent_conflict.id, "image.metadata", "Image EXIF", "/api/v1/media/1.jpg",
                    {"gps": {"lat": 35.6762, "lon": 139.6503}}, reliability=0.95, verification_status="directly_observed")
            db.commit()

            r_clean = build_investigation_map_intelligence(db, inv_clean)
            r_conf = build_investigation_map_intelligence(db, inv_conflict)

            porto_clean = r_clean["areas"][0]
            porto_conf = next(a for a in r_conf["areas"] if "Porto" in a["label"])
            tokyo_conf = next(a for a in r_conf["areas"] if a["lat"] == 35.6762)
            assert porto_conf["support_score"] < porto_clean["support_score"]
            assert porto_conf["has_contradiction"] is True
            assert porto_conf["score_breakdown"]["contradiction_penalty"] > 0
            assert tokyo_conf is not None
    finally:
        app.dependency_overrides.clear()


def test_historical_observations_are_distinguished_from_recent():
    _, Session = _setup_test_db()
    try:
        with Session() as db:
            now = datetime.now(timezone.utc)
            old_ts = now - timedelta(days=900)
            _, inv, ent = _make_user_and_inv(db, "hist@example.com", "HistTarget")
            _add_ev(db, inv.id, ent.id, "org.public_profile", "Archive 2023", "https://archive.org/2023",
                    {"city": "Madrid", "country": "Spain", "lat": 40.4168, "lon": -3.7038,
                     "observation_timestamp": old_ts.isoformat(), "is_historical": True},
                    collected_at=old_ts, freshness="stale")
            _add_ev(db, inv.id, ent.id, "org.public_profile", "Current Registry", "https://registry.pt/2026",
                    {"city": "Porto", "country": "Portugal", "lat": 41.1579, "lon": -8.6291,
                     "observation_timestamp": now.isoformat(), "is_historical": False},
                    collected_at=now, freshness="fresh", verification_status="verified_record")
            db.commit()

            res = build_investigation_map_intelligence(db, inv)
            assert res["timeline"]["historical_count"] == 1
            assert res["timeline"]["recent_count"] == 1
            assert len(res["timeline"]["shifts"]) == 1
            assert res["timeline"]["shifts"][0]["historical_to_recent"] is True
            porto = next(a for a in res["areas"] if "Porto" in a["label"])
            madrid = next(a for a in res["areas"] if "Madrid" in a["label"])
            assert madrid["is_historical_only"] is True
            assert porto["is_historical_only"] is False
            # Historical record from 900 days ago should NOT penalize current record as a contemporaneous contradiction
            assert porto["score_breakdown"]["contradiction_penalty"] == 0.0
    finally:
        app.dependency_overrides.clear()


def test_unresolved_findings_do_not_get_invented_coordinates():
    _, Session = _setup_test_db()
    try:
        with Session() as db:
            _, inv, ent = _make_user_and_inv(db, "unres@example.com", "UnresolvedTarget")
            _add_ev(db, inv.id, ent.id, "web.mentions", "Forum snippet", "https://forum.example/post/1",
                    {"location": "Atlantis Sector 7G", "precision_level": "unresolved"})
            db.commit()

            res = build_investigation_map_intelligence(db, inv)
            assert res["summary_metrics"]["total_observations"] == 1
            assert res["summary_metrics"]["mapped_observations"] == 0
            assert len(res["unmapped_findings"]) == 1
            assert res["unmapped_findings"][0]["lat"] is None
            assert res["unmapped_findings"][0]["lon"] is None
            assert res["heatmap_points"] == []
    finally:
        app.dependency_overrides.clear()


def test_evidence_provenance_and_immutability_plus_bounded_geocode(monkeypatch):
    calls = {"count": 0}

    def fake_nominatim(url: str, *args, **kwargs):
        calls["count"] += 1
        return 200, {}, json.dumps([{
            "lat": "41.14961",
            "lon": "-8.61099",
            "display_name": "Porto, Portugal",
            "address": {"city": "Porto", "country": "Portugal", "country_code": "pt"},
        }]).encode()

    monkeypatch.setattr(map_svc, "safe_http_get", fake_nominatim)
    monkeypatch.setattr(map_svc.time, "sleep", lambda *_: None)

    _, Session = _setup_test_db()
    try:
        with Session() as db:
            _, inv, ent = _make_user_and_inv(db, "prov@example.com", "ProvTarget")
            ev = _add_ev(db, inv.id, ent.id, "github.deep", "GitHub", "https://github.com/prov",
                         {"profile": {"location": "Porto, Portugal"}})
            orig_hash = ev.evidence_hash
            orig_json = ev.normalized_json
            db.commit()

            # Before explicit geocode, no automatic Nominatim request was made
            r0 = build_investigation_map_intelligence(db, inv)
            assert calls["count"] == 0
            assert len(r0["unmapped_findings"]) == 1

            # Explicit geocode resolves and caches
            g1 = geocode_unresolved_investigation_locations(db, inv, max_lookups=5)
            assert calls["count"] == 1
            assert g1["resolved_count"] == 1
            assert g1["map"]["areas"][0]["lat"] is not None

            # Subsequent read uses ProviderCache with zero new network calls
            r1 = build_investigation_map_intelligence(db, inv)
            assert calls["count"] == 1
            obs = r1["areas"][0]["observations"][0]
            assert obs["evidence_id"] == ev.id
            assert obs["source_url"] == "https://github.com/prov"
            assert obs["geocoded_from_cache"] is True

            # Original Evidence row remained completely immutable
            db.refresh(ev)
            assert ev.evidence_hash == orig_hash
            assert ev.normalized_json == orig_json
    finally:
        app.dependency_overrides.clear()


def test_map_endpoints_owner_scoping_and_empty_investigation():
    _, Session = _setup_test_db()
    try:
        client = TestClient(app)
        r_a = client.post("/api/v1/auth/register", json={"email": "owner_a@example.com", "password": "StrongPassword123!", "display_name": "Owner A"})
        tok_a = r_a.json()["access_token"]
        headers_a = {"Authorization": f"Bearer {tok_a}"}

        # Empty investigation
        inv_resp = client.post("/api/v1/investigations", headers=headers_a,
                               json={"title": "Empty Geo", "target": "empty.example", "target_type": "domain", "mode": "manual"})
        inv_id = inv_resp.json()["id"]

        r_empty = client.get(f"/api/v1/investigations/{inv_id}/map", headers=headers_a)
        assert r_empty.status_code == 200
        body = r_empty.json()
        assert body["summary_metrics"]["total_observations"] == 0
        assert body["areas"] == []

        # Create second user via DB and verify strict owner isolation (404)
        with Session() as db:
            from app.core.security import create_access_token, hash_password
            user_b = User(email="other_b@example.com", password_hash=hash_password("StrongPassword123!"), display_name="Owner B", role="analyst")
            db.add(user_b)
            db.commit()
            db.refresh(user_b)
            tok_b = create_access_token(user_b.id, user_b.auth_token_version)

        headers_b = {"Authorization": f"Bearer {tok_b}"}
        assert client.get(f"/api/v1/investigations/{inv_id}/map", headers=headers_b).status_code == 404
        assert client.post(f"/api/v1/investigations/{inv_id}/map/geocode", headers=headers_b, json={}).status_code == 404
        assert client.post(f"/api/v1/investigations/{inv_id}/map/summary", headers=headers_b).status_code == 404
    finally:
        app.dependency_overrides.clear()
