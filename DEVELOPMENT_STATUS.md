# ARGUS Development Status

Last updated: 2026-12-11

## v0.2.13

- Investigation details and run controls now occupy separate rows. Long targets wrap within the case header on desktop and phone layouts.
- The maintainer reported testing both Windows and Android packages from v0.2.12-rc.1. That feedback applies to the prerelease packages.

## v0.2.11-rc.1 candidate source

This branch builds on the latest published pre-release source, `fef234d8ed8fc3aa04338058779982895ef990c6` (v0.2.10-rc.1). The [next-generation audit](docs/NEXT_GENERATION_AUDIT.md) records the difference from main and open Android work.

- **Source verification.** The baseline passed 248 backend, 44 frontend, six packaging and two Chromium tests. Candidate changes passed 257 backend tests, 44 frontend tests, TypeScript/Vite, the six packaging tests, the guarded embedded-host smoke, and the locked Python and npm advisory checks. The browser suite includes guest conversion, target review and viewport coverage.
- **Native verification.** The Connected package compiles on Linux using Android SDK 34 and Temurin JDK 17. Five Android JVM tests passed. Packaged runtime and updates on physical ARM64, standalone APK rebuilding, and clean Windows installation/upgrades are separate checks. The Windows X invokes the Tauri close command in frontend tests.
- **Remaining engineering.** Server execution uses the API process and a leased SQL queue. Full independent worker recovery, multi-worker PostgreSQL operation, production backup restoration and live provider verification remain open. The graph is 2D with a list view. Remote AI endpoint configuration still belongs to the backend operator. See [Capabilities](docs/CAPABILITIES.md) for edition details.
- **Stable release gates.** Physical Android/Termux workflows, matching Android signing keys, fresh Windows installer smoke and upgrade/uninstall, signing, production hosting verification, and the unresolved operations checks above precede stable distribution.

## Termux Reliability, Native Cryptography & Map Intelligence — 2026-12-09

- **Termux Startup & Native Cryptography Fix (`install.sh`, `argus_cli.py`, `backend/app/core/env_migration.py`, `backend/app/core/config.py`, `backend/requirements.txt`):**
  - Updated `cryptography` constraint to `>=50.0.0,<52.0` so Termux's native `python-cryptography` (`51.0.1`) is accepted without pip source builds.
  - `install.sh` reliably detects Termux, installs/validates native `python-cryptography`, builds or repairs `backend/.venv` with `--system-site-packages` (preserving DBs and `.env`), verifies `Fernet` inside `.venv`, and runs idempotent upgrades with clear progress output.
  - Added `env_migration.py` to detect legacy local Termux `.env` files (`ENVIRONMENT=production` with SQLite + loopback CORS + missing/wildcard `TRUSTED_HOSTS`) and migrate them safely to `ENVIRONMENT=development` + `TRUSTED_HOSTS=127.0.0.1,localhost` after creating a timestamped `.env.bak.*` backup, while never weakening genuine remote production configs.
  - Added readable startup `ValidationError` formatting in `config.py` plus `argus doctor` and `argus repair` commands in `argus_cli.py`.
- **Map Intelligence (`backend/app/services/map_intelligence.py`, `frontend/src/pages/MapPage.tsx`, `frontend/src/components/MapIntelligenceWorkspace.tsx`, `frontend/src/components/ArgusWorldMap.tsx`):**
  - Implemented unified geographic extraction from existing immutable `Evidence`, `Entity`, `IntelligenceRecord`/`ExtractedAttribute`, and `Hypothesis` records, keeping phone numbering-plan metadata separated in `telecom_context`.
  - Implemented transparent heuristic `0–100` `GeoScoringConfig` corroboration with independent-source grouping (collapsing same-provider duplicates), diminishing returns, contradiction penalties, temporal shift separation, and entity isolation.
  - Implemented authenticated, owner-scoped `/api/v1/investigations/{id}/map`, `/map/geocode` (rate-limited, `ProviderCache`-backed Nominatim), and `/map/summary` endpoints.
  - Built lazy-loaded Leaflet Map Intelligence workspace with configurable OSM tiles, bundled Natural Earth 110m GeoJSON country boundaries, Canvas heatmap overlay, zoom-dependent admin/precision-aware clustering, filters, timeline, unmapped findings, and direct evidence navigation.
