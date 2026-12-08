"""ARGUS Search Fabric: consent-gated, bounded, normalized public search.

Only explicitly selected, documented adapters make requests. Search-index hits are
references, not verified page observations or independent evidence sources.
"""
from __future__ import annotations

import ipaddress
import json
import re
from datetime import datetime, timezone
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from app.collectors.safe_http import SafeFetchError, safe_http_get, safe_http_get_configured
from app.core.config import settings

MAX_RESPONSE_BYTES = 1_500_000
TRACKING_KEYS = {"fbclid", "gclid", "dclid", "mc_cid", "mc_eid", "ref", "source"}
TOKEN_RE = re.compile(r"[a-z0-9]{2,}", re.I)


class SearchProviderError(Exception):
    def __init__(self, code: str, message: str, *, retryable: bool = False):
        self.code = code
        self.message = message
        self.retryable = retryable
        super().__init__(message)


def _safe_canonical_url(raw_url: str) -> tuple[str, str]:
    try:
        parts = urlsplit(raw_url.strip())
        if parts.scheme.lower() not in {"http", "https"} or not parts.hostname or parts.username or parts.password:
            raise ValueError
        hostname = parts.hostname.encode("idna").decode("ascii").lower().rstrip(".")
        if not hostname or any(ord(ch) < 33 for ch in hostname):
            raise ValueError
        if hostname in {"localhost", "localhost.localdomain"} or hostname.endswith((".localhost", ".local", ".internal", ".test", ".invalid")):
            raise ValueError
        try:
            address = ipaddress.ip_address(hostname)
        except ValueError:
            address = None
        if address is not None and not address.is_global:
            raise ValueError
        port = parts.port
        netloc = f"[{hostname}]" if ":" in hostname else hostname
        if port and not ((parts.scheme.lower() == "http" and port == 80) or (parts.scheme.lower() == "https" and port == 443)):
            netloc = f"{netloc}:{port}"
        path = parts.path or "/"
        query = []
        for key, value in parse_qsl(parts.query, keep_blank_values=True):
            lower = key.lower()
            if lower.startswith("utm_") or lower in TRACKING_KEYS:
                continue
            query.append((key, value))
        canonical = urlunsplit((parts.scheme.lower(), netloc, path, urlencode(sorted(query), doseq=True), ""))
        return canonical, hostname
    except (ValueError, UnicodeError):
        raise SearchProviderError("invalid_result_url", "Search provider returned a non-HTTP or malformed result URL.")


def _validate_domains(domains: list[str]) -> list[str]:
    output = []
    for raw in domains:
        domain = raw.strip().lower().rstrip(".")
        if domain.startswith("*."):
            domain = domain[2:]
        if not domain or len(domain) > 253:
            raise SearchProviderError("invalid_domain_filter", "A domain restriction was malformed.")
        try:
            ascii_domain = domain.encode("idna").decode("ascii")
            # Permit public IP filters only; SearXNG will query them as literal site terms.
            try:
                ip = ipaddress.ip_address(ascii_domain)
            except ValueError:
                ip = None
            if ip is not None and not ip.is_global:
                raise SearchProviderError("invalid_domain_filter", "Domain restrictions must use public addresses.")
            if ip is None:
                if any(not label or len(label) > 63 or label.startswith("-") or label.endswith("-") for label in ascii_domain.split(".")):
                    raise ValueError
                if not re.fullmatch(r"[a-z0-9.-]+", ascii_domain):
                    raise ValueError
        except SearchProviderError:
            raise
        except (UnicodeError, ValueError) as exc:
            raise SearchProviderError("invalid_domain_filter", "Domain restrictions must be public hostnames or global IP addresses.") from exc
        output.append(ascii_domain)
    return list(dict.fromkeys(output))


def _relevance(query: str, title: str, description: str, position: int, limit: int) -> float:
    terms = set(TOKEN_RE.findall(query.lower()))
    text_terms = set(TOKEN_RE.findall(f"{title} {description}".lower()))
    overlap = len(terms & text_terms) / max(1, len(terms))
    exact = 0.12 if len(query.strip()) > 3 and query.strip().lower() in f"{title} {description}".lower() else 0.0
    rank_prior = max(0.0, 1.0 - ((position - 1) / max(1, limit))) * 0.2
    return round(min(1.0, 0.68 * overlap + exact + rank_prior), 4)


