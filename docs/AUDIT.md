# ARGUS Repository Audit

> **Snapshot note:** this repository audit describes the earlier `ac6b605` baseline, not every subsequent change in the current checkout. For current verified test results and staged end-to-end acceptance, see [PRODUCT_COMPLETION_CHECKLIST.md](PRODUCT_COMPLETION_CHECKLIST.md) and [FIRST_RELEASE_AUDIT.md](FIRST_RELEASE_AUDIT.md). Later task leases and persisted event replay are documented in the current feature inventory; SSE live delivery remains process-local.

**Audit date:** 2026-12-07  
**Branch baseline:** `main` at `ac6b605f7efc9980dfa3f0fef9fafe0a93360782`  
**Scope:** complete tracked application source, test suites, configuration, deployment files, and current documentation. The audit inspected the directory tree, route declarations, model/schema classes, collector registry, settings references, queue/cache/event flow, frontend routes/pages, and existing documentation. No live third-party provider lookups were made.

## Executive assessment

ARGUS is an existing local-first OSINT application, not a blank prototype. It has a substantial catalog of fixed, public-source collectors; a FastAPI API; a SQLAlchemy persistence model for investigations, evidence, tasks and relationships; a React/TypeScript user interface; a persisted planning/task workflow; owner-consented Google integrations; and automated tests.

The main quality gap is **truthful operational status and consistent orchestration**, not a lack of module names. Several pages and metadata imply health/availability that has not been probed. The provider registry is a curated static collector registry, not a dynamic search or external-tool discovery system. The runner is invoked through FastAPI background tasks and executes synchronous collector calls serially; the configured concurrency limit is not used. The event broker is process-local. These constraints make the current product suitable for a single-instance analyst workflow, not a distributed autonomous investigation service.

## Repository and stack

| Layer | Current implementation | Important files |
|---|---|---|
| Frontend | React 18, TypeScript, Vite, React Router, TanStack Query, Zustand, React Flow, Lucide | `frontend/src/App.tsx`, `pages/`, `components/`, `lib/api.ts`, `styles.css` |
| API | FastAPI, Pydantic 2 request schemas, bearer JWT auth | `backend/app/main.py`, `schemas.py`, `core/security.py` |
| Persistence | SQLAlchemy 2; SQLite by default, PostgreSQL option; in-repository idempotent schema migration plus Alembic files | `models.py`, `core/database.py`, `core/migrations.py`, `backend/alembic/` |
| Collection | 38 registered `Collector` instances in a hardcoded registry; `requests`, dnspython, Pillow, phonenumbers, cryptography | `collectors/registry.py`, `collectors/base.py`, `collectors/safe_http.py` |
| Orchestration | SQL-backed task records, budgets, deduplication, retry, TTL cache; launched through FastAPI `BackgroundTasks` | `services/planner.py`, `services/runner.py` |
| Evidence/analysis | Entities, relationships, provenance-bearing evidence, resolution, contradictions, snapshots, reporting, graph services | `services/correlation.py`, `resolution.py`, `contradictions.py`, `analysis.py`, `graph_engine.py`, `reporting.py` |
| AI/plugin integrations | Environment-configured Anthropic/OpenAI-compatible/Ollama calls; prompt/task workflow; plugin manifest and subprocess worker | `services/ai_mode.py`, `mcp_server.py`, `services/plugins.py` |
| Deployment | Single API/static frontend process, Docker Compose/PostgreSQL option, nginx configuration, Termux install | `Dockerfile`, `docker-compose.yml`, `nginx/`, `install.sh` |

## Surface area observed

- 38 collector instances are registered. A type-count over those registrations gives: domain 14, URL 5, IP 7, ASN 1, hash 1, certificate 1, email 10, username 10, organization 5, name 7, phone 2, GAIA-shaped input 2, crypto 1, image 1. These are **collector/type associations**, not counts of independent upstream providers.
- Static AST inspection found 105 route decorator declarations in `main.py`. This includes stacked aliases/repeated declarations and the SPA fallback, so it is not a count of unique OpenAPI operations. Most HTTP route logic is concentrated in `main.py` rather than separate routers.
- The SQLAlchemy schema covers users, OAuth state/connections, investigations and targets, entities, relationships, evidence, tasks, module runs, cache, resolution, contradictions, hypotheses, temporal snapshots/events, collections, annotations, saved searches, plugins, audit, summaries, AI prompts and ingested intelligence/attributes.
- Existing documentation is broad, but several documents have dated counts, historical notes and overlapping roadmap/audit content. `FEATURE_INVENTORY.md` is retained as the status index; this audit is the current limitations baseline.

