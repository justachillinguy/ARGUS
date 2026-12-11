# Changelog

All notable changes to ARGUS. Dates are ISO-8601.

## v0.2.13

- Moved investigation controls below the case details so long targets cannot overlap running, pause or cancel controls. The layout wraps at desktop and phone widths.

## v0.2.12-rc.1 (2026-12-11)

- Connected Android packages pin the Termux backend to the same source commit, so the APK and installed engine share the current fixes.
- Fixed mobile wrapping for long investigation targets, action rows, workspace tabs, executive summaries and geographic briefings.
- Thingiverse and 500px require a profile-specific exact handle. Site shells, blocked requests and redirects to other pages are inconclusive. Old cached lookup results are skipped and affected saved cases show a verification notice.
- Release candidate tags now trigger the Windows x64 installer build and smoke test. Include the installer from the matching candidate commit once the Windows job passes.

## v0.2.11-rc.1 (candidate source)

### Workspace

- Rebuilt Home around target review, recent cases, discoveries, engine status and recorded issues. Seven primary navigation destinations keep advanced tools accessible.
- Added six case templates, copy and archive actions, and explicit review before quick-launch collection. Copies keep supported evidence and notes, leave the original intact, and start outside cross-case matching.
- Saved graph positions by case and layout, added undo and redo for moves, and linked edges to supporting evidence. Search restores saved filters. Settings can disable startup motion.

### Platforms

- Both Android launcher labels and the Windows window title say **ARGUS**. The Windows toolbar includes a native X close action.
- Connected Android walks through official Termux installation, a pinned and checksummed installer, startup, loopback compatibility and reconnection. Settings can reopen the guide.
- Added the versioned runtime capability response and hardened Windows startup so credentials only leave the WebView for the authenticated loopback engine.

### Evidence and reliability

- The public service breach collector uses exact-domain XposedOrNot history and distinguishes provider failure, partial results and confirmed catalog misses. Automated account breach checks are unavailable pending account-owner verification.
- Individual incident relationships link to their own catalog observations. Heuristic support labels no longer present probabilities.
- Investigation activity replays saved events in order after dropped notifications. Existing databases receive an idempotent event index. Plugin execution requires an administrator and an entrypoint inside the plugin directory.
- Added a Linux browser test runner to CI and documented Windows, Android, capabilities, configuration and troubleshooting. Replaced the README landing page and produced original 3D branding.

See [development status](DEVELOPMENT_STATUS.md) and [the platform audit](docs/NEXT_GENERATION_AUDIT.md) for verification details.

## [Unreleased] — 2026-12-09

### Fixed — Termux reliability & native cryptography
* **Permanent `trusted_hosts` startup fix:** Added `backend/app/core/env_migration.py` to detect legacy local Termux `.env` files (`ENVIRONMENT=production` with SQLite + loopback settings) and safely migrate them (with timestamped `.env.bak.*` backups) to `ENVIRONMENT=development` and `TRUSTED_HOSTS=127.0.0.1,localhost` while preserving `SECRET_KEY`, `DATABASE_URL`, provider keys, and databases. Genuine remote production configurations are strictly preserved and never downgraded.
* **Actionable startup errors & CLI diagnostics:** Added readable configuration validation formatting in `backend/app/core/config.py`, plus `argus doctor` (10-point runtime/dependency/crypto/env/DB/port check) and `argus repair` in `argus_cli.py`.
* **Native Termux cryptography:** Updated `backend/requirements.txt` to `cryptography>=50.0.0,<52.0` to accept Termux's native `python-cryptography` (`51.0.1`). Upgraded `install.sh` to detect Termux, install/verify `python-cryptography` via `pkg`, build/repair `.venv` with `--system-site-packages`, exclude `cryptography` from Termux `pip install` to prevent source compilation, verify `Fernet` inside `.venv`, and emit clear step-by-step progress output.

