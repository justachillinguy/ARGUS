"""Comprehensive automated tests for ARGUS Universal Intelligence Extraction, Decoding & Correlation Engine."""
from __future__ import annotations

import base64
import gzip
import json
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base, get_db
from app.main import app
from app.services.decoding import analyze_encodings_and_obfuscation
from app.services.url_intel import extract_urls_and_references, safely_enrich_url_reference


def _setup_test_db():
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
    return engine, TestingSession


def test_encoding_obfuscation_nested_and_false_positive_guards():
    # Nested Base64(gzip("https://play.google.com/store/apps/details?id=com.argus.game"))
    inner_text = "https://play.google.com/store/apps/details?id=com.argus.game"
    gz_b64 = base64.b64encode(gzip.compress(inner_text.encode("utf-8"))).decode("ascii")

    # Double-layer Base64(Hex("developer_email=intel@example.org"))
    hex_str = "developer_email=intel@example.org".encode("utf-8").hex()
    nested_b64_hex = base64.b64encode(hex_str.encode("utf-8")).decode("ascii")

    # ROT13 + URL encoding + HTML entities + Unicode escape + zero-width + SHA256 false-positive guard
    sha256_noise = "a" * 64
    blob = (
        f"Payload1: {gz_b64}\n"
        f"Payload2: {nested_b64_hex}\n"
        "URL: https%3A%2F%2Fexample.com%2Fprofile%3Fu%3D1\n"
        "Entity: &lt;script&gt;test&lt;/script&gt;\n"
        "Unicode: \\u0061\\u0072\\u0067\\u0075\\u0073\n"
        "ZeroW: sec\u200bret\n"
        f"Hash: {sha256_noise}\n"
    )
    res = analyze_encodings_and_obfuscation(blob, max_depth=3)
    assert res["statistics"]["entropy"] > 3.0
    assert "sha256_like_hex" in res["statistics"]["signatures"]
    transforms = {c["transformation"] for c in res["candidates"]}
    assert "base64+gzip" in transforms
    assert "url_encoding" in transforms
    assert "html_entities" in transforms
    assert "unicode_or_hex_escape" in transforms
    assert "zero_width_strip" in transforms
    # Nested base64 -> hexadecimal chain
    assert any(
        c["transformation"] == "hexadecimal" and "developer_email=intel@example.org" in c["candidate_decoded_text"]
        for c in res["candidates"]
    )
    # Must NOT falsely decode pure 64-hex hash noise as meaningful text
    assert not any(c["original_text"] == sha256_noise for c in res["candidates"])

    # ROT13 test with English sentence
    rot_res = analyze_encodings_and_obfuscation("uryyb jbeyq gur qrirybcre nppbhag vf choyvp", max_depth=1)
    assert any(c["transformation"] == "rot13" and "developer" in c["candidate_decoded_text"] for c in rot_res["candidates"])


def test_url_extraction_defanging_redirect_and_ssrf_guard():
    sample = (
        "Check hxxps://github[.]com/octocat and https://duckduckgo.com/l/?uddg=https%3A%2F%2Fplay.google.com%2Fstore%2Fapps%2Fdetails%3Fid%3Dcom.whatsapp "
        "and internal http://127.0.0.1/admin and http://169.254.169.254/latest/meta-data"
    )
    urls = extract_urls_and_references(sample)
    by_url = {u["normalized_url"]: u for u in urls}
    assert "https://github.com/octocat" in by_url
    assert by_url["https://github.com/octocat"]["is_defanged"] is True
    assert by_url["https://github.com/octocat"]["platform_identifier"] == "octocat"

    assert "https://play.google.com/store/apps/details?id=com.whatsapp" in by_url
    assert by_url["https://play.google.com/store/apps/details?id=com.whatsapp"]["platform_identifier"] == "com.whatsapp"

    # Private / metadata hosts must be marked unsafe and blocked from enrichment
    assert by_url["http://127.0.0.1/admin"]["safe_public_host"] is False
    blocked = safely_enrich_url_reference("http://127.0.0.1/admin")
    assert blocked["status"] == "blocked_non_public"