- **Verification:** `backend/.venv/bin/python -m pytest -q`: **166 passed**; `frontend`: `npm test` **25 passed across 6 files**, `npm run build` passed, `npm audit --audit-level=moderate` **0 vulnerabilities**.

---

> **Current first-release readiness work:** branch `arena/1a648af4-argus` is under active audit. This document includes older, dated delivery notes from prior branch snapshots; those branch names, test counts, and dependency states are historical unless repeated below. The source of truth for release gates is [`docs/FIRST_RELEASE_AUDIT.md`](docs/FIRST_RELEASE_AUDIT.md).

## ARGUS 7.0 capability audit and implementation slice — 2026-12-07

- Added `docs/ARGUS_7_CAPABILITY_AUDIT.md`, classifying verified working, partial and missing capabilities with source/test references; reconciled Vercel config against the current main branch and preserved the NO-GO release state.
- Security changes: server-side account-wide logout; first-admin registration arbitrated by a partial unique DB index with migration coverage; owner-scoped media records/import handling; authenticated media images and fetch-based SSE use Authorization headers, with query-token SSE compatibility removed.
- Presentation: README now has original illustrative hero art and honest feature/security boundaries; theme uses crimson/silver over obsidian; dashboard status only reports observations instead of asserting unprobed system health; unused notifications control removed.
- Current `PATH=backend/.venv/bin:$PATH ./scripts/release_check.sh`: backend full suite **143 passed, 1 warning**; focused suites **47 passed, 1 warning**; frontend **17 passed across 4 files**; TypeScript and Vite production build passed; `npm audit` found **0 vulnerabilities**; `pip-audit` found **no known vulnerabilities**. The only code-test warning is the existing Starlette/httpx TestClient deprecation; npm reported a deprecated `whatwg-encoding` package notice. Focused behavior covers auth, migration, ownership and credential-free media/SSE transport. No PostgreSQL concurrency, browser visual review, accessibility, Vercel deployment, Docker/runtime, or release verification is claimed.
- Release remains **NO-GO**. Historical ARGUS 6 snapshot follows.

## ARGUS 6.0 final audit and implementation slice — 2026-12-07

