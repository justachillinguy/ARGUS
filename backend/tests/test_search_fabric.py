import json
from urllib.parse import parse_qs, urlsplit

import pytest

from app.collectors.safe_http import SafeFetchError, safe_http_get_configured
from app.core.config import settings
from app.services import search_fabric


def test_url_canonicalization_removes_trackers_keeps_meaningful_query_and_domain():
    canonical, domain = search_fabric._safe_canonical_url(
        "HTTPS://Example.COM:443/story?id=42&utm_source=feed&lang=en#comments"
    )
    assert canonical == "https://example.com/story?id=42&lang=en"
    assert domain == "example.com"
    with pytest.raises(search_fabric.SearchProviderError):
        search_fabric._safe_canonical_url("http://127.0.0.1/admin")
    with pytest.raises(search_fabric.SearchProviderError):
        search_fabric._safe_canonical_url("javascript:alert(1)")


def test_domain_filters_reject_private_and_malformed_values():
    assert search_fabric._validate_domains(["*.Example.com", "docs.example.net"]) == ["example.com", "docs.example.net"]
    with pytest.raises(search_fabric.SearchProviderError):
        search_fabric._validate_domains(["127.0.0.1"])
    with pytest.raises(search_fabric.SearchProviderError):
        search_fabric._validate_domains(["bad..example"])


def test_duplicate_indexes_merge_without_claiming_independent_evidence():
    first = [{"url": "https://example.com/post?utm_campaign=one", "title": "Public account post",
              "description": "A sample public post about robotics.", "engine": ["google"]}]
    second = [{"url": "https://EXAMPLE.com/post", "title": "Public account post",
               "description": "A sample public post about robotics.", "engine": ["brave"]}]
    results = search_fabric.merge_rank_results("public account post", [("searxng", first), ("searxng", second)], limit=10)
    assert len(results) == 1
    assert results[0]["providers"] == ["searxng"]
    assert results[0]["engines"] == ["brave", "google"]
    assert results[0]["independent_sources"] == 1
    assert results[0]["verification_status"] == "search_index_reference"


def test_auto_plan_selects_github_for_repo_intent_and_never_selects_paid_adapter():
    providers, reasons = search_fabric.recommend_providers("repository", ["github", "searxng"])
    assert providers == ["github"]
    assert "repository" in reasons[0].lower()
    providers, reasons = search_fabric.recommend_providers("general", ["github"])
    assert providers == []
    assert "no request was sent" in reasons[0]
    providers, reasons = search_fabric.recommend_providers("general", ["searxng"])
    assert providers == []
    assert "costs are operator-defined" in reasons[0]
    assert "Auto sent no request" in reasons[0]


def test_searxng_api_parameters_and_site_restriction(monkeypatch):
    monkeypatch.setattr(settings, "searxng_url", "https://search.example.org/searx")
    monkeypatch.setattr(settings, "searxng_allow_private_network", False)
    calls = []
    monkeypatch.setattr(search_fabric, "safe_http_get_configured", lambda url, **kwargs: (
        calls.append((url, kwargs)) or (200, {"content-type": "application/json"}, json.dumps({"results": [
            {"url": "https://docs.example.org/howto?utm_source=x", "title": "Public profile documentation",
             "content": "public profile provider documentation", "engines": ["wikipedia", "brave"],
             "publishedDate": "2026-12-01", "language": "en"},
        ]}).encode())
    ))
    result = search_fabric.run_search("public profile", ["searxng"], {
        "query_kind": "social", "site_domains": ["docs.example.org"], "language": "en", "region": "PT",
        "time_range": "month", "safe_search": 2, "page": 2, "limit": 10,
    })
    assert result["provider_outcomes"]["searxng"]["status"] == "completed"
    assert result["results"][0]["domain"] == "docs.example.org"
    assert result["results"][0]["verification_status"] == "search_index_reference"
    params = parse_qs(urlsplit(calls[0][0]).query)
    assert "site:docs.example.org" in params["q"][0]
    assert params["language"] == ["en-PT"]
    assert params["time_range"] == ["month"]
    assert params["safesearch"] == ["2"]
    assert params["pageno"] == ["2"]
    assert calls[0][1]["allow_private_hosts"] == []


def test_github_adapter_normalizes_repository_metadata_and_pagination(monkeypatch):
    calls = []
    payload = {"items": [{
        "full_name": "example/public-research", "html_url": "https://github.com/example/public-research",
        "description": "Public social profile research client", "language": "Python",
        "pushed_at": "2026-12-01T00:00:00Z", "stargazers_count": 42, "forks_count": 3,
        "open_issues_count": 2, "archived": False, "license": {"spdx_id": "MIT"},
        "owner": {"login": "example"}, "topics": ["osint"],
    }]}
    monkeypatch.setattr(search_fabric, "safe_http_get", lambda url, headers, **kwargs: (
        calls.append((url, headers, kwargs)) or (200, {}, json.dumps(payload).encode())
    ))
    result = search_fabric.run_search("public social profile", ["github"], {"query_kind": "repository", "page": 3, "limit": 10})
    assert result["provider_outcomes"]["github"]["status"] == "completed"
    hit = result["results"][0]
    assert hit["title"] == "example/public-research"
    assert hit["metadata"]["stars"] == 42
    assert hit["metadata"]["license_spdx"] == "MIT"
    assert parse_qs(urlsplit(calls[0][0]).query)["page"] == ["3"]
    assert "Authorization" not in calls[0][1]


def test_safe_configured_get_blocks_unlisted_hosts_and_redirects_are_not_followed(monkeypatch):
    calls = []
    monkeypatch.setattr("app.collectors.safe_http.resolve_public", lambda host, **kwargs: ["93.184.216.34"])
    monkeypatch.setattr("app.collectors.safe_http._safe_http_request_once", lambda *args, **kwargs: calls.append((args, kwargs)) or (302, {"location": "https://other.example"}, b""))
    status, headers, _ = safe_http_get_configured("https://search.example.org/search?q=x", allowed_hosts=["search.example.org"])
    assert status == 302 and "location" in headers
    assert len(calls) == 1
    with pytest.raises(SafeFetchError):
        safe_http_get_configured("https://not-allowed.example/", allowed_hosts=["search.example.org"])


def test_paid_brave_is_catalogued_but_not_selectable_or_automatically_used(monkeypatch):
    monkeypatch.setattr(settings, "brave_search_api_key", "configured-but-no-budget-adapter")
    entry = next(provider for provider in search_fabric.provider_catalog() if provider["id"] == "brave")
    assert entry["configured"] is False
    assert entry["runtime_health"] == "not_checked"
    assert "spend ceilings" in entry["cost_mode"]
    result = search_fabric.run_search("generic query", ["auto"], {"query_kind": "general", "limit": 5})
    assert "brave" not in result["selected_providers"]
    assert result["paid_provider_fallback"] is False


def test_auto_never_calls_configured_searxng_when_upstream_cost_is_unknown(monkeypatch):
    monkeypatch.setattr(settings, "searxng_url", "https://search.example.org")
    monkeypatch.setattr(search_fabric, "safe_http_get_configured", lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("SearXNG must require explicit selection")))
    result = search_fabric.run_search("public name query", ["auto"], {"query_kind": "username", "limit": 5})
    assert result["selected_providers"] == []
    assert result["provider_outcomes"]["search_fabric"]["code"] == "no_cost_known_auto_provider"
    assert "costs are operator-defined" in result["plan"][0]
