# ARGUS 5.1 repository audit and incremental delivery

**Audit date:** 2026-12-07 
**Branch base:** `2685fc814c785038e416e0bd064d2709627be6e9` (the fetched `origin/main` at audit start). The working branch initially matched that commit.  
**Scope delivered in this increment:** baseline review, relationship-aware graph display/filtering, edge aggregation, directed path options and corrected density semantics; optional loopback-only SearXNG Compose profile; first-run local bootstrap login with mandatory password rotation. This is a phased increment, not a claim that all ARGUS 5.1 acceptance criteria are complete.

## Baseline and observed architecture

- Existing ARGUS React 18/TypeScript/Vite + FastAPI/SQLAlchemy repository was retained. Existing graph modes (`standard`, `clusters`, `infrastructure`, `identity`, `evidence`), layouts (constellation, hierarchical, radial, grid), node filtering, confidence slider, neighbor dimming, shortest path, provenance inspector, entity drill-down, SVG export, metrics and cross-investigation links were already present.
- The graph API previously loaded all entities/relationships/evidence into Python, selected at most 250 entities by default, and returned only relations whose two endpoints were in that entity page. The response did not report how many valid relationships were omitted by the page boundary. The frontend had no independent relationship-type filter and rendered each eligible relation as an individual labeled edge.
- Existing path search was unweighted undirected BFS only. Existing Brandes betweenness was unweighted/undirected and ran a source traversal for every node. Density divided raw relationship rows—including parallel edges—by the possible unique undirected node pairs, so multigraph input could inflate density above 1.
- Existing `Relationship` rows have directed source/target IDs, exact relationship type, confidence, evidence-ID JSON, collection source, verification state, inferred flag and first/last-seen timestamps. Evidence contains module/source IDs, source URL, collection/publication times, confidence, reliability and verification state. Provider independence is not derivable from arbitrary source labels alone.
- Existing Search Fabric API/adapter work was present on latest main: optional configured SearXNG, public GitHub repository search, external-query consent and owner-scoped search history. It did not deploy SearXNG or provide an offline full-text index.
- Test dependencies were not preinstalled in this checkout; installed from repository requirements/lockfiles to execute the baseline. Baseline: backend **121 passed, 1 warning**; frontend **15 passed** and production build/TypeScript passed (large bundle advisory). No live third-party searches were performed. Docker CLI is absent in this environment, so the optional SearXNG container could not be launched or health-checked.

## Implemented and test-covered here

### Graph filtering and display-only aggregation

- Added API relationship type and family filters, dynamic entity/type/family facets and focus by selected entity, one-to-three hops, and incoming/outgoing/both traversal. Existing entity-type, mode, confidence, verification, source-module, limit and offset parameters remain.
- Graph responses now include both exact-type relationship bundles and optional family bundles. Bundle IDs are stable hashes of investigation, endpoint order, direction, family and grouping type. The group object retains every member edge, member IDs, exact type breakdown, verification counts, individual confidence values, evidence counts, source-ID diversity, and first/latest observation timestamps. Incoming/outgoing assertions remain separate. `independentSourceCount` is explicitly `null`; source-ID diversity is not asserted to be independent corroboration.
- Frontend default is compact exact-type bundles; family-group and all-individual-record modes are explicit. It adds dynamic relation type/family filters, focus controls, page navigation and an omitted-edge warning. Bundle inspection lists member rows; selecting Reveal adds the underlying raw edge without modifying/deleting records. A clear-filters/full-detail control is available. Disputed/inferred edge states use different line patterns; family colors and count-scaled line widths improve scanability.
- The API still loads the investigation data before filtering and the graph page still pages entities, not a global relation cursor. Valid edges whose endpoints are on different entity pages are counted and warned about rather than silently described as fully loaded. Graph-wide edge paging, viewport loading, relationship explorer table, custom saved views, temporal/comparison/matrix views and large-graph rendering strategy remain future work.

### Pathfinding and metrics correctness