## Existing collector inventory

Module IDs below were read from the live static registry, not inferred from marketing copy.

| Area | Registered module IDs | Assessment |
|---|---|---|
| Domain, web, URL, IP, network | `domain.dns`, `domain.rdap`, `domain.ct`, `domain.tls`, `web.metadata`, `web.social`, `web.footprint`, `web.url`, `network.rdap`, `ip.geolocation`, `ip.internetdb`, `ip.ports`, `network.asn` | Implemented collectors with public-source/availability and freshness limitations. `ip.ports` is explicitly `active_light`; it must remain opt-in and scope constrained. |
| Threat, hash, certificate, vulnerability | `threat.intel`, `threat.hash`, `cert.ct`, `threat.vuln_intel` | Fixed feeds/endpoints; some functions need optional credentials or quota. A successful configuration is not a health check. |
| Email and exposure | `email.dns`, `email.breaches`, `email.platforms`, `breach.universal` | Multiple public feeds and email/platform checks; HIBP is optional-key gated. Provider responses may be inconclusive or rate-limited. Never infer account ownership from domain/MX or handle coincidence. |
| Username/social/name | `username.platforms`, `username.connections`, `social.deep_extract`, `web.mentions`, `social.search`, `name.identity` | Curated checks and hand-maintained public extractors; not dynamic provider discovery. Results can be blocked, incomplete or stale; no authenticated/private account access. |
| GitHub and apps | `github.deep`, `apps.google_ecosystem`, `apps.store` | Public API/search and store/catalog lookups. Catalog/listing presence is not proof of target ownership. |
| Google | `google.gaia`, `google.assetlinks`, `google.drive` | Public/limited lookups with numeric-ID safeguards. Separate owner-bound OAuth capabilities exist for verified profile, Play Games `players.get(me)`, Calendar and Workspace customer metadata under their respective authorization requirements. |
| Dorks and public web | `dorks.osint_search`, `web.discovery` | Passive search/index pivots only; indexed findings must not be conflated with verified accessibility. There is no general search-provider broker or automatic third-party tool discovery. |
| Organization/phone/crypto/image | `org.public_profile`, `phone.intel`, `crypto.blockchain`, `image.metadata` | Implemented/partial public metadata. Phone prefix/region does not establish current owner/location. Image reverse-search capability is not a guaranteed provider API. |

## Verification performed

| Check | Result |
|---|---|
| Backend baseline suite before audit fixes | `backend/.venv/bin/pytest -q --disable-warnings`: **88 passed, 1 warning** (historical baseline) |
| Frontend dependency installation | `npm ci --no-audit --no-fund`: successful; one upstream package deprecation notice |
| Frontend tests | Historical audit: 13 across 2 files; current worktree: **14 passed** across 3 files |
| Frontend typecheck/production build | `npm run build`: successful; Vite emits the existing >500 kB chunk-size advisory |
| Live third-party checks | Not run; provider uptime, quotas, current markup and real account findings are therefore unverified |
| Browser workflow | Component tests and build run; no end-to-end browser automation or cross-device visual QA is configured in this repository |

The initial implementation audit's first test invocation could not run because that workspace had no Python test dependencies. In the subsequent audit follow-up, collector metadata and cache freshness were corrected; that historical checkpoint passed 90 backend tests and 13 frontend tests. On the current branch, the new username and contextual-query work adds tests: **97 backend tests passed (1 warning)** and **14 frontend tests passed across 3 files**; typecheck/production build succeeded. The current build still has the known >500 kB chunk advisory. `npm ci` reported 8 dependency advisories (4 moderate, 2 high, 2 critical); no force-upgrade was attempted. No live provider/search lookups were run.

## Findings: strengths worth preserving

