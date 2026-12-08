# ARGUS architecture (baseline)

## System overview

ARGUS is a local-first, single-instance OSINT workspace. The default installation is intentionally lightweight for Termux: a React/Vite SPA is compiled to static assets, FastAPI serves the SPA and JSON API, SQLAlchemy persists data to SQLite, and FastAPI background tasks execute passive collectors. A PostgreSQL option is supplied for Docker deployments. Redis/Celery are not wired into this baseline; the current runner is in-process and should be replaced by a durable queue before horizontal scaling.

```text
Mobile/Desktop Browser
        |
        | HTTPS in production / loopback HTTP for local Termux
        v
React + TypeScript + Vite + TanStack Query + Zustand
        |
        | Authorization: Bearer <signed token>
        v
FastAPI API  ---------------------- OpenAPI (/docs in development)
        |
        +-- Auth / owner-scoped access / audit trail
        +-- Investigation and evidence APIs
        +-- Passive collector registry
        +-- Correlation and normalization service
        +-- Evidence-bound analyst service
        +-- JSON / CSV / HTML / minimal PDF reports
        |
        +-- SQLAlchemy -------------------- SQLite (Termux) / PostgreSQL (Docker)
        |
        +-- Background runner
                +-- DNS
                +-- RDAP domain / public IP
                +-- Certificate Transparency
                +-- TLS certificate inspection
                +-- Homepage metadata / headers
                +-- Reverse DNS
                +-- Email-domain MX / SPF / DMARC
```

## Trust boundaries

1. Browser input is treated as untrusted and validated by Pydantic plus target-specific validators.
2. Investigation records are owner-scoped. The account that creates the first user becomes the instance administrator; later accounts must be created by an administrator.
3. Collector HTTP calls use fixed public provider hosts or an explicitly submitted public domain. The safe HTTP client resolves the destination, rejects any non-global address, pins the socket connection to a resolved public IP, allows only ports 80/443, follows only a small number of per-hop validated public RDAP redirects, does not follow a target website homepage redirect, and caps response size.
4. Fetched content is evidence data, never executable instructions. Plugins are manifest-only in this release; arbitrary external code is not loaded into the API process.
5. Provider credentials and LLM credentials are read from backend environment variables only.
6. LLM analysis receives a bounded evidence context and is instructed to treat all collected data as untrusted. A local evidence summary is used when no provider is configured.

## Database schema

| Table | Purpose | Important fields |
|---|---|---|
| `users` | Local accounts | email, password_hash, role, is_active |
| `investigations` | Owner-scoped investigation metadata | public_id, owner_id, target_type, target, status |
| `entities` | Normalized discoveries | investigation_id, entity_type, normalized_value, data_json, confidence |
| `relationships` | Evidence-explained edges | source_entity_id, target_entity_id, relationship_type, explanation, confidence |
| `evidence` | Source provenance | module_id, source_name, source_url, collected_at, evidence_hash, verification_status |
| `module_runs` | Per-module execution records | module_id, status, timestamps, found_count, error_message |
| `audit_logs` | Security-relevant user actions | user_id, action, resource_type, resource_id, details |

The `entities` table has a uniqueness constraint on `(investigation_id, entity_type, normalized_value)`. Relationships are de-duplicated by investigation, endpoints and type. Raw response bodies are not retained; normalized observations and SHA-256 evidence fingerprints are persisted to reduce unnecessary data retention.

## Evidence confidence and subject attribution

A public app-store listing is a claim about the listing and its publisher, not by itself a claim that an investigated person or organization owns that app. `AppStoreCollector` therefore keeps listing confidence separate from target-match confidence: an exact publisher website-domain match can establish a source-backed publisher relationship; ordinary search results remain low-confidence candidates (`returned_by_public_store_search`). The app matrix ignores catalog-only matches and does not treat breach exposure as proof of a currently active account. Alias canonicalization is exact-match based to avoid collapsing distinct products with overlapping names.