def test_full_ingestion_formats_roles_history_evidence_api_and_exports():
    engine, _ = _setup_test_db()
    try:
        with TestClient(app) as client:
            reg = client.post("/api/v1/auth/register", json={
                "email": "intel@example.com",
                "password": "CorrectHorse2026",
                "display_name": "Intel Lead",
            })
            headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}

            # Cross-user isolation check setup
            client.post("/api/v1/users", headers=headers, json={
                "email": "other@example.com", "password": "CorrectHorse2026", "display_name": "Other"
            })
            other_tok = client.post("/api/v1/auth/login", json={"email": "other@example.com", "password": "CorrectHorse2026"}).json()["access_token"]
            other_headers = {"Authorization": f"Bearer {other_tok}"}

            # 1. Analyze & Decode stateless endpoints (/api/intelligence/* aliases)
            dec_resp = client.post("/api/intelligence/decode", headers=headers, json={"content": "dGVzdEBleGFtcGxlLmNvbQ=="})
            assert dec_resp.status_code == 200
            assert any("test@example.com" in c["candidate_decoded_text"] for c in dec_resp.json()["candidates"])

            ext_resp = client.post("/api/v1/intelligence/extract", headers=headers, json={
                "content": "<record><developer>DevStudio</developer><publisher>PubCorp</publisher><custom_unknown_xyz>42</custom_unknown_xyz></record>",
                "content_format": "xml",
            })
            assert ext_resp.status_code == 200
            fields = {a["normalized_field_name"]: a for a in ext_resp.json()["attributes"]}
            assert fields["developer"]["semantic_type"] == "developer_name"
            assert fields["publisher"]["semantic_type"] == "publisher_name"
            assert "custom_unknown_xyz" in fields

            # 2. Ingest nested JSON v1 with explicit source_timestamp, unknown fields, duplicate fields, and encoded token
            payload_v1 = {
                "app": {
                    "title": "Shadow Runner",
                    "packageName": "com.shadow.runner",
                    "developer": "Alpha Dev Studio",
                    "creator": "Jane Creator",
                    "author": "Bob Author",
                    "publisher": "MegaPublisher LLC",
                    "owner": "Holding Corp",
                    "maintainer": "Ops Maintainer",
                    "description": "Contact hxxps://shadowrunner[.]example.org/support or dev@shadowrunner.example.org. Mirror: dGVzdEBleGFtcGxlLmNvbQ==",
                    "custom_telemetry_flag": "enabled",
                    "duplicate_contact": "dev@shadowrunner.example.org",
                },
                "updated_at": "2026-10-01T10:00:00Z",
            }
            r1 = client.post("/api/v1/intelligence/ingest", headers=headers, json={
                "title": "Shadow Runner Play Metadata",
                "raw_content": json.dumps(payload_v1),
                "source_platform": "Google Play",
                "source_url": "https://play.google.com/store/apps/details?id=com.shadow.runner",
                "source_key": "play:com.shadow.runner",
                "source_timestamp": "2026-10-01T10:00:00Z",
            })
            assert r1.status_code == 201
            rec1 = r1.json()
            rec1_id = rec1["id"]
            inv_id = rec1["investigation_id"]
            assert rec1["content_format"] == "json"
            assert rec1["collection_timestamp"] != rec1["source_timestamp"]
            assert rec1["analysis"]["duplicate_count"] >= 1
            # Verify distinct semantic roles were preserved without collapsing developer/creator/author/publisher/owner/maintainer
            sem_types = {a["semantic_type"] for a in rec1["attributes"]}
            assert {"developer_name", "creator_name", "author_name", "publisher_name", "owner_name", "maintainer_name"} <= sem_types
            # Decoded Base64 email extracted into attributes
            assert any(a["normalized_value"] == "test@example.com" and "decoded_layer" in a["extraction_method"] for a in rec1["attributes"])

            # 3. Ingest v2 of same source_key with changed developer, removed field, added field, AND timestamp inconsistency!
            payload_v2 = {
                "app": {
                    "title": "Shadow Runner",
                    "packageName": "com.shadow.runner",
                    "developer": "Beta Dev Studio",  # changed!
                    "publisher": "MegaPublisher LLC",
                    "description": "Updated description https://newsite.example.org/",
                    "new_store_badge": "verified",
                },
                "updated_at": "2026-09-01T10:00:00Z",  # older than v1 -> timestamp inconsistency!
            }
            r2 = client.post("/api/intelligence/ingest", headers=headers, json={
                "investigation_id": inv_id,
                "title": "Shadow Runner Play Metadata v2",
                "raw_content": json.dumps(payload_v2),
                "source_platform": "Google Play",
                "source_url": "https://play.google.com/store/apps/details?id=com.shadow.runner",
                "source_key": "play:com.shadow.runner",
                "source_timestamp": "2026-09-01T10:00:00Z",
            })
            assert r2.status_code == 201
            rec2 = r2.json()
            assert rec2["version"] == 2
            diff = rec2["historical_diff"]
            assert diff["has_previous"] is True
            assert any(c["field"] == "developer" and c["previous_value"] == "Alpha Dev Studio" and c["new_value"] == "Beta Dev Studio" for c in diff["changed_attributes"])
            assert any(a["field"] == "new_store_badge" for a in diff["added_fields"])
            assert len(diff["timestamp_inconsistencies"]) >= 1

            # 4. Verify record sub-endpoints + cross-user 404 isolation
            assert client.get(f"/api/v1/intelligence/{rec2['id']}", headers=other_headers).status_code == 404
            assert client.get(f"/api/intelligence/{rec2['id']}/entities", headers=headers).status_code == 200
            rels = client.get(f"/api/intelligence/{rec2['id']}/relationships", headers=headers).json()
            assert len(rels["items"]) >= 1
            tl = client.get(f"/api/intelligence/{rec2['id']}/timeline", headers=headers).json()
            assert len(tl["versions"]) == 2
            ev = client.get(f"/api/intelligence/{rec2['id']}/evidence", headers=headers).json()
            assert ev["raw_hash"] == rec2["raw_hash"] and ev["evidence"]["id"] == rec2["evidence_id"]

            # 5. Reprocess & Correlate endpoints
            rep = client.post(f"/api/intelligence/{rec1_id}/reprocess", headers=headers)
            assert rep.status_code == 200
            corr = client.post("/api/intelligence/correlate", headers=headers, json={"investigation_id": inv_id, "record_ids": [rec1_id, rec2["id"]]})
            assert corr.status_code == 200

            # 6. CSV & Markdown reports include extracted attributes
            md_rep = client.get(f"/api/v1/investigations/{inv_id}/report.md", headers=headers)
            assert md_rep.status_code == 200 and "INGESTED INTELLIGENCE RECORDS" in md_rep.text
            csv_rep = client.get(f"/api/v1/investigations/{inv_id}/report.csv", headers=headers)
            assert csv_rep.status_code == 200
            json_rep = client.get(f"/api/v1/investigations/{inv_id}/report.json", headers=headers).json()
            assert len(json_rep["extracted_attributes"]) >= 5
    finally:
        app.dependency_overrides.clear()
        Base.metadata.drop_all(engine)
        engine.dispose()