def _normalize_hit(*, provider: str, query: str, item: dict, position: int, limit: int, retrieved_at: str) -> dict | None:
    raw_url = str(item.get("url") or item.get("html_url") or "")[:3000]
    if not raw_url:
        return None
    canonical, domain = _safe_canonical_url(raw_url)
    title = str(item.get("title") or item.get("full_name") or raw_url)[:500]
    description = str(item.get("description") or item.get("snippet") or "")[:3000]
    published_at = str(item.get("publishedDate") or item.get("published_at") or item.get("age") or "")[:100]
    engine = item.get("engine") or item.get("source") or provider
    engine_list = engine if isinstance(engine, list) else [engine]
    metadata = item.get("metadata") if isinstance(item.get("metadata"), dict) else {}
    score = _relevance(query, title, description, position, limit)
    return {
        "title": title, "url": raw_url, "canonical_url": canonical, "description": description,
        "provider": provider, "providers": [provider], "engine": str(engine_list[0])[:100],
        "engines": [str(value)[:100] for value in engine_list[:10]], "query": query,
        "search_position": position, "published_at": published_at or None,
        "relevance": score, "domain": domain, "language": str(item.get("language") or "")[:24] or None,
        "retrieved_at": retrieved_at, "verification_status": "search_index_reference",
        "indexed_by_providers": [provider], "independent_sources": 1,
        "metadata": metadata,
    }


def merge_rank_results(query: str, provider_results: list[tuple[str, list[dict]]], *, limit: int) -> list[dict]:
    """Merge duplicate URLs without implying that indexes are independent sources."""
    merged: dict[str, dict] = {}
    retrieved_at = datetime.now(timezone.utc).isoformat()
    for provider, items in provider_results:
        for position, item in enumerate(items, start=1):
            try:
                hit = _normalize_hit(provider=provider, query=query, item=item, position=position,
                                     limit=limit, retrieved_at=retrieved_at)
            except SearchProviderError:
                continue
            if hit is None:
                continue
            key = hit["canonical_url"]
            existing = merged.get(key)
            if existing is None:
                merged[key] = hit
                continue
            existing["providers"] = sorted(set(existing["providers"] + hit["providers"]))
            existing["indexed_by_providers"] = existing["providers"]
            existing["engines"] = sorted(set(existing["engines"] + hit["engines"]))
            existing["search_position"] = min(existing["search_position"], hit["search_position"])
            # Provider overlap confirms index coverage only; the publisher remains one source.
            existing["independent_sources"] = 1
            if hit["relevance"] > existing["relevance"]:
                for field in ("title", "description", "published_at", "language", "relevance"):
                    existing[field] = hit[field]
    ranked = sorted(merged.values(), key=lambda item: (-item["relevance"], item["search_position"], item["canonical_url"]))
    # Light source diversity: avoid a single domain occupying every top position when
    # other relevant domains exist, without changing the score or losing rank provenance.
    output: list[dict] = []
    deferred: list[dict] = []
    seen_domains: set[str] = set()
    for hit in ranked:
        if hit["domain"] in seen_domains:
            deferred.append(hit)
        else:
            output.append(hit)
            seen_domains.add(hit["domain"])
    output.extend(deferred)
    return output[:limit]