Google numeric identifiers are namespace-specific. ARGUS does not derive a GAIA ID from an OpenID Connect `sub`, a People API `resourceName`, or assume a GAIA number is also a Maps, Blogger, Play Developer, Play Games, or channel ID. Optional Google OAuth is bound to the active ARGUS user and requires matching verified Google/ARGUS email, an authorized email investigation and explicit consent; it retrieves OIDC profile, optionally the connected owner's documented Play Games `players.get(me)` profile, and optionally the owner's primary Calendar only. See `docs/GOOGLE_OWNER_OAUTH.md` for implementation and unavailable fields.

Phone-derived region and carrier fields are numbering-plan metadata. They do not establish subscriber identity, residence, current carrier, or current location. These limits are carried with the normalized observation and relationship explanation.

The current registry contains **38 collector instances**. This count refers to registered collectors, not source providers, platforms, or supported target combinations.

## API contract

All application endpoints are under `/api/v1`. Except health and first-run auth status, routes require a bearer token. Responses are JSON unless an export route is requested.

| Method | Route | Purpose |
|---|---|---|
| GET | `/api/health` | Health check |
| GET | `/api/v1/auth/status` | First-run initialization status |
| POST | `/api/v1/auth/register` | First administrator only |
| POST | `/api/v1/auth/login` | Issue bearer token |
| GET | `/api/v1/auth/me` | Current account |
| GET | `/api/v1/dashboard` | Dashboard metrics |
| GET | `/api/v1/modules` | Module and integration catalog |
| GET/POST | `/api/v1/investigations` | List / create investigations |
| GET/DELETE | `/api/v1/investigations/{id}` | Read / delete investigation |
| POST | `/api/v1/investigations/{id}/run` | Queue all supported modules |
| POST | `/api/v1/investigations/{id}/modules/{module_id}/run` | Queue one module |
| POST | `/api/v1/investigations/{id}/cancel` | Request cancellation |
| GET | `/api/v1/investigations/{id}/graph` | React Flow nodes and edges |
| GET | `/api/v1/investigations/{id}/evidence` | Evidence ledger |
| GET | `/api/v1/investigations/{id}/report.{pdf,csv,json,html}` | Export report |
| POST | `/api/v1/investigations/{id}/analyst` | Evidence-bounded analyst response |
| GET | `/api/v1/entities` | Owner-scoped entity explorer |
| GET | `/api/v1/search?q=...` | Search entities and evidence |
| GET/POST | `/api/v1/users` | Admin list / provision analyst |
| GET | `/api/v1/audit-logs` | Admin audit log |

The interactive OpenAPI specification is available at `/docs` outside production mode.

## API request examples

Create a domain investigation:

```bash
curl -sS http://127.0.0.1:8000/api/v1/investigations \
  -H "Authorization: Bearer $ARGUS_TOKEN" \
  -H 'Content-Type: application/json' \
  -d '{"title":"Example Corp perimeter","description":"Approved external review","target_type":"domain","target":"example.com"}'
```

Start collection:

```bash
curl -X POST http://127.0.0.1:8000/api/v1/investigations/1/run \
  -H "Authorization: Bearer $ARGUS_TOKEN"
```

## Engineering decisions

- **Termux-first runtime:** SQLite and a lightweight in-process runner avoid requiring root, Docker or a separate queue daemon on Android.
- **No intrusive network features:** No port scanner, exploit runner, login attempt, password discovery, hidden-content extraction or bypass logic is included.
- **Conservative correlations:** Relationships describe the exact observation (DNS answer, certificate SAN, PTR, RDAP range). They do not assert common ownership.
- **Explicit integration status:** An API key being present is not represented as a successful provider lookup. Integrations that are not implemented are marked as not wired/enabled.
- **No fake test results:** `DEVELOPMENT_STATUS.md` records only commands actually run in this delivery.

## Scaling path

For a multi-user production deployment, add Alembic migrations, durable Celery/Redis or another persistent queue, PostgreSQL, object storage with retention policies, rate limiting backed by Redis, MFA, organization membership and RBAC, encrypted secret vault integration, per-tenant quotas, structured monitoring, and an isolated plugin runner. Do not expose the current local Termux server directly to the internet.
