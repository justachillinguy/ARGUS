<p align="center">
  <picture>
    <source media="(prefers-reduced-motion: reduce)" srcset="docs/assets/argus-hero.png">
    <img src="docs/assets/argus-hero.gif" alt="ARGUS eye and evidence network emerge from darkness; a crimson scan reveals connected public-source signals before the title Every Signal Has a Story." width="1200">
  </picture>
</p>
<h1 align="center">ARGUS</h1>
<p align="center">
  <strong>EVERY SIGNAL HAS A STORY.</strong><br>
  <em>Evidence first. Intelligence connected.</em><br><br>
  An evidence-led workspace for authorized public-source research: organize investigations, preserve provenance, examine relationships, and keep conclusions tied to their sources.<br><br>
  <a href="#get-started">Quick start</a> · <a href="docs/ARGUS_7_CAPABILITY_AUDIT.md">Capability audit</a> · <a href="docs/FEATURE_INVENTORY.md">Feature inventory</a> · <a href="docs/SECURITY.md">Security</a> · <a href="docs/FIRST_RELEASE_AUDIT.md">Release gates</a>
</p>

> **Release status: NO-GO.** ARGUS is a local-first, pre-release application—not a security-certified or production-ready service. The current release gates include unresolved security, recovery, accessibility, legal ownership and deployment verification. The root MIT text still has an unconfirmed rights-holder placeholder. No production deployment or public release is claimed.

---

## What ARGUS does

ARGUS gives an analyst one place to turn authorized public-source observations into a traceable investigation. It stores targets, entities, relationships, evidence and analyst work in SQLite for local use, with an optional PostgreSQL Compose configuration. Provider results are not automatically facts: source quality, access, freshness and terms vary, and the analyst remains responsible for verification.

### Six parts of an investigation

| | | | |
|---|---|---|---|
| **DISCOVER** | Run selected, bounded public-source collectors and explicitly consented search providers. | **INVESTIGATE** | Keep targets, scope, collection history, evidence and analyst notes with an investigation. |
| **CONNECT** | Review explainable entity-resolution proposals, relationships, contradictions and hypotheses. | **EXPLORE** | Navigate graph views, filters, paths and timelines; page boundaries are reported, not hidden. |
| **VERIFY** | Follow source URLs, timestamps, provenance, confidence and verification state back to records. | **REPORT** | Generate JSON, CSV, HTML, Markdown or a minimal PDF and exchange bounded investigation bundles. |

**Workflow:** `Target → Discovery → Evidence → Correlation → Graph → Analyst review → Report`

```mermaid
flowchart LR
  T[Authorized target and scope] --> C[Selected collectors]
  C --> E[Evidence with source and timestamps]
  E --> N[Entities and candidate relationships]
  N --> R[Explainable resolution and contradiction review]
  R --> G[Graph, timeline and search]
  G --> A[Analyst decisions and annotations]
  A --> P[Report or portable investigation bundle]
```

## The workspace

ARGUS has a React/TypeScript single-page application for dashboard, investigation lists/workspaces, graph, search, Search Fabric, Provider Scout, username candidate generation, reports, modules and account utilities. The interface uses an obsidian, crimson and silver palette and includes route splitting, mobile navigation, visible focus and reduced-motion styling.

**Authentic product screenshots are not included in this revision.** The current environment did not provide a browser-based visual review workflow, and generated mockups would misrepresent the running application. The README hero is original illustrative artwork—not a screenshot or a claim about a live deployment.

## Capability boundaries

- **Collection:** 38 collector instances are registered; this is not a provider uptime or completeness claim. Many operations are best-effort, fixture-tested and provider-dependent. Unsupported, gated, blocked or empty outcomes must not be interpreted as positive findings.
- **Targets:** the parser validates supported domains, URLs, public IPs, email, username, phone, organization and indicator types. It is not a universal parser for every app, repository or social-profile URL.
- **Search:** local SQL keyword/NL queries cover a subset of entities and evidence. Search Fabric can query explicitly selected SearXNG and GitHub adapters with consent. Search-index results are leads, not fetched or verified pages. There is no SQLite FTS5/PostgreSQL full-text index yet.
- **Graph:** pathfinding, filters, bundles and metrics exist, with an explicit page-boundary limitation: relationships whose endpoint entities are on another page are not loaded on the current page. Do not assume the visible graph is the complete investigation graph.
- **Social:** public checks are uneven and platform-specific. Username variants are candidates, not availability checks or identity matches. Stories, private accounts/messages and access-control bypasses are not supported.
- **Google and AI:** Google access is optional, owner-bound and scope/consent gated. Model output is analysis—not source evidence—and requires operator configuration.
- **Tasks and events:** task records, leases and event replay exist, but collectors run synchronously and sequentially through FastAPI `BackgroundTasks`; live SSE fan-out is process-local. This is not a horizontally scalable worker service.
- **Portability:** investigation bundles are bounded exchange files, not a complete database/media backup. A paired backup/restore procedure has not been tested.

See the [ARGUS 7 capability audit](docs/ARGUS_7_CAPABILITY_AUDIT.md) for source paths, test references, working/partial/missing classifications and next priorities.

## Get started

### Local development — SQLite

Requirements: Python 3.11, Node.js `^22.12.0`, and npm.