class SearXNGAdapter:
    provider_id = "searxng"
    paid = False

    def configured(self) -> bool:
        return bool(settings.searxng_url.strip())

    def search(self, query: str, filters: dict) -> list[dict]:
        base = settings.searxng_url.strip().rstrip("/")
        if not base:
            raise SearchProviderError("not_configured", "SearXNG is not configured.")
        parts = urlsplit(base)
        if parts.scheme not in {"https", "http"} or not parts.hostname or parts.username or parts.password or parts.query or parts.fragment:
            raise SearchProviderError("invalid_configuration", "SEARXNG_URL must be a trusted origin/path without credentials, query, or fragment.")
        if parts.scheme != "https" and not settings.searxng_allow_private_network:
            raise SearchProviderError("https_required", "SearXNG must use HTTPS unless private-network access is explicitly enabled.")
        try:
            host = parts.hostname.encode("idna").decode("ascii").lower().rstrip(".")
            port = parts.port or (443 if parts.scheme == "https" else 80)
        except (UnicodeError, ValueError) as exc:
            raise SearchProviderError("invalid_configuration", "SEARXNG_URL has an invalid host or port.") from exc
        domains = _validate_domains(filters.get("site_domains", []))
        scoped_query = query
        if domains:
            # SearXNG's documented search API passes query syntax through to its engines;
            # engine operators vary, so returned pages still require analyst verification.
            site_expr = " OR ".join(f"site:{domain}" for domain in domains)
            scoped_query = f"({site_expr}) {query}"
        language = filters.get("language", "")
        region = filters.get("region", "")
        locale = f"{language}-{region}" if language and region else language or (f"en-{region}" if region else "")
        params = {
            "q": scoped_query, "format": "json", "categories": "general", "pageno": str(filters.get("page", 1)),
            "safesearch": str(filters.get("safe_search", 1)),
        }
        if locale:
            params["language"] = locale
        if filters.get("time_range"):
            params["time_range"] = filters["time_range"]
        endpoint = f"{base}/search?{urlencode(params)}"
        private_hosts = [host] if settings.searxng_allow_private_network else []
        try:
            status, headers, body = safe_http_get_configured(
                endpoint, allowed_hosts=[host], allow_private_hosts=private_hosts,
                allowed_ports=(port,), headers={"Accept": "application/json"}, max_bytes=MAX_RESPONSE_BYTES,
            )
        except SafeFetchError as exc:
            raise SearchProviderError("network_error", "SearXNG request failed safe-network validation or transport.", retryable=True) from exc
        if status == 429:
            raise SearchProviderError("rate_limited", "SearXNG returned HTTP 429; no alternate instance was contacted.", retryable=True)
        if status != 200:
            raise SearchProviderError("upstream_error", f"SearXNG returned HTTP {status}; JSON may be disabled on this instance.", retryable=status >= 500)
        try:
            data = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise SearchProviderError("invalid_response", "SearXNG returned invalid JSON.") from exc
        results = data.get("results")
        if not isinstance(results, list):
            raise SearchProviderError("invalid_response", "SearXNG JSON is missing a results list.")
        return results[:filters.get("limit", 20)]


class GitHubRepositoriesAdapter:
    provider_id = "github"
    paid = False

    def configured(self) -> bool:
        return True

    def search(self, query: str, filters: dict) -> list[dict]:
        params = urlencode({"q": query, "sort": "updated", "order": "desc",
                           "page": filters.get("page", 1), "per_page": filters.get("limit", 20)})
        try:
            status, _, body = safe_http_get(
                f"https://api.github.com/search/repositories?{params}",
                {"Accept": "application/vnd.github+json", "User-Agent": "ARGUS-Search-Fabric/1.0"},
                max_redirects=0, max_bytes=MAX_RESPONSE_BYTES,
            )
        except SafeFetchError as exc:
            raise SearchProviderError("network_error", "GitHub repository search failed safe-network validation or transport.", retryable=True) from exc
        if status in {403, 429}:
            raise SearchProviderError("rate_limited", f"GitHub returned HTTP {status}; unauthenticated API limits may apply.", retryable=True)
        if status != 200:
            raise SearchProviderError("upstream_error", f"GitHub repository search returned HTTP {status}.", retryable=status >= 500)
        try:
            payload = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise SearchProviderError("invalid_response", "GitHub search returned invalid JSON.") from exc
        items = payload.get("items")
        if not isinstance(items, list):
            raise SearchProviderError("invalid_response", "GitHub response is missing an items list.")
        output = []
        for repo in items[:filters.get("limit", 20)]:
            license_info = repo.get("license") or {}
            output.append({
                "title": str(repo.get("full_name") or "GitHub repository")[:500],
                "url": str(repo.get("html_url") or "")[:3000],
                "description": str(repo.get("description") or "")[:3000],
                "language": str(repo.get("language") or "")[:24],
                "published_at": str(repo.get("pushed_at") or "")[:100],
                "engine": "GitHub REST repository search",
                "metadata": {
                    "stars": int(repo.get("stargazers_count") or 0),
                    "forks": int(repo.get("forks_count") or 0),
                    "open_issues": int(repo.get("open_issues_count") or 0),
                    "archived": bool(repo.get("archived")),
                    "license_spdx": str(license_info.get("spdx_id") or "unknown")[:80],
                    "owner": str((repo.get("owner") or {}).get("login") or "")[:100],
                    "topics": [str(value)[:80] for value in (repo.get("topics") or [])[:20]],
                },
            })
        return output


