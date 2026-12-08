# ARGUS Architecture Audit (historical)

> This document records the earlier app-store attribution audit. It is retained as implementation history; see the current, broader audit in [AUDIT.md](AUDIT.md), current architecture in [ARCHITECTURE.md](ARCHITECTURE.md), and current [ROADMAP.md](ROADMAP.md).

Audit date: 2026-12-07
Scope: `backend/` (FastAPI), `frontend/` (React + TypeScript), `docs/`, deployment scripts.
Method: source inspection, live module execution, and the backend test suite
(`backend/.venv/Scripts/python.exe -m pytest -q` → 66 passed).

## 1. Repository shape

```
backend/
  app/
    main.py                 FastAPI app, ~100 /api/v1 routes
    models.py               SQLAlchemy models (investigations, entities, evidence, relationships, ...)
    schemas.py              Pydantic request/response schemas
    core/                   config, database, migrations, security
    collectors/             38 collector modules + registry + safe_http
    services/               planner, runner, correlation, analysis, reporting, graph, ...
    data/                   play_packages_catalog.json.gz (25,000 verified Play packages)
  alembic/                  schema migrations
  tests/                    15 test files, 66 tests
frontend/
  src/pages/                10 pages (Dashboard, Workspace, Graph, Analyst, Intelligence, Dorks, ...)
  src/components/           panels + ui primitives
  src/lib/                  API client and shared types
```

## 2. Runtime layers

1. **API layer (`app/main.py`)** — authentication (JWT), investigations, entities,
   evidence, correlation, graph, exports, apps catalog, dorks, plugins, AI mode, MCP.
2. **Orchestration (`services/planner.py`, `services/runner.py`)** — SQL-backed task
   queue with budgets, deduplication, retries and rate limiting. No Redis required.
3. **Collection (`collectors/*`)** — 38 passive collectors behind a common
   `Collector` interface (`module_id`, `supported_types`, `reliability`,
   `rate_limit_rpm`, `collect(target) -> CollectionResult`). Most collector GET/TLS requests use `collectors/safe_http.py` (SSRF-guarded, size/time capped, redirect-limited); fixed-host POST exceptions remain tracked in `docs/TECHNICAL_DEBT.md`.
4. **Normalization & persistence (`services/correlation.py`)** — converts collector
   output into entities, evidence and relationships with provenance, reliability and
   observation tiers.
5. **Analysis (`services/analysis.py`, `resolution.py`, `contradictions.py`,
   `graph_engine.py`, `reporting.py`)** — app matrix, entity resolution, contradiction
   detection, graph metrics, report generation.
6. **Presentation (`frontend/`)** — React Query data layer, investigation workspace,
   graph explorer, evidence explorer, module status, exports.

## 3. Data flow (investigation)

```
target → targets.detect_target_type → planner selects collectors
       → runner executes (budgeted, rate-limited) → CollectionResult
       → correlation normalizes to Entity / Evidence / Relationship (+ confidence)
       → analysis builds summaries, app matrix, hypotheses, graph
       → reporting exports JSON/CSV/HTML/MD/PDF
       → SSE streams progress to the workspace
```

## 4. Implemented vs. interface-only (honest assessment)

| Area | Status | Evidence |
|---|---|---|
| Collector registry + 38 modules | **Implemented** | `registry.COLLECTORS` length 38; modules executable |
| SQL task queue, retries, budgets | **Implemented** | `planner.py`, `runner.py`, tests |
| Evidence provenance + contradictions | **Implemented** | `correlation.py`, `contradictions.py`, tests |
| Entity resolution | **Implemented** | `resolution.py`, tests |
| Graph API + metrics | **Implemented** | `graph_engine.py`, `GraphPage.tsx` |
| App Store / Play discovery | **Implemented and corrected in this change** | see §5 |
| Google owner profile / primary Calendar | **Implemented, optional and consent-gated** | Owner-matched OIDC profile and explicit primary-calendar collection; encrypted server-side credentials; setup required |
| Google Play Games owner profile | **Partial, documented API and consent-gated** | `players.get(me)` for connected owner returns profile fields; no arbitrary lookup or global history; setup and Games scope required |
| Workspace customer metadata | **Partial, admin-gated** | Admin SDK `customers.get(my_customer)` only; no Chat-specific entities, user enumeration or messages |
| AI analyst | **Implemented, provider-gated** | works only with a configured LLM; degrades otherwise |
| Plugin SDK | **Implemented** (subprocess-isolated) | `plugins.py`; no OS-level sandbox |
| Multi-node horizontal scale | **Not implemented** | documented in `DEVELOPMENT_STATUS.md` |
| MFA / SSO / password reset | **Not implemented** | documented in `DEVELOPMENT_STATUS.md` |

