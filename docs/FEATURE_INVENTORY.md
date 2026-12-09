# ARGUS feature inventory

This file is the concise status index. Read [AUDIT.md](AUDIT.md) for evidence, architecture limitations and test details; use [ROADMAP.md](ROADMAP.md) for planned work and acceptance criteria.

**Status key:**
- **Implemented** — code path exists and meaningful automated coverage exists; not a guarantee that an external provider is currently reachable.
- **Partial** — working subset, constrained coverage, provider-dependent, or incomplete workflow.
- **Gated** — requires credentials, OAuth scope, ownership/consent or administrator permission.
- **Not built** — no production implementation in this repository.

## Platform and workflows

| Capability | Status | Current implementation / limits |
|---|---|---|
| First-user registration, JWT login, users/roles | Implemented | `main.py`, `core/security.py`; no MFA, SSO or password reset. |
| Owner-scoped investigation CRUD and targets | Implemented | `main.py`, `models.py`, schemas and API tests. |
| SQL-backed planning, task records, leases, budgets, dedupe, retry | Partial | `planner.py`/`runner.py` plus `task_queue.py`; SQL task records use conditional claims, worker leases/heartbeats and stale-lease recovery. FastAPI BackgroundTasks still launches a blocking sequential runner; there is no independent durable worker or configured parallel execution. |
| Pause/resume/cancel and interrupted-task recovery | Partial | Implemented in runner/API; expired leases can be retried with backoff/dead-lettering. Synchronous collector calls cannot be interrupted mid-request; broader restart/concurrency behavior needs integration testing. |
| TTL result cache | Partial | `ProviderCache`; source timestamps survive cache reads and cached replay does not refresh `collected_at`. Cache key remains global module/target, so only public non-user-specific output may enter it. |
| SSE progress and event replay | Partial | `events.py`; investigation events persist and can be replayed by ID, while live fan-out/history remains process-local and not shared across workers. Per-subscriber queues are bounded; saturation now drops the oldest in-memory wake-up without raising on the event loop, and persisted replay remains authoritative. Disconnect cleanup removes empty subscriber buckets; full browser reconnect/backpressure and multi-worker behavior still need integration testing. |
| Audit log | Implemented | DB-backed user/admin actions; no centralized structured runtime logging/metrics. |
| Schema setup | Partial | Idempotent schema helper and Alembic coexist; production migration operating procedure needs consolidation. |
| Provider/module status | Partial | Collector metadata distinguishes implementation/configuration and emits `runtime_health=not_checked`; the module API includes a per-user recent-run summary. No active provider health probes exist. |
| Settings UI/persistence | Not built | Current operational configuration is backend environment variables; module page is not a settings/test-connection manager. |
| Provider Scout | Partial | Authenticated, opt-in GitHub repository and optional Brave web-index search; per-user candidate metadata persistence, bounded metadata-only GitHub signal score, and analyst review/rejection. External phrase disclosure is required. Search results are untrusted; candidate URLs are not fetched and candidates are never installed/executed. See [Provider Scout notes](PROVIDER_SCOUT.md). |

## Registered collectors — 38 instances

Exact module IDs from `collectors/registry.py`; target associations are collector support declarations, not provider counts.