1. **Evidence-first persistence exists.** Evidence records carry source IDs/names/URLs, timestamps, confidence, reliability, verification tier, freshness and hashes. Relationships record explanation and inferred/observed metadata.
2. **Investigation ownership and auth are implemented.** Most investigation endpoints use the signed-in owner filter; admin-only user management and audit endpoints exist.
3. **SSRF protections are centralized for GET.** `safe_http.py` bounds time/body size and validates public destinations/redirects. This should remain the default for provider networking.
4. **Google owner OAuth is appropriately bounded.** It uses PKCE, encrypted tokens, matching verified owner email, explicit authorization and supported owner-only API surfaces. Do not replace it with operator tokens or undocumented endpoints.
5. **Privacy and confidence corrections already exist.** App listings are not account proof; email results are differentiated; password material is excluded; phone location limitations are stated.
6. **Tests exercise meaningful backend behavior.** The current suite is 90 tests, including SSRF, auth, correlations, provider parsing, cache freshness, Google OAuth, portability and the opt-in port-check default.

## Findings: defects and architectural gaps

### P0 — Correctness and truthful status (first two items resolved in this audit follow-up)

- **Resolved:** `Collector.metadata()` previously reported every registered collector as `available` and claimed generic `collect`/`pivot` operations. It now distinguishes implementation/configuration from `runtime_health="not_checked"`, reports `collect` only, and exposes owner-scoped recent run summaries. Optional ABUSE.ch/NVD keys are modeled as optional rather than required.
- **Partially resolved:** Provider integration metadata now explicitly includes `runtime_health="not_checked"` and no fake health-check timestamp; the UI no longer labels all registered modules “active.” Some integration `configured`/`status` fields remain static configuration descriptions and are not measured uptime.
- **Resolved:** Cache reads now carry original cache fetch/expiration timestamps into persistence. Cached retrievals preserve `collected_at` and derive freshness from the original observation; a genuinely repeated live identical fetch refreshes that observation. Regression tests cover cached and live-identical paths.
- **Resolved:** unused `MAX_CONCURRENT_MODULES` and `GOOGLE_MAPS_API_KEY` controls were removed from runtime settings and environment samples. `app_name` remains an unused internal setting and is not operator-configurable.
- **Resolved:** light TCP port checks are disabled by default and require explicit backend opt-in; regression coverage verifies that default configuration opens no sockets.

### P1 — Reliability, security and operations

- The runner executes synchronous collectors one task at a time inside an in-process FastAPI background task. DB task rows provide recovery metadata but do not make FastAPI `BackgroundTasks` a durable worker system; concurrency/race behavior across multiple API processes is not solved.
- The SSE event bus retains bounded history in process memory only. Events do not survive restart and are not shared between multiple workers. Subscriber backpressure and cleanup need tests.
- Provider cache keys are based on module and normalized target, and cache entries are global rather than scoped by user/consent context. This is acceptable only for public, non-user-specific collector output; owner-private collection must never enter this cache.
- Fixed-host `requests.post` call sites bypass the common safe HTTP policy. They are not arbitrary URL SSRF paths today, but timeout/response-size/retry observability is inconsistent. Centralize a guarded POST helper before accepting dynamic destinations.
- No application-wide structured logging, rate limiting on auth/API endpoints, metrics endpoint, secret vault, retention scheduler, or documented backup/restore validation was found.
- Plugin subprocess isolation is not an OS sandbox. It is not equivalent to seccomp/container isolation.

### P2 — Product capability gaps

- The provider registry is a hardcoded 38-collector map. There is no safe dynamic source discovery, approved provider/capability schema, provider prioritization/fallback policy, or health-check/test-connection service. Do not auto-execute arbitrary discovered websites.
- The UI has workspace pages and provider/module status, but no persisted settings center for search-provider, social, AI, privacy, retention or execution policies. Credentials are server environment values and must remain server-side.
- Social intelligence is curated and best-effort, not uniform across platforms. There is no capability-complete adapter for every named platform, and no general story lookup adapter. A blocked/unavailable response must remain unavailable, not be replaced with a different content type.
- AI mode includes analyst calls and approval-oriented task prompts. It is not the bounded, autonomous multi-agent execution system described in the request. A future agent loop needs explicit time/call/cost/concurrency budgets and human gates.
- Dashboard metrics are database-backed, but provider health, current job queue depth, latency/failure trends and live search activity are not established as real system health data.
- CSV/JSON/HTML/Markdown/PDF routes exist; PDF is a small custom text PDF renderer and is not a styled, paginated professional report engine. Validate report redaction and formula-injection protection on every export.
- Frontend has three Vitest files (15 test cases) and no configured browser E2E/visual regression suite. Workspace, settings, provider failure states and the full run lifecycle need workflow coverage.