- Re-fetched/pruned repository refs and fast-forwarded the active `arena/1a648af4-argus` branch to latest `origin/main` (`115d32d`, merge of PR #12); no GitHub Actions workflow is present or used.
- Added `docs/ARGUS_6_FINAL_AUDIT.md` with source/test-backed current capabilities, broken/partial/provider-dependent behavior, security/operations/performance/deployment blockers, and testing gaps.
- Fixed target type persistence for primary targets promoted from domain input to URL; the investigation, `InvestigationTarget` and seed entity now use one resolved type in one transaction. Added API regression assertions.
- Vercel frontend config now uses `npm ci` and gates deployment on `npm test && npm run build` (which includes `tsc -b`). Added `scripts/release_check.sh`, a strict local/manual check that requires Python SCA and repeats focused security, portability, graph, search and task-lifecycle suites. It verifies the Vercel config and does not invoke GitHub Actions.
- Verification: `./scripts/release_check.sh` passed — backend **141 passed**, focused backend suites **45 passed**, frontend **15 passed**, TypeScript/Vite build passed, npm audit **0 vulnerabilities**, pip-audit **no known vulnerabilities**. One existing Starlette/httpx TestClient deprecation warning. Shell syntax and Vercel JSON/config checks passed.
- Not run: Docker/Compose, PostgreSQL migrations/runtime, SearXNG health/API, actual Vercel Preview/Production, live providers, browser E2E, viewport/accessibility matrix, and backup/restore. No Vercel project/backend URL or production deployment is claimed. Release remains **NO-GO**.

## Current first-release follow-up — 2026-12-07

- Removed active GitHub Actions workflow definitions and the unused workflow template. No GitHub Actions are used; `scripts/check.sh` is the local/manual verification path.
- Added Vercel native-Git configuration for static frontend output only and documented the separate persistent API, database, media and single-process worker requirements. No preview, production URL, or deployment is claimed.
- Added individual investigation export, SHA-256 bundle integrity metadata/verification, bounded import size/record counts, image content/dimension/checksum validation, ID and uploaded-media filename remapping, and regression tests. This is not a complete database or user-account backup.
- Added a project SVG mark/favicon and consolidated the README/install/Vercel/Termux documentation. Desktop platform installs and accessibility/browser behavior remain unverified.
- Final local verification before this follow-up: backend **141 passed, 1 Starlette/httpx deprecation warning**; frontend **15 passed**; production build passed; `npm audit --audit-level=moderate` found 0 vulnerabilities; `pip-audit -r backend/requirements.lock` found no known vulnerabilities. Docker, live Vercel, browser E2E, accessibility, backup/restore, and live-provider verification remain undone. Full release gates are in `docs/FIRST_RELEASE_AUDIT.md`.
- Product-completion audit added `docs/PRODUCT_COMPLETION_CHECKLIST.md` with staged end-to-end acceptance criteria. SSE live queue overflow now drops the oldest bounded in-memory notification instead of raising `QueueFull` on an event loop; persistent replay remains authoritative, and empty subscriber buckets are removed on unsubscribe. New regression tests cover overflow and cleanup. This does not make live SSE multi-process or verify browser reconnect/backpressure.
- Re-ran `PATH=backend/.venv/bin:$PATH ./scripts/check.sh`: backend **141 passed, 1 warning**; frontend **15 passed**; TypeScript/build passed; npm audit **0 vulnerabilities**; pip-audit **no known vulnerabilities**. `git diff --check` passed.

## ARGUS 5.1 incremental work (historical snapshot: branch `arena/9dd2c347-argus`, 2026-12-07)

The current working branch was based on `2685fc814c785038e416e0bd064d2709627be6e9`, the `origin/main` head at the beginning of this work. Existing application services and modes were preserved; this is a phased implementation, not a declaration that all ARGUS 5.1 scope is complete.

- Graph API now supplies display-only relationship bundles (exact type and family), member-level record/evidence/provenance details, dynamic relationship facets, focus neighborhoods and explicit page-boundary omission counts. Frontend adds compact/group/all-record modes, relationship filters, focus controls, entity page navigation and page-boundary warning. The graph still lacks a global relationship cursor, so records crossing entity pages are counted and reported, not loaded into the visible canvas together.
- Pathfinding now permits directed/undirected selection, type/verification/confidence filters and hop limits. Density uses unique pair semantics with multiedge counts separately reported; Brandes sampling is capped/deterministic for larger graphs and marked approximate. The broader requested graph exploration/algorithm/performance scope remains outstanding; see `docs/ARGUS_5_1_AUDIT.md`.
- Added optional separately deployed SearXNG Compose profile and loopback-only startup launcher. Core service is independent of it. Current environment has no Docker CLI, so `docker compose config`, startup, healthcheck and live SearXNG API behavior were **not run**. API semantics were checked against official SearXNG repository docs: [Search API](https://github.com/searxng/searxng/blob/master/docs/dev/search_api.rst), [container Compose example](https://github.com/searxng/searxng/blob/master/container/docker-compose.yml).
- Installer opts into default local `argus` / `argus` bootstrap only for a new empty database, gates normal APIs until password rotation, enforces stronger replacement password, increments token version to revoke old tokens and issues a replacement token. General environment and Compose defaults remain disabled. Password bootstrap is not intended for network-exposed deployments.
- SearXNG engine health/availability, engine suspension/CAPTCHA reporting enhancements, complete privacy/cost panel, actual local full-text evidence index, local/offline indexed search, unified local+web workflows, saved search runs and integrated result-to-evidence are still incomplete. Do not describe external SearXNG queries as offline or local-only.
- Full audit: `docs/ARGUS_5_1_AUDIT.md` describes pre-existing behavior reviewed, delivered changes, explicit remaining work and honest verification boundaries.

**Verification after current 2026-12-08 brand, UI, and engineering audit updates (post-merge with `origin/main`):** backend `compileall` and full `pytest -q`: **150 passed, 1 warning** (Starlette/httpx deprecation). Frontend `npm test`: **22 passed across 5 files**; `npm run build` (`tsc -b && vite build`) passed with Vite code-splitting (largest JS chunk `247.93 kB` / `80.49 kB` gzip). `install.ps1` PowerShell AST syntax validation and `bash -n install.sh scripts/check.sh scripts/start-search.sh` passed. Live Chromium Playwright smoke verification captured Auth, Dashboard, Investigation Workspace, Graph 2.0, and 390px mobile views against `uvicorn` + local SQLite with zero console errors. Operational caveats remain unchanged: in-process sequential background runner, process-local SSE, and no local Docker/PostgreSQL/live SearXNG runtime execution in this environment.

**Dependency state:** existing dependency advisories and larger frontend chunk were not forcibly upgraded or concealed. See prior Search Fabric record below and repository audit docs.

---

## Current incremental upgrade (active branch, 2026-12-07)

- Existing username variants and contextual dork suggestions remain bounded/manual; they do not check platform availability or execute suggested searches.
- Added Provider Scout at `/provider-scout` and authenticated `/api/v1/provider-scout/*` endpoints. User-selected GitHub repository and optional Brave web-index searches require explicit confirmation that the query phrase is sent externally. Never enter investigation targets or personal data unless separately authorized. Brave credentials are backend-only; service usage may be charged.
- Candidates are persisted per user with a limited, explainable GitHub metadata signal score and review/reject annotations. Results are untrusted; score is not safety, quality, legality, policy or license approval. Candidate URLs are not fetched; neither reviewed nor rejected status enables code execution or provider installation.
- Added `ProviderScoutCandidate` as a safe additive startup schema addition; no existing records are reset or deleted. Added backend and frontend regression coverage. No live searches or third-party service calls were made during verification.
- Verification at that earlier point: backend **110 passed, 1 warning**; frontend **15 passed**; TypeScript and production build succeeded with the existing >500 kB bundle advisory. `git diff --check` passed. `npm ci` reported 8 dependency advisories (4 moderate, 2 high, 2 critical); no forced upgrades were made.
- Social provider coverage and source-policy evaluation remain incomplete. No new social provider is integrated. See `docs/PROVIDER_SCOUT.md` for capability boundaries and reviewed candidates.

## Delivery state

ARGUS 2.0 is a working local-first OSINT application with FastAPI, SQLAlchemy, 38 registered collectors, a React/TypeScript frontend, evidence services, and tests. It remains Termux-compatible (SQLite without Redis/Docker) and supports a PostgreSQL/Docker option. Important scope correction: task records are stored in SQL, but execution is currently a synchronous, sequential runner launched through FastAPI `BackgroundTasks`; this is not a separate durable worker or configured parallel execution. See the current [repository audit](docs/AUDIT.md), [architecture](docs/ARCHITECTURE.md), [feature inventory](docs/FEATURE_INVENTORY.md), and [roadmap](docs/ROADMAP.md).

## Current audit follow-up

- Repository audit and honest feature/architecture/roadmap documents: `docs/AUDIT.md`, `docs/FEATURE_INVENTORY.md`, `docs/ARCHITECTURE.md`, `docs/ROADMAP.md`.
- Collector metadata now distinguishes implemented/configured operations from unprobed runtime health; module API returns per-user recent run observations and the UI no longer calls all registered modules active.
- Cached evidence now retains original source observation and cache expiry timestamps; regression coverage ensures cached replay does not mark aged observations fresh.
- Verification after these changes: backend **90 passed, 1 warning**; frontend **13 passed**; TypeScript check and production build succeeded (existing bundle-size advisory). `git diff --check` and backend `compileall` also passed. No live third-party provider lookups were run.

## Completed in ARGUS 2.0

- [x] **Schema Migrations (`app/core/migrations.py`, `alembic/`):** Idempotent startup migrations (`schema_migrations` version tracking + safe `ALTER TABLE` upgrades for existing SQLite/PostgreSQL databases) and Alembic configuration.
- [x] **Universal Target Intelligence (`app/services/targets.py`):** Expanded parser supporting `domain`, `ip`, `url`, `email`, `username`, `name`, `organization`, `phone`, `crypto`, `hash` (MD5/SHA-1/SHA-256), `cert` (SHA-256 TLS fingerprint), `asn`, and `image`, with ambiguity detection and candidate disambiguation. Multi-target investigations via `InvestigationTarget`.
- [x] **Task planner and in-process runner (`app/services/planner.py`, `app/services/runner.py`):** Priority-scored SQL task records support `quick`, `standard`, `deep`, `targeted`, `monitoring`, and `manual` modes, hop/task budgets, task deduplication, TTL cache, retries, rate limiting, startup recovery, and Pause / Resume / Cancel controls. Tasks are executed synchronously and sequentially by a FastAPI background callback; no independent durable worker or parallel scheduler is wired.
- [x] **Real-time Event Streaming (`app/services/events.py`):** Server-Sent Events (`GET /api/v1/investigations/{id}/events`) pushing live task progress and planner scheduling to the React workspace without reloads.
- [x] **Expanded Collector Ecosystem (`app/collectors/indicators_osint.py`, `registry.py`):** Added `network.asn` (RIPEstat BGP/holder/abuse), `threat.hash` (MalwareBazaar/hash intel), `cert.ct` (crt.sh fingerprint lookup), `web.url` (safe pinned-IP URL metadata & indicator extraction), `org.public_profile` (GitHub org + Wikipedia), and `threat.vuln_intel` (CISA KEV catalog), bringing the live registry to 38 collector instances with reliability, rate-limit, credential, and freshness metadata.
- [x] **Evidence Provenance & Contradiction Engine (`app/services/correlation.py`, `app/services/contradictions.py`):** Immutable versioned observations (`version`, `freshness_status`, `source_reliability`, `observation_tier`), relationship first-seen/last-seen tracking, and automatic contradiction detection (historical drift, DNS vs RDAP NS mismatch, disjoint org names, identity attribute conflicts, stale/fresh mixes).
- [x] **Probabilistic Entity Resolution (`app/services/resolution.py`):** Multi-signal weighted matching (exact, apex domain, email-domain/handle, social handle, image SHA-256 & perceptual dHash Hamming distance, org/person similarity, temporal coexistence) with anti-conflation penalties for shared CDN/cloud ASNs and reversible analyst Accept / Reject / Undo decisions.
- [x] **Knowledge Graph 2.0 (`app/services/graph_engine.py`, `GraphPage.tsx`):** Visualization modes (`standard`, `clusters`, `infrastructure`, `identity`, `evidence`), confidence filtering, server-side pagination, BFS shortest-path finder, Brandes betweenness & degree centrality, connected components, orphan/bridge detection, and full `Entity -> Relationship -> Evidence -> Source` drill-down.
- [x] **Competing Hypotheses & AI Analyst 2.0 (`app/services/analysis.py`):** Evidence-cited competing hypothesis generation (`Hypothesis` CRUD), untrusted-data prompt-injection framing, validated `proposed_actions`, and contradiction/timeline/graph Q&A.
- [x] **Temporal Intelligence & Monitoring (`app/services/temporal.py`):** `InvestigationSnapshot` hashing and diffing (`ChangeEvent` with `observation_absent` caveats), unified timeline, and configurable `MonitoringSchedule`.
- [x] **Collections, NL Search & 15-Section Reports (`app/services/search_nl.py`, `app/services/reporting.py`):** Owner-scoped `InvestigationCollection` comparison, safe parameterized NL search (`/api/v1/search/nl`), saved searches, analyst annotations, and 15-section JSON/CSV/HTML/Markdown/PDF exports with PII redaction (`?redact=true`).
- [x] **Isolated Plugin SDK Runtime (`app/services/plugins.py`):** Manifest validation (`schema_version`, strict permission allowlist) and isolated subprocess worker execution (`python -I` with stripped environment and timeout) without importing third-party code into the API process.
- [x] **Google Play Games, Deep GitHub & 90+ Important Apps Registry (`app/collectors/apps_catalog.py`, `google_osint.py`, `github_osint.py`):** Curated registry of major gaming, developer, social, and messaging platforms, Google ecosystem signals, and deep GitHub profile/key/commit/org collection.
- [x] **ARGUS AI Mode (`app/services/ai_mode.py`, `app/mcp_server.py`, `argus_cli.py`):** `manual`, `hybrid` (human + LLM endpoint), and `ai_only` (Full AI agent task-prompt orchestrator via CLI & stdio MCP without direct endpoint calls).
- [x] **Universal Intelligence Extraction, Decoding & Correlation Engine (`app/services/intelligence_engine.py`, `decoding.py`, `url_intel.py`, `IntelligenceEnginePanel.tsx`):** Schema-less normalized attribute extraction, semantic role separation, multi-layer encoding/obfuscation analysis with statistical entropy/frequency metrics, defanged URL extraction, field-level historical diffs, immutable evidence provenance, and `/api/v1/intelligence/*` APIs.
- [x] **GHunt Modules, Live Play Store, Sherlock/Holehe Expansion & GHDB Dorks (`google_osint.py`, `apps_osint.py`, `social.py`, `email_osint.py`, `services/dorks.py`, `dorks_osint.py`, `DorksPage.tsx`):** Digital Asset Links (`google.assetlinks`), public Google Drive/Docs metadata (`google.drive`), Calendar/YouTube/Sites/OAuth ecosystem (`apps.google_ecosystem`), live Play Store package parser (`/api/v1/apps/play-live`), 110+ username checks, expanded email checks, GHDB compiler & custom dork builder (`/dorks`, `/api/v1/dorks*`, `dorks.osint_search`), AI Mode / MCP / CLI wiring.
- [x] **Deep Social Post/Engagement Extractor & Graph Touch/Drag UX (`social_extractors.py`, `GraphPage.tsx`, `WorkspacePage.tsx`, `Layout.tsx`, `styles.css`):** `social.deep_extract` collector for TikTok, Instagram, Bluesky, Reddit, Mastodon, YouTube, Dev.to, GitHub, Medium, Substack, Threads, Twitch, HuggingFace & RSS (posts, likes, comments, shares, reposts, hashtags, mentions, transparent auth/anti-bot flags), React Flow persistent node-drag positioning + pinch/touch/fit/reset/lock controls, and UI/UX polish.
- [x] **Palantir Multi-INT Fusion & Image2Location Engine (`services/image_geolocation.py`, `services/palantir_fusion.py`, `image_osint.py`, `PalantirImageGeoPanel.tsx`):** Evidence-cited GeoINT/IMINT + SocMINT + CybINT fusion, EXIF/XMP/DJI telemetry, timezone longitude bands, solar chronolocation geometry, Nominatim/Wikipedia GeoSearch, calibrated confidence scoring with contradiction penalties, Street View/SunCalc/Overpass verification links, and AI Mode/MCP/CLI integration.
- [x] **Google numeric identifier safeguards & owner-authorized Google OAuth (`google_osint.py`, `services/google_owner.py`, `/api/v1/google/oauth/*`):** GAIA-shaped input stays unverified and namespace-separated. Optional PKCE owner OAuth, encrypted token storage, matching verified-email binding, OIDC profile-photo collection, documented Play Games `players.get(me)` owner profile, and explicitly consented primary-calendar events are wired to investigation evidence; unsupported fields are explicitly reported. See `docs/GOOGLE_OWNER_OAUTH.md`. `breach.universal` and portable JSON bundles remain.

## Completed in app-store accuracy pass (2026-12-07)

- [x] **Cross-store attribution fix (`apps_osint.py`):** Google Play packages are no longer attached to Apple App Store records by list position. Identity is asserted only on name+developer corroboration or a curated mapping; otherwise the Play package stays empty. Fixes *TikTok → com.instagram.airwave* class of errors.
- [x] **Ranked catalog search (`apps_osint.search_play_catalog`):** match-quality ranking (exact package/name, name+developer, prefix, developer, secondary, fuzzy) then install count, replacing early-break arbitrary order.
- [x] **Relevance filtering:** token-level relevance drops fuzzy search noise (e.g. *Canvas by Instructure* for `canva`).
- [x] **Honest confidence & provenance:** every app record carries `store`, `match_type`, `verified`, `confidence`, `confidence_basis`, `provenance`; unverifiable results are `verified=False` with reduced confidence and are excluded from findings below `MIN_REPORTABLE_CONFIDENCE = 0.68`.
- [x] **App matrix confidence (`analysis.build_app_matrix`):** rows expose `confidence`, `confidence_basis`, `verification`; workspace shows *Unverified* / *Low confidence* badges.
- [x] **Apps endpoints always 200 (`main.py`):** `/apps/catalog`, `/apps/important`, `/apps/play-live` degrade gracefully with `warnings` instead of raising.
- [x] **Audit documentation:** `docs/ARCHITECTURE_AUDIT.md`, `docs/FEATURE_INVENTORY.md`, `docs/TECHNICAL_DEBT.md`, `docs/IMPLEMENTATION_ROADMAP.md`, plus `CHANGELOG.md`.
- [x] **Regression tests:** `backend/tests/test_apps_attribution.py` (9 tests).

## Outstanding / future production hardening

- [ ] Distributed multi-worker queue (e.g. Celery/Redis or PostgreSQL `SKIP LOCKED` workers) for horizontal multi-node scaling.
- [ ] MFA / SSO, password reset workflow, and encrypted secret vault integration.
- [ ] Container/seccomp OS-level sandbox around isolated plugin subprocesses for untrusted multi-tenant plugins.
- [x] Boundary-safe service aliasing and evidence-weighted app-matrix probabilities completed in the 2026-12-07 follow-up pass below.

## Verification performed (2026-12-07)

- Backend test suite at the earlier app-store pass: `pytest -q` → **66 passed**. The latest follow-up result is recorded below: **69 passed**.
- Frontend tests: `cd frontend && npm test` → **12 passed**.
- Frontend build: `cd frontend && npm run build` → success.
- Live check: `lookup_public_app("instagram")` returns only `Instagram → com.instagram.android` (`match_type=curated_mapping`); `lookup_public_app("canva")` no longer returns *Canvas by Instructure*.


## Follow-up correctness and provenance pass (2026-12-07)

- [x] Fixed a Python 3.11 syntax error in the phone collector's encoded search pivot that blocked byte-compilation and prevented the backend suite from starting.
- [x] Reclassified phone-derived region as `numbering_region`, documented that carrier metadata may be stale after number portability, and explicitly denied any inference to subscriber identity, residence, or current location.
- [x] Google Play search results now preserve package/title pairs from the same public result link and are represented as low-confidence search candidates. A text query does not create an ownership or publisher relationship.
- [x] App Store/Play searches now separate confidence in the listing from confidence in its relationship to the investigated target. An exact publisher website-domain match can support `has_official_app`; an ordinary search hit remains `returned_by_public_store_search`.
- [x] App matrix probability now uses target-specific observation confidence/source counts; catalog presence alone and breach exposure alone do not assert an active account. Breach-only rows say so explicitly.
- [x] Removed substring service alias matching so distinct labels such as “Notion Calendar” are not collapsed into “Notion”.
- [x] Removed unsafe GAIA-to-Maps/Blogger/Play Developer ID assumptions and prevented configured operator OAuth tokens from being queried against arbitrary investigation targets. Bare numeric IDs are shape-checked but explicitly unverified; all 10 requested fields have capability/status reporting. Added an optional owner-bound OAuth workflow for verified OIDC profile, separately scoped Play Games owner profile, and individually consented primary-Calendar events; Chat administrator data, Google+, global Play Games history, GAIA mapping, and unavailable profile attributes remain gated or unsupported.
- [x] Added regression tests for phone scope, Play search attribution, store candidate handling, app-matrix confidence, and alias collisions.

**Current verification:** 38 collector instances are registered in `app.collectors.registry.COLLECTORS`. Backend `compileall` and `pytest -q`: **69 passed**. Frontend `npm test`: **12 passed**. `npm run build`: succeeded with a Vite warning that the main JavaScript chunk is larger than 500 kB. `git diff --check` and shell syntax checks passed. No live third-party provider lookups were run.

**Remaining high-value work:** centralize the fixed-host POST clients noted in `docs/TECHNICAL_DEBT.md`; add app lookup caching and true evidence-ID linkage through app-matrix aggregation; add route-level frontend splitting and broaden UI interaction coverage; continue provider-specific fixture and adapter coverage. Google OAuth is optional and is not live until operators configure a Google Cloud OAuth client, callback URI, encryption key, and required API/consent setup.

## ARGUS 4.0 incremental delivery — Search Fabric (2026-12-07)

- [x] Added authenticated Search Fabric provider catalog, consent-gated query, owner-scoped run history/detail, persistence, and audit records. Optional investigation linkage is checked for ownership before provider requests.
- [x] Implemented shared SearXNG and GitHub repository adapters, safe bounded GET handling, normalized results/deduplication/provenance, typed provider outcomes, query filters, and additive `search_fabric_runs` schema creation through the existing idempotent migration path.
- [x] Updated Provider Scout to reuse Search Fabric for GitHub and SearXNG candidates. Paid Brave is now disabled in both Search Fabric and Scout until actual spend ceilings can be enforced; an environment key alone does not enable or trigger requests.
- [x] Routed Dorks external execution through the Search Fabric consent flow; retained local compilation and manual search links.
- [x] Added Search Fabric frontend page, navigation, outcome/provenance/history display, cost/disclosure warnings, and Dorks/Search Scout UI updates. Query/provider/filter changes invalidate the current consent checkbox; consent resets after each attempt.
- [x] Strengthened automation behavior: Auto uses only GitHub for repository/developer intent. SearXNG upstream engines/costs are opaque to ARGUS and therefore SearXNG is explicit-selection only; no paid/provider fallback occurs.
- [x] Added `docs/ARGUS_4_AUDIT.md` describing verified functionality, migration behavior, data retention, limitations, operational caveats, and provider documentation references.

**Verification:** backend `compileall` succeeded; full `pytest -q` → **121 passed, 1 warning** (Starlette/httpx deprecation). Frontend `npm test` → **15 passed across 3 files**. `npm run build`/TypeScript check succeeded; Vite reports the existing main bundle exceeds 500 kB (699.78 kB minified, 203.86 kB gzip). `git diff --check` and shell syntax checks passed. Tests use provider fixtures/mocks; no live third-party search was performed. Migration regression verifies the new table appears and existing user data survives.

**Not implemented/verified in this increment:** SearXNG runtime health and upstream engine/cost configuration; real live-provider availability/rate quotas; any paid adapter or per-user spend ceiling; page fetching, Playwright, crawling, authenticated/private social access, or complete ARGUS 4.0 acceptance. Search results remain unverified index references. See `docs/ARGUS_4_AUDIT.md` for exact boundaries.
