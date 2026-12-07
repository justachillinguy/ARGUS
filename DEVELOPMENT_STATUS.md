# ARGUS Development Status

Last updated: 2026-12-07

## Delivery state

ARGUS 2.0 (Adaptive Intelligence Engine) has been implemented across the backend, persistence/migration layer, collector ecosystem, AI analyst, reporting engine, and React workstation frontend. The platform remains local-first and Termux-compatible (SQLite + durable SQL-backed task queue without requiring Redis or Docker), while supporting PostgreSQL and Docker deployments.

## Completed in ARGUS 2.0

- [x] **Schema Migrations (`app/core/migrations.py`, `alembic/`):** Idempotent startup migrations (`schema_migrations` version tracking + safe `ALTER TABLE` upgrades for existing SQLite/PostgreSQL databases) and Alembic configuration.
- [x] **Universal Target Intelligence (`app/services/targets.py`):** Expanded parser supporting `domain`, `ip`, `url`, `email`, `username`, `name`, `organization`, `phone`, `crypto`, `hash` (MD5/SHA-1/SHA-256), `cert` (SHA-256 TLS fingerprint), `asn`, and `image`, with ambiguity detection and candidate disambiguation. Multi-target investigations via `InvestigationTarget`.
- [x] **Adaptive Intelligence Engine & Durable Queue (`app/services/planner.py`, `app/services/runner.py`):** Priority-scored SQL-backed `InvestigationTask` queue supporting `quick`, `standard`, `deep`, `targeted`, `monitoring`, and `manual` modes, hop/task budgets, SHA-256 task deduplication, `ProviderCache` TTL caching, transient retries, per-provider rate limiting, crash recovery, and Pause / Resume / Cancel controls.
- [x] **Real-time Event Streaming (`app/services/events.py`):** Server-Sent Events (`GET /api/v1/investigations/{id}/events`) pushing live task progress and planner scheduling to the React workspace without reloads.
- [x] **Expanded Collector Ecosystem (`app/collectors/indicators_osint.py`, `registry.py`):** Added `network.asn` (RIPEstat BGP/holder/abuse), `threat.hash` (MalwareBazaar/hash intel), `cert.ct` (crt.sh fingerprint lookup), `web.url` (safe pinned-IP URL metadata & indicator extraction), `org.public_profile` (GitHub org + Wikipedia), and `threat.vuln_intel` (CISA KEV catalog), raising built-in modules to 30 with reliability, rate-limit, credential, and freshness metadata.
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
- [x] **Google GAIA ID & Universal Breach Correlation (`google_osint.py`, `breach_osint.py`, `portability.py`, `targets.py`):** `google.gaia` collector & `gaia` target type correlating GAIA IDs with Maps Contributor, Blogger, Play Developer apps & authorized Play Games played apps; `breach.universal` extending HIBP, XposedOrNot & Hudson Rock Cavalier telemetry across domains, usernames, organizations, IPs, URLs, and phones; portable JSON Export All / Import bundles; smart URL/domain coercion & instant Investigation ID prompt copy.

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
- [ ] Boundary-aware service aliasing in `analysis._service_key` (see `docs/TECHNICAL_DEBT.md` §2).
- [ ] Evidence-weighted app-matrix probability (see `docs/IMPLEMENTATION_ROADMAP.md` P0.5).

## Verification performed (2026-12-07)

- Backend test suite: `backend/.venv/Scripts/python.exe -m pytest -q` → **66 passed** (includes `tests/test_apps_attribution.py`).
- Frontend tests: `cd frontend && npm test` → **12 passed**.
- Frontend build: `cd frontend && npm run build` → success.
- Live check: `lookup_public_app("instagram")` returns only `Instagram → com.instagram.android` (`match_type=curated_mapping`); `lookup_public_app("canva")` no longer returns *Canvas by Instructure*.