### Added — ARGUS Map Intelligence (GeoINT)
* **Unified geographic intelligence service (`backend/app/services/map_intelligence.py`):** Extracts geographic observations from existing immutable `Evidence`, `Entity`, `IntelligenceRecord`/`ExtractedAttribute`, and `Hypothesis` records without inventing coordinates for unresolved places and while isolating phone numbering-plan context (`phone.intel`) from map markers.
* **Evidence-based corroboration engine:** Computes a heuristic `0–100` Geographic Evidence Support Score (`evidence_weight = source_reliability × precision_weight × verification_weight × entity_link_weight × temporal_weight`) grouped by independent source families (collapsing duplicates), with diminishing returns, explicit contradiction penalties, temporal shift detection, and entity isolation.
* **Owner-scoped Map APIs:** Added `GET /api/v1/investigations/{id}/map`, `POST /api/v1/investigations/{id}/map/geocode` (bounded, rate-limited, `ProviderCache`-backed Nominatim), and `POST /api/v1/investigations/{id}/map/summary`.
* **Interactive Leaflet Map Intelligence workspace:** Added `/map`, `/investigations/:id/map`, and the Workspace `Map Intelligence` tab (`ArgusWorldMap.tsx`, `MapIntelligenceWorkspace.tsx`, `MapPage.tsx`) featuring configurable OSM tiles, bundled Natural Earth 110m GeoJSON boundaries, Canvas heatmap, zoom-dependent admin/precision-aware clustering, confidence/source/entity/precision/verification/role/timeline filters, detailed location provenance inspector with direct links to original evidence, unmapped findings, and separate telecom context.
* **Tests & Docs:** Added `backend/tests/test_termux_reliability.py`, `backend/tests/test_map_intelligence.py`, `frontend/src/__tests__/MapIntelligence.test.tsx`, and `docs/MAP_INTELLIGENCE.md`; updated `docs/TERMUX.md`, `README.md`, `docs/FEATURE_INVENTORY.md`, `docs/ARCHITECTURE.md`, `DEVELOPMENT_STATUS.md`, and `THIRD_PARTY_NOTICES.md`.

## [Unreleased] — 2026-12-08

### Added & Changed
* Established permanent ARGUS eye vector identity (`assets/argus-mark.svg`, `assets/argus-logo.svg`, `frontend/public/argus-mark.svg`), multi-size PNG/ICO favicons (`16px`–`512px`), `manifest.webmanifest`, shared `ArgusBrand` React components, and boot screen (`ArgusBootScreen`).
* Unified dark obsidian & metallic crimson-to-gold visual tokens (`#07080C`, `#0C0D13`, `#11131A`, `#181923`, `#292630`, `#FF3046` → `#FF592E` → `#FFAA32` → `#FFD15C` → `#FFF0B4`) across `theme.css`, `tailwind.config.js`, navigation shell, Dashboard overview, Investigation Workspace situation brief, Graph 2.0 SVG export, Auth pages, and Utility pages.
* Added `assets/argus-showcase.gif`, hero/divider SVGs, live UI screenshots, and redesigned `README.md` with beginner-friendly OSINT orientation, verified capability matrix, Windows/Linux/macOS/Termux install steps, 10-minute walkthrough, troubleshooting, and MIT licensing.
* Added Windows PowerShell installer (`install.ps1`) and fixed `install.sh` local development environment defaults (`ENVIRONMENT=development` + `TRUSTED_HOSTS`) and LF line endings.
* Finalized MIT License attribution (`Copyright (c) 2026 justachillinguy`) in `LICENSE` and `frontend/package.json`.
* Backend reliability & audit fixes: aligned stale `MODULE_PRIORITY` IDs in `planner.py`, replaced regexes in `fetch_live_play_app` with `HTMLParser` + JSON-LD and added bounded TTL caching in `apps_osint.py`, bounded enrichment fan-out in `enrichment.py`, added centralized JSON logging with secret redaction (`core/logging.py`), removed shadowed duplicate `DELETE /api/v1/investigations/{investigation_id}` route, enriched `/api/v1/dashboard` with real queue/agent/finding/failure telemetry, added `/api/v1/entities` pagination `offset`, fixed SPA fallback exclusion for root icon/manifest assets, and refactored `/events` SSE auth (`resolve_bearer_user` + `_ephemeral_db`) to enforce Bearer-header auth and release DB sessions before streaming.
* Verification: backend `compileall` and `pytest -q` (`150 passed`), frontend `vitest run` (`22 passed` across 5 files) and `vite build`, `install.ps1` PowerShell AST parse check, and `bash -n install.sh scripts/check.sh scripts/start-search.sh`.

