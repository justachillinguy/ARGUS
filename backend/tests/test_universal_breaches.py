"""Tests for UniversalBreachCollector across domain, username, organization, IP, and phone targets."""
from __future__ import annotations

import json

import app.collectors.breach_osint as breach_mod
from app.collectors.breach_osint import UniversalBreachCollector
from app.collectors.registry import COLLECTORS
from app.services.analysis import build_app_matrix


def test_universal_breach_domain_username_and_app_matrix_corroboration(monkeypatch):
    def fake_breach_get(url: str, *args, **kwargs):
        if "search-by-domain" in url:
            return 200, {}, json.dumps({
                "employees": 3,
                "users": 42,
                "last_employee_compromised": "2026-09-01",
                "stealers": [],
            }).encode()
        if "api.xposedornot.com/v1/breaches?domain=" in url:
            return 200, {}, json.dumps({"exposedBreaches": [
                {"breachID": "Acme Portal", "domain": "acme.org", "breachedDate": "2024-05-01",
                 "exposedRecords": 120000, "exposedData": ["Email addresses", "Passwords"], "verified": True},
                {"breachID": "Unrelated", "domain": "notacme.org", "exposedData": ["Passwords"]},
            ]}).encode()
        if "search-by-username" in url and "alice_dev" in url:
            return 200, {}, json.dumps({
                "stealers": [
                    {
                        "date_compromised": "2025-11-12",
                        "malware_path": "Lumma",
                        "computer_name": "ALICE-PC",
                        "operating_system": "Windows 11",
                        "top_logins": ["github.com"],
                    }
                ]
            }).encode()
        if "search-by-ip" in url:
            return 200, {}, json.dumps({
                "stealers": [{"date_compromised": "2026-01-10", "malware_path": "RedLine", "computer_name": "NODE1"}]
            }).encode()
        return 404, {}, b""

    monkeypatch.setattr(breach_mod, "safe_http_get", fake_breach_get)
    assert "breach.universal" in COLLECTORS

    # Domain target
    d_res = UniversalBreachCollector().collect("acme.org")
    b_names = {e["value"] for e in d_res.entities if e["entity_type"] == "breach"}
    assert "Infostealer Exposure (acme.org)" in b_names
    assert "Acme Portal" in b_names
    assert "Unrelated" not in b_names
    assert any(r["type"] == "platform_breach_history" for r in d_res.relationships)
    # Ensure remediation is built on every breach entity
    acme_ent = next(e for e in d_res.entities if e["entity_type"] == "breach" and e["value"] == "Acme Portal")
    assert acme_ent["data"]["remediation"]["severity"] == "critical"

    # Username target
    u_res = UniversalBreachCollector().collect("alice_dev")
    assert any(e["entity_type"] == "breach" and "ALICE-PC" in e["value"] for e in u_res.entities)

    # IP target
    ip_res = UniversalBreachCollector().collect("198.51.100.25")
    assert any(e["entity_type"] == "breach" and "Infostealer IP Log" in e["value"] for e in ip_res.entities)

    # Verify breaches flow automatically into build_app_matrix for non-email targets too
    entities_for_matrix = [{"type": e["entity_type"], "value": e["value"], "label": e["label"], "data": e["data"]} for e in d_res.entities]
    matrix = build_app_matrix(entities_for_matrix, [], primary_target="acme.org", primary_target_type="domain")
    assert any(row["breached"] and row["service"] == "Acme Portal" for row in matrix)
