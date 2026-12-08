# ARGUS 6.0 — final production-readiness audit (historical baseline)

> This audit records the 2026-12-07 source snapshot at `115d32d`. It is retained for release history; post-ARGUS 6 changes are tracked in [`ARGUS_7_CAPABILITY_AUDIT.md`](ARGUS_7_CAPABILITY_AUDIT.md) and the current [`FIRST_RELEASE_AUDIT.md`](FIRST_RELEASE_AUDIT.md).

**Audit date:** 2026-12-07 UTC
**Default-branch snapshot:** `origin/main` at `115d32d0ab0e2abaa63f22339a3b63c675ec916f`, merge of PR #12. The active branch was fast-forwarded to that commit before this audit; work remains on `arena/1a648af4-argus`.
**Scope:** repository docs requested in the ARGUS 6.0 brief, backend routes/services/models/migrations, collector safety, React route/page inventory, Docker/Compose/Vercel/SearXNG configuration and test inventory. No third-party provider was contacted and no deployment/runtime environment was available.
**Decision:** **NO-GO for production release or promotion.** This is a source-and-test audit, not a penetration test, legal opinion, accessibility certification or deployment verification.

## Verification at the audited baseline

`PATH="$PWD/backend/.venv/bin:$PATH" ./scripts/check.sh` was run at commit `115d32d` before this implementation slice:

- Backend Python 3.11: **141 passed**, one Starlette/httpx `TestClient` deprecation warning.
- Frontend: **15 passed across 3 Vitest files**; `tsc -b` and Vite production build passed.
- `npm audit --audit-level=moderate`: **0 vulnerabilities**.
- `pip-audit -r backend/requirements.lock`: **no known vulnerabilities**.
- Current build output: `index` JS **232.14 kB minified / 75.58 kB gzip** and graph page **217.53 kB / 70.96 kB gzip**. These are artifact sizes, not browser performance measurements.
- Not run: Docker/Compose, PostgreSQL migrations/runtime, SearXNG startup/API, browser E2E, accessibility/screen-reader, viewport/device matrix, backup/restore, live providers, Vercel Preview/Production, or hosted API deployment.

After the baseline, this branch fixes one reproducible target-type persistence mismatch, enforces Node `^22.12.0` for the frontend, configures Vercel to run the frontend tests before build, and adds a strict local/manual release-check script. Post-change `./scripts/release_check.sh` passed: backend **141 passed**, focused backend regressions **45 passed**, frontend **15 passed**, TypeScript/Vite build passed, npm audit found **0 vulnerabilities**, and pip-audit found **no known vulnerabilities**. One existing Starlette/httpx TestClient deprecation warning remains. `bash -n scripts/release_check.sh`, `python -m json.tool frontend/vercel.json` and `git diff --check` passed. No browser/deployment/runtime validations from the unrun list were added.

## Working functionality (source paths and tests)

