# ARGUS Implementation Roadmap

Baseline: 2026-12-07. Ordered by user-visible accuracy and reliability first,
then scale. Each item states the concrete acceptance check.

## P0 — Accuracy and trust (this cycle)

1. **App-store attribution correctness** — *done*
   - Cross-store identity only on name+developer corroboration or curated mapping.
   - Acceptance: `tests/test_apps_attribution.py` passes; `lookup_public_app("instagram")`
     returns `Instagram → com.instagram.android` only.

2. **Honest confidence everywhere on app results** — *done*
   - Every record carries `verified`, `confidence`, `confidence_basis`, `provenance`.
   - Acceptance: no record below `MIN_REPORTABLE_CONFIDENCE` is reported as a finding.

3. **Apps endpoints always 200** — *done*
   - `/apps/catalog`, `/apps/important`, `/apps/play-live` degrade gracefully.
   - Acceptance: simulated dependency failure returns `items: []` + `warnings`.

4. **Boundary-aware service aliasing** — *next*
   - Fix `analysis._service_key` substring matching (`notion` vs `notion calendar`).
   - Acceptance: unit test where *Notion Calendar* and *Notion* remain distinct rows.

5. **Evidence-weighted app-matrix probability**
   - Replace the hard-coded `0.94/0.92/0.88/0.72` with an aggregation over evidence
     count, source reliability and contradictions.
   - Acceptance: matrix score changes when contradictory evidence is added.

## P1 — Performance and reliability

6. **Cache + rate-limit `lookup_public_app`**
   - TTL cache keyed by `(term, limit)`, shared per-host limiter.
   - Acceptance: repeated identical lookups issue zero extra HTTP requests within TTL.

7. **Async live Play enrichment**
   - Move `/apps/play-live` live fetches to the task queue with streaming updates.
   - Acceptance: endpoint p95 < 300 ms with cold cache.

8. **Recorded-fixture parsing tests for Play/Apple markup**
   - Snapshot real listing HTML; assert parser output; assert graceful degradation
     when markup changes.
   - Acceptance: fixture test suite green; parser returns `verified=False` on unknown markup.

9. **Structured logging + error metrics**
   - Add a logger, log exceptions in degraded endpoints, expose counts.
   - Acceptance: simulated outage produces a log line and a non-zero counter.

## P2 — Platform hardening

10. **MFA / SSO / password reset**
11. **Encrypted secret vault** for API keys/OAuth tokens
12. **Distributed queue** (`SKIP LOCKED` workers or Celery/Redis) for multi-node scale
13. **OS-level plugin sandbox** (container/seccomp) around the subprocess runner
14. **`safe_http_post`** and migration of the six direct `requests.post` call sites

## P3 — Analyst experience

15. Per-source reliability dashboard (observed vs configured reliability)
16. Report diffing between investigation snapshots
17. Frontend tests for workspace app matrix, confidence badges, and export flows

## Definition of done for any item

* Code + tests merged.
* `backend/.venv/Scripts/python.exe -m pytest -q` green.
* `cd frontend && npm run build && npm test` green (when frontend touched).
* `DEVELOPMENT_STATUS.md` and `CHANGELOG.md` updated.
* No feature is marked complete unless an automated test or a reproducible manual
  check demonstrates it.
