"""Comprehensive verification tests for ARGUS 2.0 evolution capabilities."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.collectors.apps_osint import lookup_public_app, play_catalog_stats, search_play_catalog
from app.collectors.base import CollectionResult
from app.core.database import Base, get_db
from app.core.migrations import migrate_schema
from app.main import app
from app.models import Entity, Evidence, Investigation, InvestigationTask, ProviderCache, Relationship
from app.collectors.network import IPGeolocationCollector, IPInternetDBCollector
from app.collectors.threat_intel import ThreatIntelCollector
from app.services.analysis import build_app_matrix
from app.services.breach_intel import build_breach_remediation
from app.services.contradictions import detect_contradictions
from app.services.correlation import persist_result
from app.services.discovery_guide import build_how_to_find
from app.services.graph_engine import compute_graph_metrics, find_shortest_path
from app.services.ip_classification import classify_public_ip
from app.services.planner import make_dedup_key, plan_followup_tasks, plan_initial_tasks
from app.services.plugins import PLUGINS_DIR, execute_isolated_plugin, register_plugin, validate_manifest
from app.services.probability import classify_probability, probability_assessment
from app.services.resolution import evaluate_entity_pair, run_entity_resolution
from app.services.runner import _cache_key, _load_cached_result, pause_investigation_tasks, resume_investigation_tasks
from app.services.targets import normalize_target, parse_universal_target
from app.services.temporal import capture_snapshot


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


def test_universal_target_parsing_and_disambiguation():
    asn = parse_universal_target("as13335")
    assert asn["target_type"] == "asn" and asn["normalized"] == "AS13335"

    h = parse_universal_target("A" * 64)
    assert h["target_type"] == "hash" and h["ambiguous"] is True
    assert {c["target_type"] for c in h["candidates"]} == {"hash", "cert"}

    cert = parse_universal_target("sha256:" + "ab" * 32)
    assert cert["target_type"] == "cert" and cert["normalized"] == "ab" * 32

    url = parse_universal_target("https://example.com/research/report")
    assert url["target_type"] == "url" and url["ambiguous"] is True

    org = parse_universal_target("Acme Systems LLC")
    assert org["target_type"] == "organization" and org["ambiguous"] is True

    with pytest.raises(ValueError):
        normalize_target("url", "http://127.0.0.1/internal")
    with pytest.raises(ValueError):
        normalize_target("asn", "AS0")


def test_schema_migration_upgrades_legacy_tables():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE users (id INTEGER PRIMARY KEY, email VARCHAR(255))"))
        conn.execute(text(
            "CREATE TABLE investigations (id INTEGER PRIMARY KEY, public_id VARCHAR(36), owner_id INTEGER, title VARCHAR(180), description TEXT, target_type VARCHAR(32), target VARCHAR(500), status VARCHAR(32), created_at DATETIME, updated_at DATETIME)"
        ))
        conn.execute(text("INSERT INTO investigations (id, public_id, owner_id, title, description, target_type, target, status) VALUES (1, 'p1', 1, 'Legacy', '', 'domain', 'example.com', 'completed')"))
        conn.execute(text("CREATE TABLE investigation_tasks (id INTEGER PRIMARY KEY, investigation_id INTEGER, module_id VARCHAR(80), target_type VARCHAR(32), target_value VARCHAR(500), dedup_key VARCHAR(128), status VARCHAR(32), priority INTEGER, hop_depth INTEGER, parent_task_id INTEGER, retry_count INTEGER, max_retries INTEGER, reason TEXT, error_message TEXT, result_summary_json TEXT, scheduled_at DATETIME, started_at DATETIME, finished_at DATETIME)"))
        conn.execute(text("INSERT INTO investigation_tasks (id, investigation_id, module_id, target_type, target_value, dedup_key, status, priority, hop_depth, retry_count, max_retries, scheduled_at) VALUES (1, 1, 'domain.dns', 'domain', 'example.com', 'legacy-task-1', 'queued', 50, 0, 0, 2, CURRENT_TIMESTAMP)"))

    changes = migrate_schema(engine)
    assert any("investigations.mode" in c for c in changes)
    cols = {c["name"] for c in inspect(engine).get_columns("investigations")}
    assert {"mode", "max_hops", "max_tasks", "scope_json", "paused_at"} <= cols
    task_cols = {c["name"] for c in inspect(engine).get_columns("investigation_tasks")}
    assert {"lease_owner", "lease_expires_at", "heartbeat_at"} <= task_cols
    task_indexes = {index["name"] for index in inspect(engine).get_indexes("investigation_tasks")}
    assert {"ix_investigation_tasks_lease_owner", "ix_investigation_tasks_lease_expires_at"} <= task_indexes
    assert "investigation_events" in inspect(engine).get_table_names()
    with engine.connect() as conn:
        row = conn.execute(text("SELECT title, mode FROM investigations WHERE id = 1")).first()
        assert row == ("Legacy", "standard")
        migrated_task = conn.execute(text("SELECT target_value, status, lease_owner FROM investigation_tasks WHERE id = 1")).first()
        assert migrated_task == ("example.com", "queued", "")
    engine.dispose()


def test_adaptive_planner_dedup_followups_and_pause_resume():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, expire_on_commit=False)
    with Session() as db:
        inv = Investigation(public_id="p-plan", owner_id=1, title="Plan test", description="", target_type="domain", target="example.com", status="pending", mode="standard", max_hops=2, max_tasks=30)
        db.add(inv)
        db.commit()
        db.refresh(inv)

        tasks = plan_initial_tasks(db, inv)
        assert len(tasks) > 0
        # Calling again in pending state should deduplicate against existing queued tasks
        assert make_dedup_key("domain.dns", "domain", "example.com") == make_dedup_key("domain.dns", "domain", "EXAMPLE.COM.")
        dup_tasks = plan_initial_tasks(db, inv)
        assert dup_tasks == []

        # Simulate discovering a public IP and verify hop-1 follow-up scheduling
        ip_ent = Entity(investigation_id=inv.id, entity_type="ip", value="1.1.1.1", normalized_value="1.1.1.1", label="1.1.1.1", confidence=0.95)
        db.add(ip_ent)
        db.commit()
        followups = plan_followup_tasks(db, inv, tasks[0], [ip_ent])
        assert any(t.hop_depth == 1 and t.target_value == "1.1.1.1" for t in followups)

        paused = pause_investigation_tasks(db, inv)
        assert paused > 0 and inv.status == "paused"
        resumed = resume_investigation_tasks(db, inv)
        assert resumed == paused and inv.status == "pending"
    engine.dispose()


def test_contradictions_preservation_and_entity_resolution_anti_conflation():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, expire_on_commit=False)
    with Session() as db:
        inv1 = Investigation(public_id="i1", owner_id=1, title="Inv 1", description="", target_type="domain", target="example.com", status="completed")
        inv2 = Investigation(public_id="i2", owner_id=1, title="Inv 2", description="", target_type="username", target="alice_dev", status="completed")
        db.add_all([inv1, inv2])
        db.commit()
        db.refresh(inv1)
        db.refresh(inv2)

        class _DNS:
            module_id = "domain.dns"
            name = "DNS"
            reliability = 0.95

        class _RDAP:
            module_id = "domain.rdap"
            name = "RDAP"
            reliability = 0.95

        persist_result(db, inv1.id, _DNS(), CollectionResult(
            entities=[{"entity_type": "domain", "value": "example.com", "confidence": 1.0}],
            evidence=[{"module_id": "domain.dns", "source_name": "DNS", "source_url": "https://dns.google/", "normalized": {"NS": ["ns1.alpha.net"]}, "confidence": 0.95}],
        ))
        # Second DNS observation changes NS -> older evidence must be preserved & versioned!
        persist_result(db, inv1.id, _DNS(), CollectionResult(
            entities=[{"entity_type": "domain", "value": "example.com", "confidence": 1.0}],
            evidence=[{"module_id": "domain.dns", "source_name": "DNS", "source_url": "https://dns.google/", "normalized": {"NS": ["ns2.beta.net"]}, "confidence": 0.95}],
        ))
        persist_result(db, inv1.id, _RDAP(), CollectionResult(
            evidence=[{"module_id": "domain.rdap", "source_name": "RDAP", "source_url": "https://rdap.org/", "normalized": {"nameservers": ["ns1.gamma.net"]}, "confidence": 0.95}],
        ))

        evs = db.query(Evidence).filter_by(investigation_id=inv1.id, module_id="domain.dns").order_by(Evidence.id.asc()).all()
        assert len(evs) == 2 and evs[0].freshness_status == "superseded" and evs[1].version == 2

        contras = detect_contradictions(db, inv1)
        cats = {c.category for c in contras}
        assert "historical_drift" in cats and "conflicting_infrastructure" in cats

        # Test probabilistic resolution + shared CDN anti-conflation guardrail
        u1 = Entity(investigation_id=inv1.id, entity_type="username", value="alice_dev", normalized_value="alice_dev", label="alice_dev", confidence=0.9)
        u2 = Entity(investigation_id=inv2.id, entity_type="username", value="alice_dev", normalized_value="alice_dev", label="alice_dev", confidence=0.9)
        asn1 = Entity(investigation_id=inv1.id, entity_type="asn", value="AS13335", normalized_value="as13335", label="AS13335 Cloudflare, Inc.", confidence=0.9)
        asn2 = Entity(investigation_id=inv2.id, entity_type="asn", value="AS13335", normalized_value="as13335", label="AS13335 Cloudflare, Inc.", confidence=0.9)
        db.add_all([u1, u2, asn1, asn2])
        db.commit()

        match_u = evaluate_entity_pair(u1, u2, inv1, inv2)
        assert match_u is not None and match_u["classification"] == "confirmed_match"

        match_cdn = evaluate_entity_pair(asn1, asn2, inv1, inv2)
        assert match_cdn is not None and any(c["signal"] == "shared_cloud_cdn_asn" for c in match_cdn["conflicting_signals"])
        assert match_cdn["confidence"] < 0.70

        proposals = run_entity_resolution(db, inv1)
        assert len(proposals) >= 1
    engine.dispose()


def test_cached_evidence_retains_source_observation_time_and_freshness():
    engine, TestingSession = _setup_test_db()
    try:
        class _Collector:
            module_id = "test.cached"
            name = "Cache test"
            reliability = 0.9
            cache_ttl_seconds = 30 * 86400

        with TestingSession() as db:
            investigation = Investigation(public_id="cache-test", owner_id=1, title="Cache", description="", target_type="domain", target="example.com", status="completed")
            db.add(investigation)
            db.commit()
            db.refresh(investigation)
            observed_at = datetime.now(timezone.utc) - timedelta(days=10)
            expires_at = datetime.now(timezone.utc) + timedelta(days=1)
            payload = [{"module_id": "test.cached", "source_name": "Cache test", "source_url": "https://source.example/record", "normalized": {"value": "same"}, "confidence": 0.9}]
            db.add(ProviderCache(
                cache_key=_cache_key("test.cached", "example.com"),
                module_id="test.cached",
                target_value="example.com",
                response_json=json.dumps({"entities": [], "relationships": [], "evidence": payload, "warnings": []}),
                fetched_at=observed_at,
                expires_at=expires_at,
            ))
            db.commit()
            cached_result = _load_cached_result(db, "test.cached", "example.com")
            assert cached_result is not None
            assert cached_result.metadata["cache_fetched_at"] is not None

            persist_result(db, investigation.id, _Collector(), cached_result)
            stored = db.query(Evidence).filter_by(investigation_id=investigation.id).one()
            assert stored.freshness_status == "aging"
            assert stored.collected_at.replace(tzinfo=timezone.utc) < datetime.now(timezone.utc) - timedelta(days=9)
            first_observation = stored.collected_at

            # A live fetch with identical content is a new observation and can refresh freshness.
            persist_result(db, investigation.id, _Collector(), CollectionResult(evidence=payload))
            db.refresh(stored)
            assert stored.freshness_status == "fresh"
            assert stored.collected_at > first_observation
    finally:
        engine.dispose()


def test_graph_analytics_shortest_path_snapshots_reports_nl_and_plugins():
    engine, TestingSession = _setup_test_db()
    try:
        with TestingSession() as db:
            # Verify graph analytics & shortest path directly
            inv = Investigation(public_id="g1", owner_id=1, title="Graph", description="", target_type="domain", target="example.com", status="completed")
            db.add(inv)
            db.commit()
            db.refresh(inv)
            e1 = Entity(investigation_id=inv.id, entity_type="domain", value="example.com", normalized_value="example.com", label="example.com", confidence=1.0)
            e2 = Entity(investigation_id=inv.id, entity_type="ip", value="1.1.1.1", normalized_value="1.1.1.1", label="1.1.1.1", confidence=0.9)
            e3 = Entity(investigation_id=inv.id, entity_type="asn", value="AS13335", normalized_value="as13335", label="AS13335", confidence=0.9)
            e4 = Entity(investigation_id=inv.id, entity_type="email", value="orphan@example.com", normalized_value="orphan@example.com", label="orphan", confidence=0.8)
            db.add_all([e1, e2, e3, e4])
            db.commit()
            db.add_all([
                Relationship(investigation_id=inv.id, source_entity_id=e1.id, target_entity_id=e2.id, relationship_type="resolves_to", explanation="DNS", confidence=0.9),
                Relationship(investigation_id=inv.id, source_entity_id=e2.id, target_entity_id=e3.id, relationship_type="announced_by", explanation="BGP", confidence=0.9),
            ])
            db.commit()
            sp = find_shortest_path(db, inv, e1.id, e3.id)
            assert sp["found"] is True and sp["length"] == 2
            metrics = compute_graph_metrics(
                [{"id": str(x.id), "data": {"label": x.label, "entityType": x.entity_type}} for x in (e1, e2, e3, e4)],
                [{"source": str(e1.id), "target": str(e2.id)}, {"source": str(e2.id), "target": str(e3.id)}],
            )
            assert metrics["connected_components"] == 2 and metrics["orphan_count"] == 1
            assert metrics["bridge_entities"][0]["id"] == str(e2.id)

            snap1, ch1 = capture_snapshot(db, inv)
            assert ch1[0].change_type == "baseline_captured"
            e5 = Entity(investigation_id=inv.id, entity_type="port", value="443/tcp", normalized_value="443/tcp", label="443/tcp", confidence=0.9)
            db.add(e5)
            db.commit()
            snap2, ch2 = capture_snapshot(db, inv)
            assert any(c.change_type == "entities_added" for c in ch2)

        # Full API end-to-end checks including access control, NL search, redacted reports & isolated plugins
        with TestClient(app) as client:
            reg = client.post("/api/v1/auth/register", json={"email": "admin@example.com", "password": "CorrectHorse2026", "display_name": "Admin"})
            admin_headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}

            # Create analyst user 2 to verify cross-user isolation
            u2 = client.post("/api/v1/users", headers=admin_headers, json={"email": "analyst2@example.com", "password": "CorrectHorse2026", "display_name": "Analyst 2"})
            assert u2.status_code == 201
            tok2 = client.post("/api/v1/auth/login", json={"email": "analyst2@example.com", "password": "CorrectHorse2026"}).json()["access_token"]
            user2_headers = {"Authorization": f"Bearer {tok2}"}

            i1 = client.post("/api/v1/investigations", headers=admin_headers, json={
                "title": "Alpha", "target_type": "email", "target": "secretperson@example.com",
                "authorization_confirmed": True, "mode": "deep",
                "secondary_targets": [{"target_type": "domain", "target": "example.com"}],
            }).json()["id"]
            i2 = client.post("/api/v1/investigations", headers=admin_headers, json={
                "title": "Beta", "target_type": "domain", "target": "example.com",
            }).json()["id"]

            # User 2 cannot read or add Admin's investigations into a collection
            assert client.get(f"/api/v1/investigations/{i1}", headers=user2_headers).status_code == 404
            assert client.post("/api/v1/collections", headers=user2_headers, json={"name": "Steal", "investigation_ids": [i1]}).status_code == 404

            # Collection comparison finds shared domain example.com
            col = client.post("/api/v1/collections", headers=admin_headers, json={"name": "Shared Infra", "investigation_ids": [i1, i2]}).json()
            cmp_res = client.get(f"/api/v1/collections/{col['id']}/compare", headers=admin_headers).json()
            assert any(s["value"] == "example.com" for s in cmp_res["shared_indicators"])

            graph = client.get(f"/api/v1/investigations/{i1}/graph", headers=admin_headers).json()
            candidates = [edge for edge in graph["edges"] if edge["data"].get("cross_match")]
            assert candidates and all("confidence" not in edge["data"] for edge in candidates)
            assert all(edge["data"]["verificationStatus"] == "inferred" for edge in candidates)
            assert len({edge["id"] for edge in candidates}) == len(candidates)

            # NL Search
            nl = client.post("/api/v1/search/nl", headers=admin_headers, json={"query": "Show entities that appear in more than one investigation"}).json()
            assert nl["intent"] == "cross_investigation_overlap" and len(nl["results"]) >= 1

            # 15-section Markdown report + Redaction
            md_resp = client.get(f"/api/v1/investigations/{i1}/report.md?redact=true", headers=admin_headers)
            assert md_resp.status_code == 200
            assert "15. SOURCE REFERENCES" in md_resp.text
            assert "secretperson@example.com" not in md_resp.text
            assert "se***@example.com" in md_resp.text

            # Isolated plugin validation & execution
            with pytest.raises(ValueError):
                validate_manifest({"schema_version": "1.0", "id": "bad.plugin", "name": "Bad", "supported_entities": ["domain"], "permissions": ["shell:exec"]})

            PLUGINS_DIR.mkdir(parents=True, exist_ok=True)
            test_plugin_path = PLUGINS_DIR / "_test_echo_worker.py"
            test_plugin_path.write_text("import json, sys\npayload = json.loads(sys.stdin.read())\nprint(json.dumps({'ok': True, 'echo': payload['target']}))\n", encoding="utf-8")
            try:
                preg = client.post("/api/v1/plugins", headers=admin_headers, json={
                    "manifest": {"schema_version": "1.0", "id": "test.echo-worker", "name": "Test Echo", "supported_entities": ["domain"], "permissions": ["evidence:write"], "execution": {"mode": "isolated-worker", "timeout_seconds": 5}},
                    "entrypoint": "_test_echo_worker.py",
                })
                assert preg.status_code == 201
                pexec = client.post("/api/v1/plugins/test.echo-worker/execute", headers=admin_headers, json={"target": "example.com"})
                assert pexec.status_code == 200 and pexec.json()["echo"] == "example.com"
            finally:
                test_plugin_path.unlink(missing_ok=True)
    finally:
        app.dependency_overrides.clear()
        Base.metadata.drop_all(engine)
        engine.dispose()


def test_play_catalog_probability_breach_removal_and_discovery_guide():
    stats = play_catalog_stats()
    assert stats["catalog_available"] is True
    assert stats["total_packages"] >= 20000

    hits = search_play_catalog("com.whatsapp", limit=5)
    assert any(item["id"] == "com.whatsapp" for item in hits)

    p_conf = probability_assessment(0.95, source_count=2)
    p_low = probability_assessment(0.32, source_count=1)
    assert p_conf["probability_level"] == "confirmed"
    assert classify_probability(0.78)[0] == "high"
    assert classify_probability(0.55)[0] == "moderate"
    assert p_low["probability_level"] == "low"
    assert classify_probability(0.10)[0] == "unlikely"

    rem_xon = build_breach_remediation({
        "name": "ExampleBreach",
        "domain": "example.org",
        "provider": "XposedOrNot",
        "password_risk": "plaintext",
        "data_classes": ["Passwords", "Email addresses"],
    })
    assert rem_xon["severity"] == "critical"
    urls = {c["url"] for c in rem_xon["removal_channels"]}
    assert "https://example.org" in urls
    assert "https://xposedornot.com/shield" in urls

    engine, TestingSession = _setup_test_db()
    try:
        with TestingSession() as db:
            inv = Investigation(public_id="guide1", owner_id=1, title="Guide Test", description="", target_type="email", target="user@example.org", status="completed")
            db.add(inv)
            db.commit()
            db.refresh(inv)
            ent = Entity(
                investigation_id=inv.id,
                entity_type="breach",
                value="ExampleBreach",
                normalized_value="examplebreach",
                label="ExampleBreach",
                confidence=0.92,
                data_json=json.dumps({
                    "provider": "XposedOrNot",
                    "domain": "example.org",
                    "industry": "Software",
                    "xposed_records": 500000,
                    "data_classes": ["Passwords", "Email addresses"],
                    "remediation": rem_xon,
                }),
            )
            db.add(ent)
            db.commit()
            db.refresh(ent)
            ev = Evidence(
                investigation_id=inv.id,
                entity_id=ent.id,
                module_id="email.breaches",
                source_name="XposedOrNot Exposed Breaches",
                source_url="https://api.xposedornot.com/v1/breach-analytics?email=user@example.org",
                normalized_json=json.dumps({"breach": "ExampleBreach"}),
                confidence=0.92,
                evidence_hash="abc123def456",
            )
            db.add(ev)
            db.commit()
            db.refresh(ev)
            guide = build_how_to_find(ent, [ev], [])
            assert len(guide["steps"]) >= 1
            assert any("xposedornot.com" in lnk["url"] for lnk in guide["verification_links"])

        with TestClient(app) as client:
            reg = client.post("/api/v1/auth/register", json={"email": "cat@example.com", "password": "CorrectHorse2026", "display_name": "Cat"})
            headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}
            cat = client.get("/api/v1/apps/catalog?q=whatsapp&limit=5", headers=headers)
            assert cat.status_code == 200
            body = cat.json()
            assert body["total_packages"] >= 20000
            assert any(item["id"] == "com.whatsapp" for item in body["items"])

            drill = client.get(f"/api/v1/investigations/{inv.id}/entities/{ent.id}", headers=headers)
            assert drill.status_code == 200
            djson = drill.json()
            assert djson["entity"]["probability_level"] == "confirmed"
            assert djson["how_to_find"]["steps"]
    finally:
        app.dependency_overrides.clear()
        Base.metadata.drop_all(engine)
        engine.dispose()


def test_google_public_ip_breach_non_applicable(monkeypatch):
    cls = classify_public_ip("8.8.8.8", org="Google LLC", asn="AS15169 Google LLC", hostnames=["dns.google"])
    assert cls["is_google_ip"] is True
    assert cls["breach_status"] == "non_applicable"
    assert "Non-Applicable" in (cls["breach_status_label"] or "")

    from app.collectors import network as net_mod, threat_intel as threat_mod

    def fake_get(url, headers=None, **kwargs):
        if "internetdb.shodan.io" in url:
            return 200, {}, json.dumps({
                "ip": "8.8.8.8",
                "ports": [53, 443],
                "vulns": ["CVE-2023-9999"],
                "hostnames": ["dns.google"],
            }).encode()
        if "otx.alienvault.com" in url:
            return 200, {}, json.dumps({
                "pulse_info": {"count": 1, "pulses": [{"name": "Noisy DNS pulse", "tags": []}]}
            }).encode()
        return 404, {}, b"{}"

    monkeypatch.setattr(net_mod, "safe_http_get", fake_get)
    monkeypatch.setattr(threat_mod, "safe_http_get", fake_get)

    idb_res = IPInternetDBCollector().collect("8.8.8.8")
    assert all(e["entity_type"] != "vulnerability" for e in idb_res.entities)
    assert all(e["entity_type"] != "breach" for e in idb_res.entities)
    ip_ents = [e for e in idb_res.entities if e["entity_type"] == "ip"]
    assert ip_ents and ip_ents[0]["data"]["breach_status"] == "non_applicable"

    th_res = ThreatIntelCollector().collect("8.8.8.8")
    assert all(e["entity_type"] not in {"threat_indicator", "breach"} for e in th_res.entities)
    assert th_res.evidence and th_res.evidence[0]["normalized"]["breach_status"] == "non_applicable"


def test_app_and_play_games_account_correlation():
    entities = [
        {"type": "app", "value": "Google Play Games", "label": "Google Play Games", "data": {
            "service": "Google Play Games", "category": "Game / Platform", "is_game": True,
            "play_games_oauth_required": True, "email": "gamer@gmail.com", "matched_by": "email_domain_signal",
        }},
        {"type": "social_profile", "value": "https://www.roblox.com/users/123/profile", "label": "Roblox", "data": {
            "platform": "Roblox", "handle": "gamer", "matched_by": "username",
        }},
        {"type": "social_profile", "value": "https://www.chess.com/member/gamer", "label": "Chess.com", "data": {
            "platform": "Chess.com", "email": "gamer@gmail.com", "matched_by": "email",
        }},
        {"type": "social_profile", "value": "https://api.chess.com/pub/player/gamer", "label": "Chess.com", "data": {
            "platform": "Chess.com", "handle": "gamer", "matched_by": "username",
        }},
        {"type": "breach", "value": "Chess.com", "label": "Chess.com", "data": {
            "provider": "XposedOrNot", "domain": "chess.com", "data_classes": ["Email addresses"],
        }},
    ]
    rels = [
        {"source": "gamer@gmail.com", "target": "https://www.chess.com/member/gamer", "type": "registered_on"},
        {"source": "gamer", "target": "https://www.roblox.com/users/123/profile", "type": "has_account_on"},
    ]
    matrix = build_app_matrix(entities, rels, primary_target="gamer@gmail.com", primary_target_type="email")
    by_svc = {row["service"]: row for row in matrix}
    assert "Google Play Games" in by_svc
    assert by_svc["Google Play Games"]["is_game"] is True
    assert by_svc["Google Play Games"]["play_games_oauth_required"] is True
    assert "gamer@gmail.com" in by_svc["Google Play Games"]["emails"]

    assert by_svc["Roblox"]["is_game"] is True
    assert by_svc["Roblox"]["account_status_label"] == "Same Username Account"
    assert "gamer" in by_svc["Roblox"]["usernames"]

    assert by_svc["Chess.com"]["breached"] is True
    assert by_svc["Chess.com"]["account_status_label"] == "Email + Username Account"
    assert "gamer@gmail.com" in by_svc["Chess.com"]["emails"]
    assert "gamer" in by_svc["Chess.com"]["usernames"]


def test_hide_exclude_correlation_and_delete_investigation():
    engine, TestingSession = _setup_test_db()
    try:
        with TestClient(app) as client:
            reg = client.post("/api/v1/auth/register", json={"email": "owner@example.com", "password": "CorrectHorse2026", "display_name": "Owner"})
            headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}

            i1 = client.post("/api/v1/investigations", headers=headers, json={"title": "Visible Alpha", "target_type": "domain", "target": "shared-test.org"}).json()["id"]
            i2 = client.post("/api/v1/investigations", headers=headers, json={"title": "Noise Beta", "target_type": "domain", "target": "shared-test.org"}).json()["id"]

            # Initially both appear and overlap in NL cross-investigation search
            listed = client.get("/api/v1/investigations", headers=headers).json()
            assert {x["id"] for x in listed["items"]} == {i1, i2}
            nl_before = client.post("/api/v1/search/nl", headers=headers, json={"query": "Show cross investigation overlap"}).json()
            assert len(nl_before["results"]) >= 1

            # Hide Beta & exclude from correlation
            patched = client.patch(f"/api/v1/investigations/{i2}", headers=headers, json={"is_hidden": True, "exclude_from_correlation": True})
            assert patched.status_code == 200
            assert patched.json()["is_hidden"] is True

            listed_after = client.get("/api/v1/investigations", headers=headers).json()
            assert [x["id"] for x in listed_after["items"]] == [i1]
            assert listed_after["hidden_count"] == 1

            listed_inc = client.get("/api/v1/investigations?include_hidden=true", headers=headers).json()
            assert {x["id"] for x in listed_inc["items"]} == {i1, i2}

            detail_alpha = client.get(f"/api/v1/investigations/{i1}", headers=headers).json()
            assert detail_alpha["ai_summary"]["correlations"]["cross_investigation_matches"] == []

            nl_after = client.post("/api/v1/search/nl", headers=headers, json={"query": "Show cross investigation overlap"}).json()
            assert nl_after["results"] == []

            # Permanently delete Beta
            deleted = client.delete(f"/api/v1/investigations/{i2}", headers=headers)
            assert deleted.status_code == 200 and deleted.json()["deleted"] is True
            assert client.get(f"/api/v1/investigations/{i2}", headers=headers).status_code == 404
    finally:
        app.dependency_overrides.clear()
        Base.metadata.drop_all(engine)
        engine.dispose()
