# ARGUS 4.0 implementation audit — Search Fabric increment

**Status date:** 2026-12-07  
**Scope:** shared consent-gated public search, configured Search Fabric adapters, Provider Scout reuse, Dorks integration, persistence, and UI. This is an implementation audit, not a claim that all ARGUS 4.0 capabilities are complete.

## Implemented in this increment

- Authenticated API endpoints list provider configuration, execute searches, and read private owner-scoped run history/details. When an investigation ID is supplied, ownership is checked before outbound search.
- External queries are blocked unless the request explicitly confirms disclosure. The UI names that the query and filters go to selected providers. Dorks uses the same gate and SearXNG adapter.
- Optional configured SearXNG adapter calls its operator-specified `/search` JSON endpoint. It validates configuration, uses bounded safe HTTP GET, does not follow redirects, supports domain/language/region/time/safe-search/page filters, returns typed failures, and does not retry through another public instance. The instance must have JSON output enabled; configuration is reported, not health-probed. An operator may explicitly enable private-network access for their configured SearXNG host; this is not a caller-controlled URL.
- GitHub adapter uses unauthenticated public repository search only. It normalizes repository listing metadata and reports API/rate-limit failure. It does not search private repositories or use a user token.
- Auto planning selects GitHub only for repository/developer intent. It does not automatically use SearXNG because ARGUS cannot inspect a configured instance's upstream engines or determine whether they incur charges; other intents with Auto send no request until the user explicitly selects SearXNG and confirms the disclosure/cost warning. Paid Brave is listed as disabled and cannot be selected or automatically called because per-user spend ceilings are not implemented. Existing Scout's legacy Brave execution is also disabled; the key, if configured, is not used.
- Results are bounded and normalized; canonical URLs remove common tracking parameters, duplicates merge with provider/engine provenance, and provider overlap is not represented as independent corroboration. Search hits remain `search_index_reference`; ARGUS does not fetch or verify target pages in this workflow. Invalid/private/malformed result URLs are omitted.
- Search runs persist query, selected providers, filters, normalized results, plan/outcomes and count. History and detail are owner-scoped. Search execution is recorded in the audit log. This means query text is retained in the local ARGUS database after the user consents; operators should protect their database and backups accordingly.
- Provider Scout delegates GitHub/SearXNG discovery to Search Fabric, still persists recommendation-only candidates, and never executes discovered provider code. Candidate URLs are not fetched.
- Dorks UI retains compilation and manual search-link generation, and routes external execution through Search Fabric consent and provider outcomes.
- SearchFabricRun is an additive table created by the existing idempotent metadata migration path; no existing records or tables are reset.

## Safety, accuracy, and operational limits

- Provider configuration does not establish reachability, service health, legal permission, or successful upstream operation. SearXNG JSON support/settings and upstream engines are operator-dependent.
- GitHub anonymous API limits are external and can change; no quota is guaranteed. A 403/429 is surfaced without rotation.
- SearXNG may forward queries to its configured upstream search engines under that instance's policy. Its operator should disclose the privacy/retention implications before enabling use.
- Query consent is per request and not a blanket provider authorization. Search text, domains and filters can expose sensitive investigation intent to providers.
- Result relevance is a deterministic text/rank heuristic, not a confidence or identity score. Index date text is unverified, and multiple engines listing one publisher remain one source.
- This increment does not implement Playwright, general page fetching, crawling, social account operations, authenticated/private content access, user-specific provider credentials, spend ceilings, paid-provider execution, or a global provider health monitor.
- Browser rendering, Docker, Redis, and paid APIs remain unnecessary for basic ARGUS use. Running SearXNG itself is optional and its official container install does require Docker/Podman; existing deployments may be used instead.

## Focused regression coverage added

`backend/tests/test_search_fabric.py` covers URL/domain validation, duplicate merge and provenance, free-first planning, SearXNG query/filter parameters, GitHub normalization/pagination, configured safe-GET allowlists/redirect behavior, and Brave exclusion. `backend/tests/test_search_fabric_api.py` covers consent, persistence/history/detail, owner scoping and Dorks delegation using mocked results. Existing Provider Scout tests now assert Brave is disabled pending budget controls and test URL validation through the shared canonicalizer. Migration coverage confirms the new table is created without deleting an existing user record.

The completed test/build counts are recorded in `DEVELOPMENT_STATUS.md` after the current verification pass. The earlier 109-pass/1-fail result was from before the obsolete no-consent Dorks test was updated and before the new focused API tests were added; it is not presented as final verification.

## References

- SearXNG search API: <https://docs.searxng.org/dev/search_api.html> — JSON output is an instance setting and may not be enabled.
- SearXNG container installation: <https://docs.searxng.org/admin/installation-docker.html> — container deployment requires Docker or Podman; it remains optional to ARGUS.
- GitHub REST search: <https://docs.github.com/en/rest/search/search> — search-specific limits apply, and unauthenticated API rate limits are shared by source IP.
- GitHub REST rate limits: <https://docs.github.com/en/rest/using-the-rest-api/rate-limits-for-the-rest-api> — limits and secondary restrictions apply; no application-level quota guarantee is claimed.
