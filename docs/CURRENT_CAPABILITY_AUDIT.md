# Current capability audit — ARGUS 2.1 baseline

**Audit scope:** active branch `arena/16381f96-argus`, based on the merged ARGUS 2.0 plus username candidate and contextual query workbenches. This is a code-and-test audit, not a live provider survey. The baseline test/build results are in the branch work log; a provider configured in `.env` is not considered operational without a real test.

## Core capability matrix

| Capability | Backend / auth / persistence | Frontend and tests | Actual state and limits |
|---|---|---|---|
| Authentication, ownership and audit logs | FastAPI auth routes, signed tokens, owner filters; SQLAlchemy records | Auth page and admin screens; security/API tests | **Implemented with limitations.** No MFA, password reset, session revocation or login rate limiting. Owner checks remain essential for all new endpoints. |
| Investigations, targets and task planning | SQL models, planner and task rows; authenticated owner-scoped APIs | Investigation list/workspace; planner and lease tests | **Implemented with limitations.** SQL task claims now use conditional atomic updates, expiring worker leases, heartbeats, owner/expiry fencing before result persistence, retry backoff, and dead-letter status for exhausted crashed tasks. Execution still runs sequentially in FastAPI `BackgroundTasks`; this is not a separately supervised or horizontally scaled worker service. |
| SSE task progress | Owner-scoped endpoint, persisted event rows, event IDs, process-local live pub/sub | Workspace `EventSource`; persistence/replay unit tests | **Implemented with limitations.** Event records are persisted and can replay by `Last-Event-ID` (or `after_id`); a bounded ascending replay page is capped at 500 and per-investigation retention at 10,000 rows. Live wakeups remain process-local, so other API processes may only see new events when a connected client reconnects/replays; no cross-process broker is configured. |
| Collector registry (38 instances at baseline) | Curated static `COLLECTORS` registry and `CollectionResult` | Modules/data-source view; metadata tests | **Implemented with limitations.** Registration/configuration is not a live health check; no generalized provider manifest, connection test or fallback service. |
| Safe public GET/TLS and provider POST | `collectors/safe_http.py` pins resolved addresses, blocks public-lookup SSRF, requires exact POST host allowlists, constrains private configured-model targets to exact host/port, caps bodies, validates successful response content type, and never follows POST redirects | Safe-HTTP adversarial tests | **Implemented for inspected fixed POST callers.** Google OAuth, Solana RPC, abuse.ch, ThreatFox, Roblox username lookup and configured LLM calls now use the centralized client. Other GET code still requires ongoing audit; no live providers were contacted in this slice. |
| Domain / DNS / RDAP / CT / TLS / web footprint | `domain.py`, `web_osint.py`, other network collectors; public observations persisted as evidence | Investigation workspace; collector/parser tests | **Implemented with limitations.** DNSSEC, DoH, broad technology fingerprints, archive history and robust redirect-chain analysis are not comprehensive shipped capabilities. |
| Threat feeds and provider keys | Fixed public/feed adapters in threat/indicator collectors | Modules view; parsing tests | **Provider-dependent.** Quota, optional keys and external outages vary; configured key presence is not provider health. |
| Social profile / content extraction | Curated operations in `social.py` and `social_extractors.py` | Workspace panels; synthetic extractor tests | **Partial/provider-dependent.** Platform operations differ; anti-bot/login gates and missing fields are not uniform. Stories/private content are not supported. |
| Username platform checks | Curated public HTTP/API checks; outputs can be inconclusive | Investigation workspace; collector tests | **Implemented with limitations.** Broad existing check set is distinct from the new generator; HTTP status alone is not universal account proof. |
| Username candidate generation | Authenticated `POST /api/v1/usernames/variants`; no persistence or external requests | `/usernames` workbench; unit/API/component tests | **Implemented with limitations.** Generates bounded, explainable candidates with nine syntax heuristics and links. It does not check availability, persist candidates, or resolve identity. |
| Contextual search query compiler | Authenticated `POST /api/v1/dorks/contextual`; suggestions only | Dorks page query builder; unit/API tests | **Implemented with limitations.** Direct links are not executed searches; no configured provider broker or result evidence ingestion. |
| GHDB / passive dorks | Existing template compiler and limited passive index path | `/dorks`; dork tests | **Implemented with limitations.** Provider indexing/snippets are leads, not proof; no Google/Bing/Brave API integration. |
| Thread Trace | No persistent post/comment thread model or reconstruction API | No dedicated route/workspace | **Not implemented.** Existing extractors do not constitute post-centered reconstruction, navigation history or thread graph. |
| Evidence and source provenance | Entity, Relationship, Evidence tables; correlation persistence and freshness/version fields | Investigation/evidence panels and reports; correlation tests | **Implemented with limitations.** No global indexed evidence search with broad filters, full event replay, independent-source lineage or general content-aware dedup system. |
| Graph / entity resolution | Graph engine, path/metrics and reversible resolution decisions | React Flow graph; graph/resolution tests | **Implemented with limitations.** Some candidate resolution remains heuristic; no full provenance path workspace and graph loading can be costly. |
| Timeline / snapshots | Snapshot/change-event tables and timeline service | Investigation timeline | **Implemented with limitations.** No full before/after comparison workspace or execution replay. |
| Google owner OAuth / GAIA-shaped inputs | PKCE, encrypted connected-owner tokens, explicitly scoped supported endpoints; safeguards in collector | Google workspace panel; OAuth tests | **Provider-dependent and authorization-gated.** No arbitrary account lookup or unsupported cross-namespace identifier mapping. |
| AI analyst / task prompts | Evidence-bounded analysis and approval-oriented task prompts; optional LLM settings | Analyst/AI pages; synthetic service/API tests | **Partial/provider-dependent.** Not an autonomous specialized-agent runtime with enforceable budgets/tools/cancellation/cost tracking. |
| Plugins | Manifest validation and isolated subprocess | Plugin/data-source UI | **Implemented with limitations.** Python subprocess is not an OS/container sandbox; treat as trusted-admin code. |
| Reports | JSON/CSV/HTML/Markdown plus minimal custom PDF renderer | Reports page and downloads; API tests | **Implemented with limitations.** PDF is not professional pagination/layout; export safety needs broader adversarial tests. |
| Provider settings / secrets | Environment-backed credentials | Settings and module screens | **Partial.** No write-only credential API, encrypted secret vault, explicit test connection, provider health or performance metrics. |
| Termux / CLI | `install.sh`, `argus_cli.py`, SQLite-local mode | Documentation and CLI | **Implemented with limitations.** Local setup avoids requiring Docker/Redis; Android process suspension and local resource constraints apply. |
| Docker / PostgreSQL | Dockerfile and Compose | Deployment files | **Implemented with limitations.** Docker CLI is unavailable in this audit environment, so a container build was not run. PostgreSQL path is not exercised here. |

