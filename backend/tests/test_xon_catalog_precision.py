"""Public-catalog precision fixtures; all HTTP responses are synthetic."""
import json
import pytest
from app.services.xon_catalog import normalize_catalog
from app.collectors import email_osint


def row(identifier, domain="example.com", classes=None):
    return {"breachID": identifier, "domain": domain, "exposedData": classes or ["Email addresses", "Passwords"]}


def test_exact_domain_precision_and_recall():
    expected = {f"Breach-{i}" for i in range(75)}
    rows = [row(name) for name in sorted(expected)] + [row("False positive", "notexample.com"), row("Other", "example.com.invalid"), row("Breach-0")]
    matches, partial = normalize_catalog({"exposedBreaches": rows}, "EXAMPLE.COM.")
    assert {item["breach_id"] for item in matches} == expected
    assert partial and len(matches) == len(expected)
    assert matches[0]["data_classes"] == ["Email addresses", "Passwords"]


def test_catalog_empty_and_invalid_are_distinct():
    assert normalize_catalog({"exposedBreaches": []}, "example.com") == ([], False)
    with pytest.raises(ValueError):
        normalize_catalog({"status": "error"}, "example.com")


def test_public_catalog_documented_http_success_with_explicit_no_matches():
    no_matches = {"status": "Not Found", "message": "No breaches found for the provided criteria",
                  "exposedBreaches": None}
    assert normalize_catalog(no_matches, "example.com") == ([], False)
    with pytest.raises(ValueError):
        normalize_catalog({**no_matches, "status": "success"}, "example.com")
    with pytest.raises(ValueError):
        normalize_catalog({**no_matches, "message": "Service unavailable"}, "example.com")


def test_conflicting_duplicates_are_partial():
    data = {"exposedBreaches": [row("Same"), row("Same", classes=["Names"])]}
    matches, partial = normalize_catalog(data, "example.com")
    assert len(matches) == 1 and partial


def test_documented_xon_negative_and_boolean_normalization(monkeypatch):
    def fixture(url, *_a, **_kw):
        if "breach-analytics" in url:
            return 200, {}, json.dumps({"ExposedBreaches": None, "BreachesSummary": {"site": ""}}).encode()
        return 404, {}, b""
    monkeypatch.setattr(email_osint, "safe_http_get", fixture)
    result = email_osint.EmailBreachCollector().collect("fixture@example.com")
    assert result.evidence[0]["normalized"]["provider_outcomes"]["XposedOrNot"] == "no_match_reported"
    assert email_osint._provider_bool("Yes") is True
    assert email_osint._provider_bool("No") is False
    assert email_osint._provider_bool("Unknown") is None


def test_catalog_remediation_is_conditional():
    from app.services.breach_intel import build_breach_remediation
    records, _ = normalize_catalog({"exposedBreaches": [row("Fixture")]}, "example.com")
    advice = build_breach_remediation(records[0])
    assert "does not establish" in advice["reality_note"]
    assert not advice["removal_channels"]
    assert all(action.startswith("If you had an affected account") for action in advice["immediate_actions"])
