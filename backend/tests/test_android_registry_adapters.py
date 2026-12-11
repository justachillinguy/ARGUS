import ipaddress

import pytest
from fastapi import HTTPException

from app.services import android_registry_adapters as lookup
from app.services import android_runtime as runtime


def test_domain_metadata_redacts_contacts_and_path(monkeypatch):
    collected = []

    def fixture(endpoint, params, accept, **kwargs):
        collected.append((endpoint, params))
        return {"objectClassName": "domain", "ldhName": "EXAMPLE.ORG", "status": ["active"],
                "entities": [{"vcardArray": ["private contact"]}],
                "events": [{"eventAction": "registration", "eventDate": "1995-08-31T04:00:00Z"}]}

    monkeypatch.setattr(runtime, "_provider_json", fixture)
    _, _, facts, _ = lookup.domain_record("url", "https://www.example.org/page?secret=fixture")
    assert collected == [("https://rdap.publicinterestregistry.org/rdap/domain/example.org", {})]
    assert facts["Registration"] == "1995-08-31T04:00:00Z"
    assert facts["Registration applies to"] == "example.org"
    assert "private contact" not in repr(facts)
    assert lookup.domain_root("domain", "example.dev") is None


def test_bootstrap_does_not_follow_unapproved_urls(monkeypatch):
    calls = []

    def bootstrap(endpoint, *args, **kwargs):
        calls.append(endpoint)
        return {"services": [[["8.0.0.0/8"], ["https://unrelated.invalid/rdap/"]]]}

    monkeypatch.setattr(runtime, "_provider_json", bootstrap)
    with pytest.raises(runtime.ProviderUnavailable) as error:
        lookup.ip_record("8.8.8.8")
    assert error.value.reason == "registry_unavailable"
    assert calls == ["https://data.iana.org/rdap/ipv4.json"]
    assert lookup._registries({"services": [[["8.0.0.0/8"], ["https://rdap.arin.net/registry/"]],
                                            [["8.8.0.0/16"], ["https://unrelated.invalid/"]]]},
                              ipaddress.ip_address("8.8.8.8")) == []


def test_repository_rejects_mismatched_response_and_non_slug(monkeypatch):
    queries = []

    def fixture(endpoint, *args, **kwargs):
        queries.append(endpoint)
        return {"full_name": "other/repo", "private": False, "visibility": "public"}

    monkeypatch.setattr(runtime, "_provider_json", fixture)
    with pytest.raises(HTTPException):
        lookup.repository_record("owner/..")
    assert not queries
    with pytest.raises(runtime.ProviderUnavailable):
        lookup.repository_record("owner/repo")
    assert queries == ["https://api.github.com/repos/owner/repo"]