| Area | Verified implementation | Coverage / limits |
|---|---|---|
| First-user registration and login | `main.py` `/api/v1/auth/status`, `/register`, `/login`; `core/security.py` scrypt password hashing and signed expiring HMAC tokens | `test_api.py::test_first_run_auth_and_investigation_flow`, `test_security.py`. Initial registration closes once a user exists; first user is admin. No login limiter or recovery workflow. |
| Password rotation and captive bootstrap | `/api/v1/auth/change-password` increments `auth_token_version`; default local bootstrap is gated until rotation | `test_default_credentials.py`; changing a password invalidates prior bearer tokens. |
| Owner-scoped investigation CRUD | `owned_investigation`, investigation list/detail/create/update/delete routes in `main.py`; hidden/exclusion flags support hide/restore semantics | `test_api.py`, `test_security.py` and service/API suites. No duplicate-investigation workflow or full archive lifecycle UX is established. |
| Target validation | `services/targets.py` normalizes and validates supported domain, URL, public IP, email, username, phone, name, organization, crypto, hash, certificate, ASN, GAIA-shaped and image inputs | `test_targets.py`, `test_api.py`. Collector compatibility is declared through `collectors/registry.py`/planner. A domain field containing a path is intentionally promoted to URL; a persistence mismatch in this path was found and fixed in this branch. |
| Collection planning and recovery metadata | `services/planner.py`, `runner.py`, `task_queue.py`: SQL tasks, dedupe/budgets, conditional claims, leases/heartbeats, fencing, retry/backoff and dead-lettering | `test_task_leases_events.py`. Execution remains a blocking, sequential callback launched by FastAPI `BackgroundTasks`; there is no independently supervised worker or bounded parallel scheduler. |
| Evidence and correlation | `models.py` Evidence/Entity/Relationship; `services/correlation.py` persists source/provenance, timestamps, confidence, freshness, verification and hashes; resolution/contradiction services | `test_correlation.py`, `test_evolution.py`, `test_graph_intelligence_51.py`, collector fixture tests. Provider responses and evidence quality remain adapter-specific. |
| Public HTTP egress | `collectors/safe_http.py` pins resolved addresses, limits body/ports, refuses unsafe public destinations, validates optional redirects, and provides exact-host allowlisted POST helpers. Repository search finds no direct `requests.post`/`requests.request` use in `backend/app`. | `test_safe_http.py`, `test_production_configuration.py`, adapter tests. No live network/provider validation; keep future adapters on this client. |
| Investigation portability | `services/portability.py`; individual and bulk export/import routes in `main.py`; byte/count/recursion bounds, attachment validation/checksums and ID/media remapping | `test_portability.py`, `test_portability_attachments.py`, API tests. This is investigation interchange, not a complete DB+media backup. |
| Search Fabric and Provider Scout | `services/search_fabric.py` documents bounded SearXNG and GitHub adapters; explicit selection/consent, persisted owner runs, typed failures, normalization and provenance. Scout is recommendation/review only. | `test_search_fabric.py`, `test_search_fabric_api.py`, Provider Scout tests. SearXNG upstream engine health/cost is opaque; Brave is disabled pending spend controls. Index hits are leads, not fetched/verified pages. |
| Graph analytics and provenance | `services/graph_engine.py` filters, focus neighborhoods, bundle/member provenance, shortest paths and graph metrics; `GraphPage.tsx` offers display modes, path tools, filters, pagination and an explicit omission warning | `test_graph_intelligence_51.py`, Evolution component tests. Graph-wide relationships are not all loaded together; see performance findings. |
| Reports | `services/reporting.py` builds structured report content and JSON/CSV/HTML/Markdown/PDF formats; HTML escaping and CSV formula prefixing exist | API tests in `test_api.py` and portability/report coverage. PDF is a minimal custom text renderer, not a page-layout engine; adversarial cross-format/redaction testing is incomplete. |
| Frontend hosting configuration | `frontend/vercel.json` is a static Vite SPA configuration; API remains separate | Config is source-inspected only. No Vercel project or deployment was accessed. This branch changes the native Git build to `npm ci`, then `npm test && npm run build`; it does not imply deployment occurred. |

## Partially working / provider-dependent capabilities

- **Target collection:** 38 registered collector instances in `collectors/registry.py`; registration is not operational health. Keys, upstream limits, feed changes, network access and terms vary. `ip.ports` is light active probing, disabled unless explicitly enabled. Public DNS, shared hosting, app listings, shared handles and search snippets do not prove identity/ownership.
- **Social and username:** `collectors/social.py`, `social_extractors.py`, `username_variants.py` and workspace panels contain platform-specific best-effort checks. A generated username is not checked for existence by the variant engine. There is no uniform Stories capability, private account/message access, or approved arbitrary-platform adapter.
- **Google ecosystem:** documented owner-bound OAuth is PKCE/scope/consent gated in `google_owner.py` and `main.py`; arbitrary Google ID/account lookups are not supported.
- **Search:** Search Fabric has two executable adapters in `services/search_fabric.py` (SearXNG, GitHub); Brave is advertised as disabled. `services/search_nl.py::filtered_search` performs bounded SQL `ILIKE` matching over entities/evidence and heuristic NL intent dispatch; there is no FTS5/PostgreSQL full-text evidence index or genuinely offline combined index.
- **SearXNG:** optional service in `docker-compose.yml` with `/healthz` check and JSON configuration in `searxng/settings.yml`; image is floating `searxng/searxng:latest`, so image provenance/version is not pinned. No Docker CLI/runtime or JSON API test was run. Preserve its separate AGPL-3.0 boundary.
- **AI and plugins:** model-backed analyst calls need operator configuration; generated hypotheses remain analysis, not source evidence. `services/plugins.py` subprocess isolation is not an OS/container sandbox.
- **Reports:** data and formats exist, but PDF layout, formula-injection edge cases, thorough PII redaction and export error UX need further tests.

