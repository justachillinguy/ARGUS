# ARGUS Feature Inventory

Legend: **Implemented** = exercised by tests and/or verified live; **Partial** = works
but with documented limits; **Gated** = requires external credentials/OAuth;
**Not built** = documented as future work.

## Core platform

| Feature | Status | Notes / location |
|---|---|---|
| JWT authentication + admin/user roles | Implemented | `app/main.py`, `core/security.py` |
| Investigations CRUD, multi-target | Implemented | `models.py`, `main.py`, tests |
| SQL-backed task queue (budgets, retries, dedupe) | Implemented | `services/planner.py`, `services/runner.py` |
| Live progress via SSE | Implemented | `services/events.py`, `main.py` |
| Pause / resume / cancel | Implemented | `runner.py`, `main.py` |
| Provider cache with TTL | Implemented | `runner.py`, `ProviderCache` |
| Schema migrations (idempotent + Alembic) | Implemented | `core/migrations.py`, `alembic/` |
| Audit log | Implemented | `audit()` in `main.py` |

## Collection (38 collectors)

| Category | Status | Notes |
|---|---|---|
| Domain / DNS / RDAP / certificate transparency | Implemented | `domain.py`, `indicators_osint.py` |
| IP intel (InternetDB, OTX, RIPEstat, Tor/Feodo) | Implemented | `network.py`, `threat_intel.py` |
| Email (HIBP/XposedOrNot/Hudson Rock, platform checks) | Implemented / Partial | HIBP key optional; public checks run without |
| Username enumeration (110+ platforms) | Implemented | `social.py`, tests |
| Social deep post/engagement extractor | Partial | `social_extractors.py`; anti-bot flags surfaced |
| GitHub deep profile/keys/commits/orgs | Implemented | `github_osint.py` |
| Google ecosystem (AssetLinks, Drive, Calendar, YouTube) | Implemented | `google_osint.py` |
| Google numeric identifier workflow | Partial / owner-consented subset | Bare GAIA-shaped input is unverified and not cross-mapped. Owner OAuth supports matching-owner OIDC profile and explicitly consented primary Calendar events; additional requested Google fields remain unavailable or separately admin-gated. Investigation JSON/report and portability exports include collected evidence. See `docs/GOOGLE_OWNER_OAUTH.md`. |
| Google Play Games owner profile | Partial / owner-consented | Documented Play Games Services `players.get(me)` returns connected owner's profile, ID, avatar/banner and available experience fields; no arbitrary lookup or global played-games history. |
| Workspace customer metadata | Partial / Workspace-admin gated | Optional Admin SDK `customers.get(my_customer)` returns customer ID/domain/creation time; it does not return Workspace account type or Chat entity type, users, memberships or messages. |
| Google Play public store + 25k verified catalog | Implemented (corrected) | `apps_osint.py`, `apps_catalog.py` |
| Apple App Store (iTunes Search API) | Implemented | `apps_osint.py` |
| Breach intelligence (universal) | Implemented / Partial | `breach_osint.py`, `breach_intel.py` |
| Threat intel (CISA KEV, NVD, abuse.ch) | Implemented / Partial | NVD/abuse.ch keys optional |
| Crypto address intel | Implemented | `crypto_osint.py` |
| Phone / name / image / URL intel | Implemented / Partial | `phone_osint.py` labels numbering-plan region and original carrier metadata; it does not infer a subscriber location |
| GHDB dorks + custom dork builder | Implemented | `services/dorks.py`, `dorks_osint.py` |

**Registry count:** 38 registered collector instances (`registry.COLLECTORS`); this is not a count of third-party providers or platform checks.

## Intelligence & analysis

| Feature | Status | Notes |
|---|---|---|
| Evidence provenance (reliability, tiers, versions) | Implemented | `correlation.py` |
| Contradiction detection | Implemented | `contradictions.py`, tests |
| Entity resolution with reversible decisions | Implemented | `resolution.py` |
| App matrix (registered/breached/store links) | Implemented | `analysis.build_app_matrix` |
| App matrix evidence-weighted confidence + verification labels | Implemented (2026-12-07) | Uses target-specific observations/source counts; catalog-only and breach-only cases are explicitly limited |
| Competing hypotheses | Implemented | `analysis.py`, tests |
| Graph metrics (centrality, BFS, components) | Implemented | `graph_engine.py` |
| Temporal snapshots / change events | Implemented | `temporal.py` |
| Reports (JSON/CSV/HTML/MD/PDF) + redaction | Implemented | `reporting.py` |
| AI analyst / AI mode / MCP server | Implemented, provider-gated | `analysis.py`, `ai_mode.py`, `mcp_server.py` |
| Plugin SDK (subprocess isolation) | Implemented | `plugins.py` |

## Frontend

| Page / capability | Status | Notes |
|---|---|---|
| Dashboard | Implemented | `DashboardPage.tsx` |
| Investigation workspace + app matrix | Implemented | `WorkspacePage.tsx`; low-confidence/unverified badges added |
| Graph explorer (drag, clusters, filters) | Implemented | `GraphPage.tsx` |
| Analyst / hypotheses | Implemented | `AnalystPage.tsx` |
| Intelligence engine panel | Implemented | `IntelligenceEnginePanel.tsx` |
| Dorks workbench | Implemented | `DorksPage.tsx` |
| Modules / connector status | Implemented | `ModulesPage.tsx` |
| Palantir fusion + Image2Location panel | Partial | evidence-cited, heuristic confidence |
| Export/import bundles | Implemented | `portability.py`, UI actions |

- App-store result attribution separates verified listing facts from target-specific association; ordinary search results remain candidates, while publisher-domain attribution requires an exact store website-domain match.

## Explicitly not built

* MFA / SSO / password reset.
* Encrypted secret vault.
* Distributed multi-worker queue (Celery/Redis or `SKIP LOCKED`).
* OS-level sandbox (seccomp/container) for plugin subprocesses.
* Private (non-public) platform data extraction — intentionally out of scope.
