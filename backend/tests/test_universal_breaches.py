"""Regression fixtures for exact service history and provider disclosure."""
import json

import pytest

from app.collectors import breach_osint
from app.collectors.breach_osint import UniversalBreachCollector
from app.collectors.registry import COLLECTORS
from app.services.analysis import build_app_matrix


def test_catalog_is_exact_domain_and_only_transmits_hostname(monkeypatch):
    def fixture(url, *_args, **_kwargs):
        assert url == breach_osint.XON_CATALOG + "?domain=acme.org"
        return 200, {}, json.dumps({"exposedBreaches": [
            {"breachID": "Acme Portal", "domain": "acme.org", "breachedDate": "2024-05-01",
             "exposedRecords": 120000, "exposedData": ["Email addresses", "Passwords"], "verified": True},
            {"breachID": "Unrelated", "domain": "notacme.org", "exposedData": ["Passwords"]},
        ]}).encode()

    monkeypatch.setattr(breach_osint, "safe_http_get", fixture)
    result = COLLECTORS["breach.universal"].collect("https://acme.org/private?token=redacted")
    assert [item["value"] for item in result.entities] == ["Acme Portal"]
    incident = result.entities[0]["data"]
    assert incident["date"] == "2024-05-01"
    assert incident["remediation"]["severity"] == "critical"
    assert result.relationships[0]["type"] == "platform_breach_history"
    assert result.relationships[0]["verification_status"] == "third_party_reported"
    assert result.relationships[0]["evidence_indexes"] == [0]
    assert result.evidence[0]["normalized"]["matching_method"] == "exact_service_domain"
    observation = result.evidence[-1]["normalized"]
    assert observation["target"] == "acme.org"
    assert observation["provider_outcome"] == "partial"
    matrix = build_app_matrix(
        [{**result.entities[0], "type": "breach"}], [], primary_target="acme.org", primary_target_type="domain",
    )
    assert any(row["breached"] and row["service"] == "Acme Portal" for row in matrix)


@pytest.mark.parametrize("target", ["fixture@example.org", "a_handle", "192.0.2.24", "+15555550199"])
def test_account_and_non_domain_inputs_never_call_the_catalog(monkeypatch, target):
    monkeypatch.setattr(breach_osint, "safe_http_get", lambda *_a, **_kw: pytest.fail("unexpected network call"))
    result = UniversalBreachCollector().collect(target)
    assert result.metadata["provider_outcome"] == "unsupported"
    assert not result.evidence


@pytest.mark.parametrize(("status", "body", "outcome"), [
    (200, b'{"exposedBreaches":[]}', "no_match_reported"),
    (429, b'', "rate_limited"),
    (502, b'', "provider_error"),
    (200, b'{"invalid":true}', "provider_error"),
])
def test_no_reported_match_is_distinct_from_failed_checks(monkeypatch, status, body, outcome):
    monkeypatch.setattr(breach_osint, "safe_http_get", lambda *_a, **_kw: (status, {}, body))
    result = UniversalBreachCollector().collect("acme.org")
    assert result.evidence[0]["normalized"]["provider_outcome"] == outcome
    assert not result.entities