## Broken or corrected behavior observed

- **Resolved here — promoted URL target type was inconsistent.** `main.py::create_investigation` used the requested `payload.target_type` for the seed `InvestigationTarget` and `Entity`, even when `resolve_target_input()` promoted `domain` + `https://host/path` to `url`. This could leave `Investigation.target_type == "url"` while its primary target/entity were `domain`. The route now uses `resolved_target_type` consistently and flushes/creates the investigation, target and seed entity in one DB transaction. `test_api.py` asserts all three persisted types for the promoted URL case.
- **Server-side logout is absent.** `Layout.tsx::logout` only removes the session token from `sessionStorage`; no `/auth/logout` endpoint revokes the token. It remains valid until expiry/password-version rotation or account deactivation.
- **Media bearer query token exposure.** `frontend/src/lib/api.ts::mediaUrl()` and `investigationEventsUrl()` put the bearer token in URL query parameters for `<img>`/`EventSource`; `/api/v1/media/{filename}` in `main.py` reads `token` from the query. URLs may be recorded by reverse proxies/history/diagnostics. The media route checks active user but does not compare token version or establish per-investigation media ownership. A refactor to header-authenticated media retrieval (and explicit media ownership) remains open.
- **Initial registration race.** `main.py::register` checks `User.count() == 0` before insert without a DB-level single-initial-admin transaction/lock. Concurrent first registrations with different emails can race; current API tests exercise sequential first registration only.
- **Search claims exceed actual keyword fields in some copy.** `UtilityPages.tsx::SearchPage` describes entities, evidence, relationships and contradictions; `search_nl.filtered_search` returns entities and evidence only, while some structured NL intents return relationships/contradictions. There is no unified full-text index, fielded Boolean query language, or comprehensive search-result workflow.

## Security blockers and privacy findings

1. **Authentication abuse control:** no per-IP/account login throttling or registration abuse control was found in `main.py`, middleware or `core/security.py`; password hashing is scrypt but does not mitigate online guessing.
2. **Session lifecycle:** client-only logout; bearer tokens are in `sessionStorage`; SSE/media query tokens are leak-prone. Password changes revoke all existing token versions, but no per-session revocation/reset workflow exists.
3. **Registration concurrency:** first-admin check is application-level and non-atomic; no race regression test.
4. **Media access:** path uses random filenames and path containment, but authorization is authenticated-user-wide, not tied to the owning investigation/media owner; active token-version validation is missing on that route.
5. **Plugin execution:** trusted-admin-only operational assumption is necessary; subprocess is not a robust security boundary for hostile code.
6. **Data policy:** DB and uploads are not application-encrypted at rest; automated retention/purge, account-level export/deletion and tested paired DB/media restore are absent.
7. **Independent review:** no penetration test or legal/privacy review evidence is present. Do not claim compliance or certification.

## Operational blockers

- `services/runner.py::execute_investigation` runs one task at a time in a FastAPI background callback. SQL leases and recovery metadata help fence/requeue work but do not survive API process termination as an independently supervised worker service; shutdown, bounded concurrency and durable scheduling guarantees remain open.
- Event rows persist/replay by ID, but live SSE fan-out is process-local. The bounded queue drops its oldest notification on overflow; database replay is authoritative. Browser slow-client/reconnect and multi-instance behavior are unverified.
- Custom `core/migrations.py::migrate_schema` and Alembic coexist. SQLite migration tests exist; real legacy PostgreSQL upgrade, concurrent startup, interrupted migration and rollback were not run.
- Docker Compose has PostgreSQL and media volume configuration but no runtime evidence, backup tooling, tested restore or operator-ready readiness/monitoring design.
- SearXNG floating image tag must be reviewed and pinned before hosted use. Vercel native Git project settings, API host, PostgreSQL, persistent media, TLS/CORS/TrustedHost and secrets require operator access; no such project/URL was verified.