No feature was found that is presented as complete while being a hard-coded stub,
with one exception that this audit fixed: app-store results were being attributed
across stores by list position (see §5).

## 5. Defect found and corrected: cross-store app attribution

**Symptom.** `lookup_public_app("instagram")` returned Apple records whose
`play_package` values belonged to different apps:

```
Instagram   play=com.instagram.android   (correct)
TikTok      play=com.instagram.airwave   (WRONG)
Snapchat    play=com.instagram.barcelona (WRONG)
Facebook    play=com.instagram.moonshot  (WRONG)
```

**Root cause.** In `backend/app/collectors/apps_osint.py`, Google Play search
results were merged into Apple results **by list index** (`apps[idx]["play_package"]
= pkg`), and catalog matches were merged the same way. Two independent stores
return different orderings, so index alignment silently mislabels apps.

**Fix.** The merge was replaced with evidence-based matching:

* cross-store identity requires app-name *and* developer corroboration
  (`_cross_store_score`), or a curated human-verified mapping;
* otherwise the Play package is left empty and the record keeps its own store;
* search noise is filtered by token-level relevance (`_is_relevant`);
* catalog ranking uses match quality then installs (`_relation_score`);
* every record now carries `store`, `match_type`, `verified`, `confidence`,
  `confidence_basis` and `provenance`;
* results below `MIN_REPORTABLE_CONFIDENCE` (0.68) are not reported as findings.

**Verification.** `backend/tests/test_apps_attribution.py` (9 tests) plus the full
suite (66 passed). Live check: `lookup_public_app("instagram")` now returns only
`Instagram → com.instagram.android` with `match_type=curated_mapping`.

## 6. Security posture (summary)

* All collector HTTP is SSRF-guarded via `safe_http.py`; URL/redirect/size limits.
* Secrets come from environment variables (`core/config.py`); no hardcoded keys.
* JWT auth on all `/api/v1` routes except registration/login.
* Plugin execution is subprocess-isolated with a stripped environment and timeout.
* Gaps: no MFA/SSO, no encrypted secret vault, no OS-level sandbox for plugins.
  See `docs/SECURITY.md` and `docs/TECHNICAL_DEBT.md`.


## Follow-up verification — 2026-12-07

The live registry still contains **38 collector instances** (`len(COLLECTORS)`), and the actual test suite now contains 69 passing tests. The earlier reported 66-test run is a previous audit snapshot. A baseline `compileall` exposed a Python 3.11-invalid nested f-string in `phone_osint.py`; it was fixed before the follow-up suite.

The follow-up correctness pass also removed an unsafe Google-ID conflation: People API `resourceName` values are not treated as GAIA IDs, numeric GAIA-shaped input is not reused as a Maps/Blogger/Play Developer ID, and operator OAuth data is not attached to unrelated targets. The current numeric-only flow is intentionally unverified.

The follow-up correctness pass tightened app attribution and confidence: app-store listing verification is separate from target ownership, ordinary Google Play text-search results are candidates only, app-matrix confidence no longer treats a catalogue entry or breach hit as active-account proof, and service aliases require exact normalized names. Phone output now labels numbering-plan region and original carrier metadata with explicit limitations. See `CHANGELOG.md` and the latest section in `DEVELOPMENT_STATUS.md`.

Remaining verified debt includes direct fixed-host `requests.post` calls, uncached live app lookup fan-out, synchronous live enrichment, missing app-matrix evidence-ID joins, and a frontend bundle larger than the current 500 kB advisory threshold. Frontend dependencies install with 8 npm audit advisories; no forced upgrades were applied.