## Existing environment configuration

Secrets are loaded by backend `pydantic-settings` and are not supposed to be sent to the browser. The inspected settings include:

- Runtime: `ENVIRONMENT`, `SECRET_KEY`, `DATABASE_URL`, `ACCESS_TOKEN_MINUTES`, `CORS_ORIGINS`.
- Network/collection: `REQUEST_TIMEOUT_SECONDS`, `MAX_HTTP_RESPONSE_BYTES`, `MAX_IMAGE_UPLOAD_BYTES`, `ENABLE_ACTIVE_PORT_CHECKS` (defaults to `false`; light TCP checks require explicit opt-in).
- Optional providers: `HIBP_API_KEY`, `NVD_API_KEY`, `OTX_API_KEY`, `ABUSECH_AUTH_KEY`.
- Google: owner OAuth client ID/secret/redirect/encryption key; legacy Play/GHunt token fields are informational and not used for unsupported endpoints. The unused Maps key setting was removed.
- AI: OpenAI-compatible URL/key/model, Anthropic URL/key/model, Ollama URL/model.

There are no search-provider API-key settings for Google/Bing/Brave. `CORS_ORIGINS` and `ACCESS_TOKEN_MINUTES` are defined in settings but should be checked against the deployment samples before being advertised as operator-tunable.

## Known broken/incomplete behavior to prioritize

1. Track per-provider execution error details and explicit, rate-limited health probes; current runtime health remains `not_checked` unless such a probe is implemented.
2. Make the SQL queue's supported single-worker contract explicit; don't imply concurrency or multi-worker durability.
3. Expose sanitized provider/run errors without logging secrets or raw sensitive content.
4. Keep source discovery as recommendation-only until an approved adapter has passed domain, schema, timeout, terms/privacy and security checks.
5. Remove the unused internal `app_name` setting if it remains unused; inert concurrency and Maps API-key options have been removed.
6. Add E2E tests for first-run auth → create investigation → queue task → progress → evidence/report and mobile workspace navigation.

## Supplemental repository review and current branch implementation

The reference repository `divinelabio/argus` was inspected (including its `argus/modules` catalog and MIT `LICENSE`, copyright Jasonxtn, 2025). It is a separate CLI-oriented module runner with a large catalog spanning passive and active reconnaissance. No reference source code was copied into this change, so no reference license notice was needed in the ARGUS codebase. Riskier reference modules (for example brute-force directory discovery, zone-transfer attempts, or active scanners) were not imported. ARGUS's existing public DNS/RDAP/CT/TLS/web-footprint collectors remain in place; DNSSEC, DoH, archive history and a broad technology fingerprint set remain gaps rather than claimed integrations.

This branch adds two bounded, stateless capabilities:

- `services/username_variants.py` plus `POST /api/v1/usernames/variants` and `/usernames` UI: candidates derive only from the provided seed and analyst-entered aliases; outputs include a limited syntax registry, reasoning, numeric similarity heuristic, export, and manual profile links. No platform requests are made, candidates are not persisted, and neither account existence nor identity is inferred.
- `services/contextual_dorks.py` plus `POST /api/v1/dorks/contextual` in the existing Dorks workspace: compiles escaped exact-phrase, username, URL, platform and optional date suggestions into Google/Bing/Brave links. It does not execute those queries or ingest results.

No database model or migration changed. This is a focused increment, not completion of the full product mission. Thread Trace reconstruction, live variant availability lookups, a provider/search broker, new reference-derived infrastructure collectors, multi-agent execution, broad UI redesign and browser E2E remain unimplemented. Latest tests for this branch are recorded in `DEVELOPMENT_STATUS.md` after final verification.

## Audit limitations

This is a static and automated-test audit, not a legal review, vendor SLA verification, penetration test, WCAG certification or live source-availability survey. External provider terms, freshness and rate limits may change. Operational claims should be backed by timestamped tests before being shown as “healthy.”

See [ROADMAP.md](ROADMAP.md), [ARCHITECTURE.md](ARCHITECTURE.md), and [FEATURE_INVENTORY.md](FEATURE_INVENTORY.md) for current execution phases and implementation status.