## Performance issues

- `graph_engine.build_filtered_graph()` loads all investigation entities, relationships and evidence, filters in Python, then pages only entities. Relationships are returned only if both endpoints are on that entity page; `omitted_relationships_due_to_node_page` exposes the gap. This is not a stable global relationship cursor and does not avoid scanning all rows.
- Search `filtered_search` uses `%term%` `ILIKE` and JSON text matching, with a small limit but no DB full-text index, cursor pagination or user-configurable page workflow.
- `investigation_detail()` fetches all entities, evidence, relationships, runs, tasks and ancillary records; large investigations can make workspace load costly.
- `compute_graph_metrics()` computes components and Brandes betweenness over the currently loaded graph (sampling above a cap); output reports approximate betweenness, but this cannot correct omitted cross-page edges.
- Production bundles are route-split; graph is the largest route chunk at **217.53 kB minified / 70.96 kB gzip** in the measured build. This is asset size only; no device latency/memory benchmark exists.

## Deployment and release findings

- Vercel is configured only for static `frontend/` output; it is not a FastAPI/DB/media/task host. `VITE_API_BASE` must be the actual HTTPS API origin and exact CORS origin. No real Preview URL, production URL, Vercel environment variable, backend URL or smoke test is available.
- Before this pass `frontend/vercel.json` ran `npm run build` but did not explicitly make frontend tests a deployment gate. This branch enforces Node `^22.12.0`, uses `npm ci`, and runs `npm test && npm run build`. Project-level Preview/Production branch and environment settings still require operator action and remain unverified.
- There are no `.github/workflows` files; GitHub Actions remain disabled. `scripts/check.sh` is the existing local check. This branch adds `scripts/release_check.sh` to require `pytest` and `pip-audit`, run full plus focused backend suites, Python SCA, clean npm install/audit, Vitest and TypeScript/Vite build. This script is not an automatic CI service.
- Root `LICENSE` still has an unresolved copyright-holder placeholder. `THIRD_PARTY_NOTICES.md` is a metadata snapshot; LGPL psycopg and separate AGPL SearXNG obligations need qualified review. No legal ownership claim is made.
- No v1.0.0 release, production promotion or Vercel deployment is authorized or claimed; current decision is **NO-GO**.

## Testing gaps and reproducible references

- Backend suite is broad but not proof of live providers or browser workflows. `test_api.py` is a single in-process TestClient scenario; `test_security.py` contains password/token primitives, while ownership cases are distributed across API/service tests.
- Frontend has **15 tests in 3 files** (`Evolution.test.tsx`, `UsernameWorkbench.test.tsx`, `Button.test.tsx`). Graph interaction coverage uses mocked data; there is no Playwright/Webdriver E2E or visual-regression setup.
- No tested 320–1920px viewport matrix, screen-reader review, axe/WCAG run, mobile graph gesture test, or manual keyboard audit result is recorded.
- No PostgreSQL runtime, Compose build, SearXNG startup/API, migration upgrade, recovery, paired backup/restore, live Vercel preview, production API or real-provider request has been run.
- Reproduce the source-level edge-page limitation with `GET /api/v1/investigations/{id}/graph?limit=10&offset=0`; inspect `pagination.omitted_relationships_due_to_node_page` and `all_relationships_loaded` in `services/graph_engine.py::build_filtered_graph`.
- Reproduce the media token location in browser-facing code with `frontend/src/lib/api.ts::mediaUrl` and backend route `main.py::serve_uploaded_media`; current media test `test_osint_modules.py` requests `?token=...` and does not test cross-owner or token-version denial.

## Files changed in this implementation slice

- `backend/app/main.py`, `backend/tests/test_api.py`: consistent resolved primary target type and atomic seed persistence.
- `frontend/package.json`, `frontend/package-lock.json`, `frontend/vercel.json`, `scripts/release_check.sh`: Node engine gate, frontend test deployment gate and strict local/manual release validation.
- README, Vercel, Release, Architecture, Security, Technical Debt, Development Status and audit docs: correct prior stale claims and record verified limits.

This audit should be refreshed after each significant implementation slice. It does not mark ARGUS 6.0 complete.
