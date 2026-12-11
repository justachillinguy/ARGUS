# ARGUS architecture

This is the current-state architecture of the existing ARGUS repository. It documents implemented behavior separately from planned direction. See [AUDIT.md](AUDIT.md) for findings and [ROADMAP.md](ROADMAP.md) for ordered acceptance criteria.

## System at a glance

The current release lineage is recorded in the [next-generation audit](NEXT_GENERATION_AUDIT.md). The web/PWA, Windows shell and both Android editions share the React frontend. Connected Android uses Termux or a remote backend. Standalone runs a guarded FastAPI instance, a scoped SQLite worker and app-private files. The [capability response](CAPABILITIES.md) describes the engine the client actually reached.

ARGUS is a local-first, single-instance investigation workspace. It uses a React/TypeScript SPA, FastAPI API, SQLAlchemy persistence and an in-process task runner. SQLite is the default for a lightweight install; Docker includes a PostgreSQL option. The current web process is not a horizontally scalable worker architecture.

```text
Analyst browser
  React 18 + TypeScript + Vite
  React Router | TanStack Query | Zustand | React Flow
         | bearer token; relative /api requests
         v
FastAPI application (backend/app/main.py)
  Auth + owner-scoped investigation APIs + upload/report APIs
  Module catalog + plugin registration + AI/OAuth endpoints
         |                         |
         | SQLAlchemy              | fixed-host/public-source HTTP adapters
         v                         v
SQLite / PostgreSQL       38 registered Collector instances
  users, investigations,        registry.py -> Collector.collect(target)
  targets, tasks, entities,      safe_http.py guards GET/TLS and allowlisted POST
  evidence, relationships,       investigation_events, cache, history
  module runs
         |
         +-- synchronous task runner launched via FastAPI BackgroundTasks
         +-- persisted event log + process-local SSE live fan-out
         +-- correlation / analysis / graph / reporting services
         +-- configured LLM requests (optional; secrets remain backend-side)
```

## Stack and boundaries

| Concern | Implementation | Boundary / limitation |
|---|---|---|
| UI | React 18, TypeScript, Vite, React Router, TanStack Query, Zustand, React Flow | Vitest and Playwright flow tests exist. Visual checks are run separately. |
| HTTP API | FastAPI and Pydantic request schemas, routes mostly in `backend/app/main.py` | Static inspection found 105 route decorator declarations including aliases/repeats and SPA fallback; not 105 unique operations. |
| Auth | Signed bearer JWT; first account is administrator; later accounts provisioned by admin | No MFA, SSO, password reset, auth rate-limit service or organization tenancy. |
| Database | SQLAlchemy 2; SQLite default; PostgreSQL configuration supported | In-process runner and process-local live SSE fan-out limit multi-worker reliability. Schema maintenance is split between custom idempotent migration code and Alembic. |
| Collection | Static registry of 38 collector objects using `Collector.collect(target)` | This is not dynamic provider discovery. Runtime endpoint health is not currently probed. |
| Safe HTTP | `collectors/safe_http.py` pins DNS for public GET/TLS and exact-allowlisted POST destinations; request/response limits and redirects are constrained | Direct `requests.post` calls were removed from `backend/app`; keep all future network adapters on this policy and test provider-specific bounds. No arbitrary URL execution. |
| Plugins | Manifest validation plus subprocess execution | Subprocess isolation is not an OS/container sandbox; only trusted administrator-installed plugin paths should be used. |
| AI | Configurable Anthropic, OpenAI-compatible or Ollama request; evidence-bounded analyst; AI task-prompt/approval workflow | Not a fully autonomous multi-agent system. Model output is an analysis/hypothesis, not primary evidence. |
| Google OAuth | PKCE, matching verified owner account, encrypted tokens, scope-specific and consented API calls | Only documented owner-bound fields/endpoints; no arbitrary account lookup or unsupported private data. |
| Events | Owner-scoped SSE API; SQL-persisted event records/replay plus thread-safe in-memory live fan-out | Durable rows are replayed in ID order, even after a local notification is dropped. A five-second wait bounds idle polling for events written by another process. Subscriber notifications remain process-local. |

## Backend layout

```text
backend/app/
  main.py                 FastAPI app and API route handlers
  schemas.py              Pydantic request contracts
  models.py               SQLAlchemy tables
  core/                   config, database, security, migrations
  collectors/             38 adapters, base result contract, safe HTTP
  services/               planner/runner, correlation, analysis, graph,
                          resolution, reports, AI, plugins, temporal, etc.
  mcp_server.py           MCP stdio entry point
  data/                   curated Play package catalog
backend/tests/            pytest suite; provider calls generally mocked
```

### Collector contract

A collector returns `CollectionResult(entities, relationships, evidence, warnings, metadata)`. Entity observations have a type, value, optional label/data and confidence. Evidence observations have a module/source identity, URL, normalized data, confidence, reliability, verification status and observation tier. Relationships should state the exact observed or inferred link and explain its basis.