## Baseline verification before changes on this branch

- Backend: **97 passed, 1 warning**.
- Frontend: **14 passed** across 3 files.
- TypeScript and Vite production build passed; JS chunk warning remains (>500 kB).
- `compileall`, `test_safe_http.py`, and `test_security.py` passed; security subset: **8 passed**.
- `npm ci` reported **8 dependency advisories (4 moderate, 2 high, 2 critical)**; no dependency changes were made during baseline. No forced audit fix was run.
- Migration history is present, but Alembic is not installed in the declared dev requirements at baseline. Existing startup migration tests exercise custom `migrate_schema()` against SQLite.
- Docker build was unavailable because `docker` was not installed in the environment.
- No external provider requests, search lookups or account investigations were run as part of the baseline.

## First implementation slice after the audit

Implemented on the current branch after recording the baseline:

- Central safe POST methods support JSON and form data with an explicit exact-host allowlist, pinned DNS results, no redirects, request/response size caps, port constraints, reserved-header rejection, and successful-response content-type validation when a response payload is expected. Private/loopback targets are only accepted for explicitly named configured-model hosts and ports; ordinary public lookups continue to reject them.
- Migrated the inspected fixed POST call sites: Google OAuth token exchange/refresh/revocation, Solana JSON-RPC, MalwareBazaar and ThreatFox, Roblox username lookup, and Anthropic/OpenAI-compatible configured model endpoints. `grep` found no remaining direct `requests.post`/`requests.request` in `backend/app`. This is code-path coverage, not provider availability verification.
- Added `InvestigationEvent`, lease owner/expiry/heartbeat columns, custom startup migration `2026_12_07_006_leased_tasks_persistent_events`, atomic SQL task claim, lease heartbeats, owner/expiry fencing before result persistence, expired-lease retry with bounded exponential backoff, and dead-letter status after retry exhaustion. Worker execution remains one sequential FastAPI `BackgroundTasks` invocation, not a durable standalone queue service.
- Persisted runner lifecycle/task events with IDs and added SSE replay using `Last-Event-ID` / `after_id`, preserving the existing owner authorization check. Replay is page-limited; retention prunes to 10,000 records per investigation. Live notification is still process-local.
- Added focused tests for allowlisting, public/private refusal, request size, response type, claim ordering/ownership, heartbeat/fencing, expired lease recovery/dead-letter, event scoping, replay cursors, and an authenticated HTTP SSE replay path.

## Current verification after this slice

- Backend: **104 passed, 1 warning**.
- Frontend: **14 passed**; TypeScript and Vite production build passed unchanged.
- `compileall` and `git diff --check` passed. No live provider requests were made.
- Existing advisories, chunk-size warning, Alembic CLI gap and Docker limitation remain as recorded above.

## Remaining priorities

1. Verify custom schema migration against an actual legacy database snapshot and exercise SSE replay through an authenticated HTTP client, including disconnect/reconnect and bounded retention behavior.
2. Add a real worker lifecycle/locking design before claiming multi-process execution; the current synchronous sequential runner remains an operational limitation.
3. Build global evidence search/replay and then Thread Trace persistence/workflows, preserving provenance and owner isolation.
4. Keep external lookup and search suggestions honest; add live providers only after API/terms, rate budgets, response schemas, fixture coverage, and a user-configured-key test strategy are reviewed.
5. Continue the broader ARGUS 2.1 roadmap in incremental, measured slices; no other roadmap milestone should be inferred complete from this work.