```bash
cd backend
python -m venv .venv
# macOS/Linux: source .venv/bin/activate
# Windows PowerShell: .venv\Scripts\Activate.ps1
python -m pip install --require-hashes -r requirements-dev.lock
cp .env.example .env          # PowerShell: Copy-Item .env.example .env
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

In another terminal:

```bash
cd frontend
npm ci
npm run dev
```

Open the Vite URL shown in the terminal. The development proxy routes `/api` to the local API. Create the first administrator from the UI. For bundled installs, environment settings, troubleshooting and local database paths, see the [installation guide](docs/INSTALL.md).

### Other documented paths

- [Docker Compose](docs/RELEASE.md) — optional PostgreSQL configuration; runtime and recovery are not verified here.
- [Android / Termux](docs/TERMUX.md) — local SQLite workflow; not a public deployment.
- [Vercel frontend](docs/VERCEL.md) — native Git deployment of static frontend files only. Configure `VITE_API_BASE` to a real, separately operated HTTPS API; no production URL is supplied or claimed.

## Under the hood

- **React 18, TypeScript, Vite** power the analyst interface; React Flow renders the graph.
- **FastAPI** exposes the API and launches the current synchronous sequential task runner.
- **SQLAlchemy** persists users, investigations, targets, evidence, relationships, tasks and event records to SQLite or configured PostgreSQL.
- **Collectors** implement explicit, bounded adapter operations; the shared safe HTTP client constrains public GET/TLS and exact-host allowlisted POST requests.
- **Correlation and graph services** normalize evidence, calculate explainable signals and expose filtered graph/path operations. Correlation is not proof of identity.
- **Search Fabric** normalizes opted-in search-index results and provenance; optional SearXNG runs as a separate AGPL-3.0 service.
- **AI/reporting services** create analyst-facing hypotheses or output formats; generated hypotheses stay separate from collected observations.

The architecture and boundary decisions are described in [ARCHITECTURE.md](docs/ARCHITECTURE.md). The current implementation is concentrated in `backend/app/main.py`; it has not yet been fully separated into routers.

## Privacy, safety and security

Use ARGUS only for an authorized and proportionate purpose. Do not use it to intrude, stalk, doxx, access accounts, bypass authentication/CAPTCHAs/paywalls, or evade provider restrictions. Public search hits, shared hosting, store listings, handles and model hypotheses do not prove ownership or identity.

Passwords are scrypt-hashed and API sessions are signed, expiring bearer tokens. Server-side logout now revokes all sessions for that account; a database uniqueness constraint arbitrates first-admin registration, and uploaded media is served with header authentication plus owner checks. Configurable auth/API rate limits, password reset, MFA, SSO, independent security review and a complete retention workflow remain open. Local databases and upload media are not application-encrypted at rest. Keep secrets, databases and backups protected, and review external-provider privacy and terms before sending queries.

Read [SECURITY.md](docs/SECURITY.md), [TECHNICAL_DEBT.md](docs/TECHNICAL_DEBT.md) and the [first-release audit](docs/FIRST_RELEASE_AUDIT.md) before any hosted use.

## How ARGUS is made

ARGUS is designed local-first so a single analyst can explore and preserve work without requiring a distributed service stack. SQLAlchemy supports SQLite for local use and PostgreSQL for the documented container option. Collector adapters normalize selected public observations into evidence, entities and relationships; correlation services retain provenance and present possible relationships for analyst review. React Flow is used for navigable graph views, while FastAPI keeps API and provider credentials on the server side. Search providers are explicit adapters rather than silent fallbacks. AI helpers are bounded analysis tools: they do not turn model output into verified evidence.

Those choices favor inspectability and local operation, but the current worker, process-local live event transport, search index, migrations and recovery procedures are not yet production-complete.

## Validation

No GitHub Actions workflows are active. Vercel native Git integration gates the **frontend only** with `npm ci` and `npm test && npm run build`; it does not run backend tests or deploy the API. For local release-candidate checks, install the backend development lock and `pip-audit`, then run:

```bash
./scripts/release_check.sh
```

This runs backend compilation and tests, focused security/portability/graph/search/task tests, Python dependency audit, frontend clean install/audit/tests and TypeScript/Vite build. It does not verify Docker/PostgreSQL, SearXNG startup, live providers, Vercel deployment, browser E2E, screen readers, responsive screenshots or backup/restore. See [RELEASE.md](docs/RELEASE.md) for exact limits.

## Documentation

- [ARGUS 7 capability audit](docs/ARGUS_7_CAPABILITY_AUDIT.md)
- [Feature inventory](docs/FEATURE_INVENTORY.md)
- [Architecture](docs/ARCHITECTURE.md)
- [Product completion checklist](docs/PRODUCT_COMPLETION_CHECKLIST.md)
- [Vercel frontend setup](docs/VERCEL.md)
- [Security and privacy](docs/SECURITY.md)
- [First-release NO-GO gates](docs/FIRST_RELEASE_AUDIT.md)
- [Release and operations runbook](docs/RELEASE.md)
- [Termux guide](docs/TERMUX.md)
- [Third-party notices](THIRD_PARTY_NOTICES.md)
- [Changelog](CHANGELOG.md)

## Contributors and license

Contributors are credited through the reviewed Git history; do not infer copyright ownership from commit authorship. The root [`LICENSE`](LICENSE) contains MIT text with an **unconfirmed rights-holder placeholder**. Do not assert that ARGUS is distributable under MIT until the actual rights holder(s) confirm ownership and authority. Third-party components retain their own licenses; SearXNG is a separately deployed AGPL-3.0 service and psycopg declares LGPL-3.0-only. See [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md); legal review remains open.