ADAPTERS = {"searxng": SearXNGAdapter(), "github": GitHubRepositoriesAdapter()}


def provider_catalog() -> list[dict]:
    return [
        {"id": "searxng", "name": "Self-hosted SearXNG", "configured": ADAPTERS["searxng"].configured(),
         "implementation": "working", "runtime_health": "not_checked", "cost_mode": "operator-hosted; upstream provider costs are unknown and may apply",
         "operations": ["general web search"], "supports": ["language", "region-via-locale", "domain restrictions", "date range", "safe search", "pagination"]},
        {"id": "github", "name": "GitHub Repository Search", "configured": True,
         "implementation": "working", "runtime_health": "not_checked", "cost_mode": "public REST API; unauthenticated limits apply",
         "operations": ["public repository search"], "supports": ["pagination"]},
        {"id": "brave", "name": "Brave Search API", "configured": False,
         "credential_present": bool(settings.brave_search_api_key),
         "implementation": "disabled pending enforceable budget controls", "runtime_health": "not_checked",
         "cost_mode": "disabled until per-user paid-provider spend ceilings are enforced; no query is sent",
         "operations": [], "supports": []},
    ]


def recommend_providers(query_kind: str, configured_provider_ids: list[str]) -> tuple[list[str], list[str]]:
    configured = set(configured_provider_ids)
    if query_kind in {"developer", "repository"} and "github" in configured:
        return ["github"], ["Developer/repository intent: use GitHub's documented repository search API."]
    if "searxng" in configured:
        return [], ["SearXNG upstream engines and costs are operator-defined and cannot be inspected; select it explicitly after reviewing its configuration. Auto sent no request."]
    return [], ["No compatible free-first Search Fabric provider is configured; no request was sent."]


def run_search(query: str, providers: list[str], filters: dict) -> dict:
    """Run selected configured providers only; never silently fall back or probe health."""
    filters = dict(filters)
    if filters.get("site_domains"):
        filters["site_domains"] = _validate_domains(filters["site_domains"])
    configured = [provider_id for provider_id, adapter in ADAPTERS.items() if adapter.configured()]
    if providers == ["auto"]:
        selected, explanations = recommend_providers(filters.get("query_kind", "general"), configured)
    else:
        selected = list(dict.fromkeys(providers))
        explanations = [f"Explicitly selected provider: {provider_id}." for provider_id in selected]
    outcomes = {}
    per_provider = []
    for provider_id in selected:
        adapter = ADAPTERS.get(provider_id)
        if adapter is None:
            outcomes[provider_id] = {"status": "unsupported", "code": "unsupported_provider", "message": "This adapter is not implemented."}
            continue
        try:
            items = adapter.search(query, filters)
            per_provider.append((provider_id, items))
            outcomes[provider_id] = {"status": "completed", "count": len(items), "retryable": False}
        except SearchProviderError as exc:
            outcomes[provider_id] = {"status": "unavailable", "code": exc.code, "message": exc.message, "retryable": exc.retryable}
    results = merge_rank_results(query, per_provider, limit=filters.get("limit", 20))
    if not selected:
        outcomes["search_fabric"] = {"status": "unavailable", "code": "no_cost_known_auto_provider", "message": "Auto found no cost-known compatible provider. Select SearXNG explicitly only after reviewing its upstream engines/costs, or use GitHub for repository intent; no request was sent."}
    limitations = [
        "Search-index references are leads; ARGUS has not fetched or verified the referenced pages.",
        "Multiple indexes listing one canonical URL count as one publisher/source, not independent evidence.",
    ]
    if "searxng" in selected:
        limitations.append("SearXNG upstream engine selection is operator-defined; ARGUS cannot verify whether those engines incur charges.")
    if filters.get("site_domains") and "github" in selected:
        limitations.append("Domain restrictions are applied to SearXNG queries only; GitHub repository search does not implement them.")
    return {"query": query, "query_kind": filters.get("query_kind", "general"), "plan": explanations,
            "selected_providers": selected, "provider_outcomes": outcomes, "results": results,
            "result_count": len(results), "verification_status": "search_index_reference",
            "limitations": limitations, "paid_spend_estimate_usd": 0.0,
            "paid_provider_fallback": False, "execution_mode": "selected adapters only"}
