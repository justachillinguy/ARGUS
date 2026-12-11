"""Regression fixtures for provider outcomes and false app associations."""
import json

from app.collectors import email_osint as email
from app.collectors import apps_osint as apps
from app.services import android_listing_adapters as listings
from app.services import android_runtime as runtime


def test_xon_preserves_all_returned_records_without_hibp(monkeypatch):
    def fetch(url, *_args, **_kwargs):
        assert "haveibeenpwned" not in url
        if "breach-analytics" in url:
            rows = [{"breach": f"Fixture-{i}", "xposed_data": "Emails"} for i in range(75)]
            return 200, {}, json.dumps({"ExposedBreaches": {"breaches_details": rows}}).encode()
        return 404, {}, b""
    monkeypatch.setattr(email, "safe_http_get", fetch)
    result = email.EmailBreachCollector().collect("fixture@example.com")
    assert len(result.entities) == 75
    data = result.evidence[0]["normalized"]
    assert data["breach_count"] == 75
    assert data["provider_outcomes"]["XposedOrNot"] == "matches_reported"


def test_xon_rate_limit_is_not_a_negative_result(monkeypatch):
    monkeypatch.setattr(email, "safe_http_get", lambda *_a, **_kw: (429, {}, b""))
    result = email.EmailBreachCollector().collect("fixture@example.com")
    assert result.evidence[0]["normalized"]["provider_outcomes"]["XposedOrNot"] == "rate_limited"
    assert any("unknown" in warning for warning in result.warnings)


def test_xon_malformed_payload_is_not_a_negative_result(monkeypatch):
    monkeypatch.setattr(email, "safe_http_get", lambda *_a, **_kw: (200, {}, b'{"error":"unavailable"}'))
    result = email.EmailBreachCollector().collect("fixture@example.com")
    assert result.evidence[0]["normalized"]["provider_outcomes"]["XposedOrNot"] == "provider_error"
    assert not result.entities


def test_email_is_not_a_publisher_identifier(monkeypatch):
    def fail(*_args, **_kwargs):
        raise AssertionError("Email must not trigger domain-prefix app search")
    monkeypatch.setattr(apps, "lookup_public_app", fail)
    result = apps.AppStoreCollector().collect("fixture@gmail.com")
    assert not result.entities and not result.relationships
    assert result.warnings


def test_android_mismatched_apple_result_is_partial(monkeypatch):
    monkeypatch.setattr(runtime, "_provider_json", lambda *_a, **_kw: {
        "resultCount": 1, "results": [{"kind": "software", "trackId": 999}]
    })
    _, _, facts, partial = listings.apple_listing("appstore:123")
    assert partial
    assert facts["Software listing found"] is False
    assert "Note" in facts


def test_android_asset_links_limits_are_explicit(monkeypatch):
    rows = [{"source": {"web": {"site": "https://example.com"}},
             "relation": listings._RELATION,
             "target": {"androidApp": {"packageName": f"com.example.app{i}"}}}
            for i in range(33)]
    monkeypatch.setattr(runtime, "_provider_json", lambda *_a, **_kw: {"statements": rows})
    _, _, facts, partial = listings.asset_links("example.com")
    assert partial
    assert len(facts["Android App Links packages"]) == 32
    assert "Note" in facts
