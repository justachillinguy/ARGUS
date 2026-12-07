"""Tests for Palantir-grade Multi-INT OSINT Fusion and Evidence-Based Image2Location."""
from __future__ import annotations

import json
import uuid
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.services.image_geolocation as geo_svc
from app.collectors.image_osint import extract_xmp_forensics
from app.core.database import Base, get_db
from app.main import app
from app.models import Entity, Evidence, Hypothesis, Investigation, User
from app.services.ai_mode import build_task_prompts
from app.services.image_geolocation import (
    analyze_image2location,
    estimate_solar_chronolocation,
    timezone_to_longitude_band,
)
from app.services.palantir_fusion import build_palantir_fusion_dossier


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


def test_xmp_timezone_and_solar_chronolocation_math():
    raw_xmp = (
        b"<x:xmpmeta><rdf:RDF><rdf:Description "
        b'drone-dji:GpsLatitude="35.65858" drone-dji:GpsLongitude="139.74543">'
        b"<photoshop:City>Minato</photoshop:City>"
        b"<photoshop:Country>Japan</photoshop:Country>"
        b"</rdf:Description></rdf:RDF></x:xmpmeta>"
    )
    xmp = extract_xmp_forensics(raw_xmp)
    assert xmp["city"] == "Minato"
    assert xmp["country"] == "Japan"
    assert xmp["dji_lat"] == "35.65858"

    tz = timezone_to_longitude_band("+09:00")
    assert tz is not None and tz["central_longitude"] == 135.0

    solar = estimate_solar_chronolocation("2026-06-21T12:00:00Z", shadow_azimuth_deg=0.0, shadow_ratio=0.5)
    assert solar is not None
    assert solar["estimated_sun_azimuth_deg"] == 180.0
    assert "Northern Hemisphere" in solar["likely_hemisphere"]
    assert 60.0 <= solar["solar_elevation_deg"] <= 65.0


def test_image2location_clue_fusion_contradiction_and_endpoints(monkeypatch):
    def fake_geo_http(url: str, *args, **kwargs):
        if "nominatim.openstreetmap.org/reverse" in url:
            return 200, {}, json.dumps({
                "display_name": "Tokyo Tower, Minato, Tokyo, Japan",
                "address": {"country": "Japan", "city": "Tokyo"},
            }).encode()
        if "nominatim.openstreetmap.org/search" in url and "Times%20Square" in url:
            return 200, {}, json.dumps([
                {"display_name": "Times Square, New York, United States", "lat": "40.7580", "lon": "-73.9855", "address": {"country": "United States"}}
            ]).encode()
        if "en.wikipedia.org/w/api.php" in url:
            return 200, {}, json.dumps({
                "query": {"geosearch": [{"title": "Tokyo Tower", "dist": 12}]}
            }).encode()
        return 404, {}, b""

    monkeypatch.setattr(geo_svc, "safe_http_get", fake_geo_http)
    _, Session = _setup_test_db()
    try:
        client = TestClient(app)
        reg = client.post(
            "/api/v1/auth/register",
            json={"email": "palantir@example.com", "password": "StrongPassword123!", "display_name": "Lead"},
        )
        headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}
        with Session() as db:
            user = db.query(User).first()
            inv = Investigation(public_id=uuid.uuid4().hex, owner_id=user.id, title="Geo Case", target="upload://photo.jpg", target_type="image", status="completed")
            db.add(inv)
            db.flush()
            img_ent = Entity(
                investigation_id=inv.id,
                entity_type="image",
                value="upload://photo.jpg",
                normalized_value="upload://photo.jpg",
                label="Uploaded Street Photo",
                confidence=1.0,
                data_json=json.dumps({
                    "exif": {"Make": "Sony", "Model": "A7IV", "OffsetTimeOriginal": "+09:00", "DateTimeOriginal": "2026:06:21 12:00:00"},
                    "gps": {"lat": 35.65858, "lon": 139.74543, "bearing_deg": 45.0, "accuracy_m": 12},
                    "xmp": {"city": "Minato", "country": "Japan"},
                }),
            )
            phone_ent = Entity(
                investigation_id=inv.id,
                entity_type="phone",
                value="+81312345678",
                normalized_value="+81312345678",
                label="+81 Tokyo Line",
                confidence=0.9,
            )
            db.add_all([img_ent, phone_ent])
            db.flush()
            ev = Evidence(
                investigation_id=inv.id,
                entity_id=img_ent.id,
                module_id="image.metadata",
                source_name="Image forensics & EXIF parser",
                source_url="/api/v1/media/photo.jpg",
                confidence=0.99,
                evidence_hash="h" * 64,
                normalized_json="{}",
            )
            db.add(ev)
            db.commit()

            # Test clue fusion with conflicting NYC clue vs EXIF +09:00 Tokyo timezone
            r_post = client.post(
                f"/api/v1/investigations/{inv.id}/image2location",
                headers=headers,
                json={"image_entity_id": img_ent.id, "landmark": "Times Square", "save_hypotheses": True},
            )
            assert r_post.status_code == 200
            body = r_post.json()
            assert body["candidates"][0]["label"].startswith("Tokyo Tower")
            assert body["candidates"][0]["confidence"] >= 0.90
            assert "Japan (JP" in body["forensics"]["phone_country_priors"][0]
            nyc = [c for c in body["candidates"] if "Times Square" in c["label"]]
            assert nyc and nyc[0]["contradicting_signals"]
            assert nyc[0]["confidence"] < 0.60
            assert len(body["saved_hypothesis_ids"]) >= 1

            # Verify Palantir Fusion endpoint + AI prompt integration
            r_fus = client.get(f"/api/v1/investigations/{inv.id}/palantir-fusion", headers=headers)
            assert r_fus.status_code == 200
            assert r_fus.json()["disciplines"]["geoint_imint_count"] >= 1

            prompts = build_task_prompts(db, inv, task_keys=["palantir_image2location_fusion"])
            assert len(prompts) == 1 and "Palantir Multi-INT" in prompts[0].title
            assert db.query(Hypothesis).filter_by(investigation_id=inv.id, hypothesis_type="geolocation").count() >= 1
    finally:
        app.dependency_overrides.clear()