## [Unreleased] — 2026-12-07

### Security and release preparation

* Production settings now reject short/known placeholder signing secrets, wildcard trusted hosts/CORS, default bootstrap, non-HTTPS CORS origins, and access-token lifetimes outside 5–120 minutes; production installs TrustedHostMiddleware.
* Image uploads now enforce a 40-megapixel limit, use exclusive mode-0600 files, and media path resolution verifies the expected upload directory.
* Added hashed Python 3.11 production/development locks, updated cryptography to the currently scanned clean 50.x lock (recheck advisories at release time), and upgraded Vite/Vitest/React Router. No GitHub Actions workflows are active or supported by project policy; use the documented local validation script.
* Docker build now uses npm ci and a non-root runtime with a liveness healthcheck; production Compose requires trusted hosts. Reverse-proxy request size now permits the configured image upload plus multipart overhead.
* Added MIT license template with ownership placeholder, dependency inventory, contribution guidance, and an explicitly non-authorizing release runbook. No tag or release was created; ownership, legal review, Docker/restore/runtime validation and several security findings remain open.
* Frontend routes are lazy-loaded and the shell has updated black/crimson/silver tokens, keyboard skip link and named navigation landmarks. Added an ARGUS SVG mark/favicon. Full accessibility/browser/visual verification remains outstanding.
* Added Vercel-native static frontend configuration and a persistent-backend deployment guide; no Vercel project or deployment is claimed.
* Added single-investigation portable export alongside bulk export, SHA-256 bundle integrity checks, import body/record/attachment bounds, validated image attachment round trips, and upload-reference/record-ID remapping. This is not a full database backup.
* Removed the active GitHub Actions workflow and its unused workflow template per project policy; local/manual checks are provided by `scripts/check.sh`.
* Added the source-backed ARGUS 6 final audit and staged production-completion gates. Fixed inconsistent target-type persistence when a domain-form URL is promoted to a URL, and made creation of the investigation/primary target/seed entity atomic.
* Vercel static frontend builds now run locked `npm ci`, Vitest, TypeScript and Vite build; added `scripts/release_check.sh` for required manual backend/full-stack release validation. This is config/script validation only; no Vercel project or deployment was accessed.

## [Earlier unreleased work] — 2026-12-07

### Fixed — app-store attribution accuracy

* **Cross-store misattribution (critical).** `lookup_public_app` merged Google Play
  packages into Apple App Store records **by list position**, so e.g. *TikTok*
  received `com.instagram.airwave` and *Facebook* received `com.instagram.moonshot`.
  Cross-store identity is now only asserted when app name **and** developer
  corroborate (`_cross_store_score`), or when a curated human-verified mapping
  exists. Otherwise the Play package is left empty.
  (`backend/app/collectors/apps_osint.py`)
* **Unranked catalog search.** `search_play_catalog` returned arbitrary order and
  broke out of the scan early. It now ranks by match quality
  (`exact_package` → `exact_name` → `name_and_developer` → `name_prefix` →
  `developer_corroborated` → secondary/fuzzy) then by install count.
* **Irrelevant search noise.** Results are filtered with token-level relevance, so
  Apple's fuzzy hits such as *Canvas by Instructure* for `canva` are no longer
  reported. Third-party apps whose name merely contains the query are dropped below
  the reportable-confidence floor.