| Area | Module IDs | Status and limits |
|---|---|---|
| DNS, domain, certificates and site metadata | `domain.dns`, `domain.rdap`, `domain.ct`, `domain.tls`, `web.metadata`, `web.social`, `web.footprint` | Implemented public-source lookups. DNS/certificate/shared hosting observations do not prove common ownership. |
| URL and public network/IP | `web.url`, `network.rdap`, `ip.geolocation`, `ip.internetdb`, `ip.ports`, `network.asn` | Implemented/partial. `ip.ports` is light active probing, disabled by default and requires backend opt-in; restrict it to authorized, public scope. Public IP/ASN observations are not attribution to an individual. |
| Threat, vulnerability, hash and certificate indicators | `threat.intel`, `threat.hash`, `cert.ct`, `threat.vuln_intel` | Implemented/partial with feed availability, quota and optional-key limits. No live uptime is asserted. |
| Email and breach exposure | `email.dns`, `email.breaches`, `email.platforms`, `breach.universal` | Implemented/partial; HIBP optional key, other upstream availability varies. Domain/MX and handle pivots are not mailbox/identity proof; credential contents are excluded. |
| Username/social/name | `username.platforms`, `username.connections`, `social.deep_extract`, `web.mentions`, `social.search`, `name.identity` | Existing public checks/extractors are best-effort and platform-specific. A new bounded username candidate engine parses supplied tokens, normalizes accents/case, proposes explainable variants, applies syntax rules for 9 platforms and builds manual profile links; it does **not** check availability. No uniform Story capability or private account access. |
| Public development/apps/Google | `github.deep`, `apps.google_ecosystem`, `google.gaia`, `google.assetlinks`, `google.drive`, `apps.store` | Public APIs/indexes and curated catalog/store searches. Store listings and shared handles are not proof of target ownership. Numeric Google IDs are not cross-mapped across namespaces. |
| Search and organization | `dorks.osint_search`, `web.discovery`, `org.public_profile` | Existing passive dorks/index discovery and organization metadata; contextual query suggestions are not executed. Provider Scout separately searches GitHub and optional Brave for recommendation-only tool/source candidates; it is not a provider broker and does not fetch or execute results. Search results do not prove source accessibility. |
| Phone, crypto, image | `phone.intel`, `crypto.blockchain`, `image.metadata` | Public/format/ledger metadata with limitations. Phone numbering region is not current location or subscriber identity; image reverse-search is not a guaranteed API. |

### Provider and platform integrations

| Integration | Status | Actual scope |
|---|---|---|
| Have I Been Pwned v3 | Gated | Optional backend `HIBP_API_KEY`; metadata only. |
| XposedOrNot / Hudson Rock | Partial | Public feed lookups where endpoints respond; availability and terms may change. |
| NVD / CISA KEV, OTX, abuse.ch, RIPEstat, InternetDB | Partial / Gated | Public feed/API capabilities and optional keys/quotas vary per adapter. No active health-monitoring service. |
| Google OAuth owner profile | Gated | PKCE + matching verified connected account; encrypted server token. |
| Google Play Games | Gated / Partial | Documented connected-owner `players.get(me)` profile with Games scope; no arbitrary player lookup/global history. |
| Google Calendar | Gated / Partial | Explicitly requested primary-calendar events with separate scope/consent. |
| Workspace Admin customer metadata | Gated / Partial | Admin SDK `customers.get(my_customer)` with separate admin scope; no Chat entities/users/messages. |
| Anthropic / OpenAI-compatible / Ollama | Gated | Backend environment configuration; analyst and prompt workflows only, not autonomous multi-agent job execution. |
| Public search providers | Partial | Existing dork/index queries and fixed public search paths; no configurable Google/Bing/Brave provider broker or dynamic fallback engine. |
| TikTok/Instagram stories or uniform all-platform data | Not built | Do not label videos as Stories or infer unavailable operations. |

## Intelligence, evidence and reporting