- Shortest path now supports directed or undirected traversal, exact relationship-type filters, verification filter, minimum confidence, and max hops; the existing default remains undirected. Returned edge records preserve actual source→target direction and verification/provenance fields. Alternative paths and evidence-weighted cost are not implemented.
- Density now derives from unique non-self node pairs (undirected) and unique ordered pairs (directed), while separately reporting relationship row count, parallel rows and directed connection count. Both density values are bounded to [0, 1].
- Betweenness remains unweighted and undirected, but deterministically samples up to 64 source nodes for larger graph inputs and reports whether it is approximate and how many sources were used. Connected components and orphan counts remain. Articulation points, closeness, modularity/community detection, background jobs and scalable database-side subgraph queries are not claimed.

### Optional local SearXNG container

- Added a Compose `search` profile with a separate SearXNG service, JSON-enabled configuration, persistent cache volume, healthcheck, and host port bound only to `127.0.0.1`. ARGUS receives the internal service URL and an explicit private-network trust setting only when started via `scripts/start-search.sh`.
- The launcher generates a random secret into ignored, mode-0600 `.searxng-secret`; it does not add SearXNG application code to ARGUS. Core installation remains usable without Docker/SearXNG. The SearXNG upstream search engines and costs remain operator-defined; local hosting does not remove their terms, blocks, or charges.
- This profile/settings were not validated by `docker compose config`, container startup or live `/search` request because Docker is unavailable here. `server.limiter` is disabled in the local config, and the published port is loopback-only. This is not an internet-facing deployment template: public exposure requires reverse-proxy access control, correct client-IP handling and a configured limiter/Valkey topology, which is not implemented here. Version pinning and engine-level observed status also remain open.

### Local default account

- The Termux/local installer opts into first-run bootstrap with username `argus` and password `argus`. It only creates this administrator if the migrated database has no users; it does not replace or reset an existing account.
- This weak initial credential is deliberately captive: the account is marked `must_change_password`, authenticated API access is blocked except `/auth/me` and password change, the UI redirects to a dedicated rotation screen, and the password-change form also lives in Settings. New password requires at least 12 characters plus letters and digits. Password rotation increments an auth-token version, invalidating sessions made with the bootstrap password; the change endpoint issues a replacement token.
- Manual/deployment configuration defaults `ARGUS_BOOTSTRAP_DEFAULT_ADMIN=false`. The installer binds ARGUS to loopback. Do not enable the default bootstrap on a network-exposed instance. Existing accounts/data are preserved by additive migration columns.

## Verification after this increment

The executed final commands and results are recorded in `DEVELOPMENT_STATUS.md`. Current backend coverage includes tests for stable exact/family aggregation, member confidence retention, directed/undirected paths and filters, parallel-edge density, approximate Brandes metadata, graph focus/facets/page omission counters, and captive bootstrap/password rotation. Frontend coverage adds graph display mode assertions; the full existing UI suite still uses deterministic mocks.

No benchmark timings are reported: no benchmark harness or representative 500/1,000/5,000/10,000-node run has been executed. No Playwright end-to-end suite, live SearXNG integration test, engine diagnostic, offline-index test, or local-index backup/restore test was executed.

## Not implemented in this increment

- ARGUS LOCAL INDEX (SQLite FTS5/PostgreSQL full-text), local document import, offline search, local+web merge, SearchRun/Query/EngineObservation/Bookmark models, and add-result-as-evidence workflow.
- SearXNG public engine health/status observations, engine selection by verified capability, response cache/circuit breaker/engine-level latency and unresponsive-engine classification. The existing adapter reports configuration and query outcomes only.
- Complete graph relationship explorer table, independent source-quality semantics, broader confidence/entity/provenance/temporal filters, custom presets, per-user saved layouts, force-directed Web Worker layout, relationship matrix, timeline, graph compare, duplicate review, GraphML/PNG/JSON/CSV export, edge-aware cursors, alternative paths, weighted path algorithms, closeness, bridges/articulation points, or modularity.
- Durable worker overhaul, persistent SSE replay, global settings center, dependency remediation, and full module cross-integration.
- Complete ARGUS 5.1 acceptance remains unmet. See `DEVELOPMENT_STATUS.md` for current results and the existing `docs/ROADMAP.md` for prior staged work.