* **Unverified results presented as facts.** Records that could not be verified now
  carry `verified=False` and a reduced confidence (e.g. `0.35` for a live-search
  stub) with an explicit `confidence_basis`.

### Added — provenance and honest confidence

* Every app record now includes `store`, `match_type`, `verified`, `confidence`,
  `confidence_basis` and `provenance` (source URL + retrieval timestamp).
* `MIN_REPORTABLE_CONFIDENCE = 0.68` — lower-confidence matches are still browsable
  via the catalog endpoint but are not returned as investigation findings.
* `AppStoreCollector` derives entity/relationship confidence from the record instead
  of a fixed `0.80`, and warns when any result is unverified.
* App matrix rows (`build_app_matrix`) now expose `confidence`, `confidence_basis`
  and `verification`; the workspace renders *Unverified* / *Low confidence* badges.
* Live Play listings now also extract the public developer name from the listing
  JSON-LD, improving developer corroboration.

### Changed — endpoint resilience

* `/api/v1/apps/catalog`, `/api/v1/apps/important` and `/api/v1/apps/play-live` no
  longer raise on catalog/network failures. They return HTTP 200 with empty `items`
  and a `warnings` array, and `play-live` reports `unverified_count`.

### Added — documentation and tests

* `docs/ARCHITECTURE_AUDIT.md`, `docs/FEATURE_INVENTORY.md`,
  `docs/TECHNICAL_DEBT.md`, `docs/IMPLEMENTATION_ROADMAP.md`.
* `backend/tests/test_apps_attribution.py` — 9 regression tests covering attribution,
  corroboration, relevance filtering, ranking, confidence floors, endpoint 200s and
  app-matrix confidence propagation.

### Verification

* Backend: `pytest -q` → **66 passed**.
* Frontend: `npm test` → **12 passed**; `npm run build` → success.


## 2026-12-07 — Evidence and attribution safeguards

- Fixed the phone collector syntax error and labeled phone-derived geography as a broad numbering-plan region, not subscriber location. Carrier output is explicitly original/possibly stale metadata.
- Google Play ecosystem search now records app titles only when paired with the same package link and labels results as candidates. Search matches are no longer represented as publisher ownership.
- Store lookup separates verified listing facts from target-to-app attribution; exact publisher website-domain corroboration is required for the higher-confidence `has_official_app` relationship.
- App-matrix confidence is based on target-specific evidence and source counts. Catalog membership and breach exposure alone do not indicate an active account; alias canonicalization no longer uses substring matches.
- Removed GAIA-to-Maps/Blogger/Play Developer numeric-ID assumptions and stopped querying operator Google OAuth tokens against unrelated investigation targets. The numeric-only GAIA path labels input unverified and reports each of the 10 requested fields honestly.
- Added optional Google owner OAuth with PKCE, single-use hashed state, Fernet-encrypted tokens, verified-email/ARGUS-owner binding, OIDC profile photo collection, documented Play Games `players.get(me)` profile fields, and explicitly confirmed primary Calendar events. Play Games, Calendar, and Workspace Admin customer scopes are separately opt-in at connection time; the Admin SDK collector returns only `my_customer` metadata for an actual administrator. Tokens can be revoked/deleted; unconfigured credentials return clear setup status. No private third-party lookup.
- Exposed the integration and per-field availability in the email-investigation workspace, documented OAuth/API setup, and added callback, scope, encryption, token revocation, calendar bounds and safe-network tests.
- Unsupported/unavailable: GAIA mapping, Google+ former private fields, custom/default or cover photo, last profile edit, account user types, global Play Games history, Chat-specific entity/activity data, and Workspace customer metadata without separate Admin SDK consent/admin status. The owner-consented Play Games profile uses documented `players.get(me)` only. Existing investigation JSON/portability exports include the collected evidence.
- Verification: Backend 85 passed. Frontend 12 passed; TypeScript/Vite production build succeeded (existing large-chunk warning remains).