The registry is explicit in `collectors/registry.py`; planning uses supported target types and module IDs. Collector metadata currently describes implementation inputs, not a live service-level health status. Do not label a module healthy because it is registered or because an API key is present.

### Collection and persistence flow

```text
target input
  -> targets.normalize_target / detect_target_type
  -> planner creates bounded SQL task rows (mode, target, depth, dedupe key)
  -> runner synchronously invokes one registered collector at a time
  -> safe HTTP/public-source request (subject to adapter limitations)
  -> CollectionResult
  -> correlation.persist_result normalizes and stores entities, edges, evidence
  -> analysis / contradiction / resolution / temporal updates
  -> SSE event (same-process subscribers only)
  -> API/UI/report reads
```

The SQL queue records tasks, retries, leases and module runs; atomic conditional claims, heartbeats, lease fencing and expired-lease recovery are implemented. Execution is nevertheless launched by FastAPI `BackgroundTasks`, uses blocking collectors, and is sequential in the current runner. It is not a standalone durable worker or parallel/multi-process execution system. Active TCP port checks are disabled by default and require explicit server-side opt-in.

Provider cache is TTL-based and keyed by module and target. Replayed observations retain their original collection time. Historical public breach lookups bypass old cache entries from the prior collector scope. User-specific/authorized/private data must not be placed in this shared public-result cache.

## Database model areas

The models include:

- Accounts and Google OAuth state/connections.
- Investigations, targets, collections and collection membership.
- Entities, relationships, evidence and module-run/task/cache records.
- Entity-resolution proposals/decisions, contradictions and hypotheses.
- Investigation snapshots, change events and monitoring schedules.
- Annotations, saved searches, plugin manifests, audit logs, summaries and AI task prompts.
- Imported intelligence records and extracted attributes.

Raw provider response bodies are generally not stored; normalized evidence JSON, identifiers, timestamps, source URLs and hashes are stored. This still constitutes potentially sensitive investigation data, so retention, purge, backup and per-tenant isolation policy remain necessary before multi-user hosted deployment.

## API groupings

Routes are currently colocated in `main.py` rather than modular routers:

- `/api/health`, `/api/v1/auth/*`, `/api/v1/dashboard`, `/api/v1/modules`.
- `/api/v1/investigations/*` for CRUD, run/pause/resume/cancel, targets, graph, map (`/map`, `/map/geocode`, `/map/summary`), timeline, evidence, hypotheses, contradictions, resolutions, annotations, AI, image/geo, reports and monitoring.
- `/api/v1/entities`, `/api/v1/search*`, `/api/v1/collections*`, `/api/v1/saved-searches*`.
- `/api/v1/apps/*`, `/api/v1/dorks*` (including suggestion-only contextual query compilation), `/api/v1/usernames/variants` (bounded candidate generation only), `/api/v1/plugins*`, `/api/v1/google/oauth/*`, `/api/v1/intelligence/*`, `/api/v1/users`, `/api/v1/audit-logs`.

Most `/api/v1` routes require a bearer token and investigation reads/writes use `owned_investigation`. Health and first-run/auth routes have intentionally different access requirements. Route ownership tests should be extended whenever a router is split.

## Integrations and configuration

Backend `pydantic-settings` loads environment settings. Integration groups include the public XposedOrNot catalog, NVD, OTX/abuse.ch, owner-bound Google OAuth, and optional LLM providers. Several legacy/informational or unused fields are present; see the settings table in `AUDIT.md`. No API credential belongs in React code or a response payload.

A module's configuration status is not provider health. A live health result requires a recorded, deliberate probe with timestamp and sanitized outcome. Search Fabric supports explicitly configured providers and stores source outcomes. Provider Scout presents reviewable candidates.

## Frontend route map

`App.tsx` declares routes for dashboard, investigations/detail, graph, map intelligence (`/map` and `/investigations/:id/map`), entities, search, dorks, the bounded username workbench, intelligence, analyst, reports, modules/data sources, settings, users and audit, behind a protected layout. `UtilityPages.tsx` contains several utility routes in a shared implementation. The 38 collectors are not 38 UI workspaces; coverage is uneven and some pages are aggregated. Username workbench links are syntax-compatible candidates, not verified accounts.

## Security and responsible collection

- Treat request parameters and third-party results as untrusted input.
- Preserve owner scoping on every investigation-derived read/write.
- Use the shared safe HTTP client for public lookups; keep provider hosts/capabilities explicit.
- Do not automatically execute discovered domains/tools. Discovery may recommend only; allowlisted, reviewed adapters execute.
- Do not bypass authentication, CAPTCHAs, private-account restrictions, paywalls or rate limits.
- Keep provider/LLM secrets backend-side and avoid logging them.
- Keep model conclusions labeled as hypotheses and cite evidence IDs/URLs/timestamps.
- Apply bounded budgets, timeouts, response-size limits and audit logging to external work.

See `SECURITY.md` and `PLUGIN_SDK.md` for additional detail. The current controls are a useful foundation, not a completed production security certification.
