# ARGUS Architecture Audit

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
   `rate_limit_rpm`, `collect(target) -> CollectionResult`). All outbound HTTP goes
   through `collectors/safe_http.py` (SSRF-guarded, size/time capped, redirect-limited).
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
| Google Play *private* library / Play Games history | **Credential-gated** | requires user OAuth (`GHUNT_OAUTH_TOKEN` / `GOOGLE_PLAY_OAUTH_TOKEN`); UI states this |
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