| Capability | Status | Current implementation / limits |
|---|---|---|
| Entity/relationship/evidence persistence | Implemented | `correlation.py`; source, URL, timestamps, confidence/reliability, verification tier and hashes. |
| Entity resolution and analyst decisions | Implemented | `resolution.py`; proposals/decisions exist, but no match solely by similar identifier should be accepted automatically. |
| Contradiction detection and hypotheses | Implemented / Partial | `contradictions.py`, `analysis.py`; heuristic/model hypotheses remain analysis, not source evidence. |
| Graph metrics, layouts, filtering and path | Implemented / Partial | `graph_engine.py`, `GraphPage.tsx`; UI covers graph workflows, not a distributed live graph stream. |
| Map Intelligence & geospatial corroboration | Implemented | `services/map_intelligence.py`, `MapPage.tsx`, `ArgusWorldMap.tsx`; extracts direct/network/social/image geo evidence with provenance, collapses same-provider duplicates, applies heuristic 0–100 independent-source scoring & contradiction penalties, separates phone numbering-plan context, supports Leaflet clustering/heatmap/GeoJSON boundaries/filters/timeline, and provides bounded cached Nominatim geocoding. |
| Historical snapshots/timeline | Implemented / Partial | `temporal.py`; retention policy and robust source change monitoring remain incomplete. |
| JSON / CSV / HTML / Markdown / PDF report endpoints | Implemented / Partial | `reporting.py` and API; PDF is a minimal custom text renderer, not premium paginated report layout. Verify redaction and spreadsheet/HTML safety per format. |
| AI analyst and task prompt approvals | Partial / Gated | Configured model required for external LLM use; no autonomous specialized-agent orchestration. |
| MCP server | Implemented / Partial | Stdio server; deployment exposure/permissions need review per integration. |
| Plugin manifests and subprocess execution | Partial | Manifest/policy checks and subprocess; not an OS-level sandbox or arbitrary public plugin marketplace. |
| Username candidate generation | Implemented / Limited | `services/username_variants.py` and authenticated `POST /api/v1/usernames/variants`; bounded to 1–100 candidates, nine syntax profiles, explicit aliases, explanation, normalized text similarity, manual URLs and export UI. No availability check, persistence, live lookup or identity inference. |
| Contextual indexed-reference dorks | Implemented / Limited | `services/contextual_dorks.py` and authenticated `POST /api/v1/dorks/contextual`; bounded exact-phrase/handle/post URL suggestions with date operators and direct Google/Bing/Brave links. Suggestion-only; providers are not queried and snippets are not evidence. |

## Frontend surfaces

| Surface | Status | Current implementation |
|---|---|---|
| Dashboard | Implemented | Real DB investigation/evidence/run metrics; no real provider-health dashboard. |
| Investigations and workspace | Implemented | Targets, collection controls, evidence, entities, reports, app and breach panels. |
| Entity explorer/search | Implemented / Partial | Search and entity listings; pagination and end-to-end workflow coverage can improve. |
| Social/email/phone/domain/web/media/geo | Implemented / Partial | Dedicated Map Intelligence workspace (`/map`, `/investigations/:id/map`, workspace `Map Intelligence` tab) plus Image2Location workbench (`PalantirImageGeoPanel.tsx`). Social/email/phone capabilities remain distributed across workspace tabs/modules; username workbench is generation/review only. |
| Graph | Implemented / Partial | React Flow exploration, layouts/filters; node actions and live updates remain incomplete. |
| AI analyst/intelligence/dorks | Implemented / Gated | UI surfaces work with available server features; AI depends on model config. |
| Module marketplace/data sources | Partial | Lists static collectors/plugins/integration summaries; no config, health test, priority or real fallback manager. |
| Settings | Partial | Existing utility/settings page is not a complete persisted settings center. |
| Reports/users/audit | Implemented / Partial | Report downloads and admin utilities exist; no E2E coverage for complete export/access workflows. |

## Not implemented / explicitly out of scope

- Automatic arbitrary website/tool discovery and execution.
- Production provider-priority/fallback, live health probes and per-provider latency/failure metrics.
- Complete capability-equivalent adapters across all named social platforms, including Stories.
- Autonomous bounded multi-agent execution with budgets, costs and approval controls.
- Distributed durable queue, multi-worker atomic claims and cross-process SSE transport.
- Full persisted settings center, encrypted secret vault and API secret management UI.
- MFA/SSO/password reset, hosted multi-tenant organization security, retention scheduler and validated backup/restore.
- OS-level plugin sandbox.
- Private message, private-account, login-gated, CAPTCHA/paywall-restricted data collection (intentionally out of scope).
