# ARGUS technical debt (current)

Audit baseline and test evidence: [AUDIT.md](AUDIT.md). Ordered by correctness, safety and operational impact. Each item is a verified gap in the current source, not a speculative feature request.

## P0 — Execution semantics and freshness

1. **Single-process synchronous runner.** `services/runner.py` runs one blocking collector task at a time inside FastAPI `BackgroundTasks`. SQL conditional claims, worker leases, heartbeats, fencing and stale-lease recovery exist, but do not create a separately supervised worker or bounded parallel execution. Implement and test a worker lifecycle before advertising parallelism or horizontal deployment.
2. **Cache scope remains global.** `ProviderCache` keys use module + target, not owner/consent scope. Continue to restrict this cache to public, non-user-specific collector output. Add typed cache scope before storing any authorization-derived/private data.
3. **Process-local live SSE fan-out.** `services/events.py` persists event rows and replays by ID; only live subscriber notifications/history are in memory and not shared between API processes. Queue saturation is bounded and drops the oldest in-memory notification, with unit coverage. Browser reconnect/slow-client tests and a shared transport are required before multi-instance real-time claims.

## P1 — Egress, secrets and operations

4. **Adapter-level egress semantics still need review.** The direct `requests.post` call sites have been migrated to `collectors/safe_http.py` exact-host allowlists, and a repository search currently finds no direct `requests.post`/`requests.request` calls under `backend/app`. Continue auditing every adapter for documented destinations, timeouts, rate policies, response schemas, safe retries and sanitized errors before adding providers.
5. **No runtime observability.** No centralized structured logging, metrics endpoint, auth/API rate limiting, provider circuit breakers or queue-depth/latency telemetry were found. Do not label providers healthy from configuration state.
6. **Secret management is environment-only.** No encrypted secret vault, key rotation workflow or write-only settings API exists. Keep credentials out of frontend and logs.
7. **Retention and operational recovery policy incomplete.** Investigation data may contain sensitive identifiers; no automated retention/purge schedule or tested backup/restore procedure was found.
8. **Unused internal setting.** `app_name` has no runtime references; it is not exposed in the environment samples. Remove it or wire it to a meaningful application identity.
9. **Plugin isolation is not a security sandbox.** `python -I`, stripped environment and timeout reduce exposure but do not provide container/seccomp-level isolation for hostile plugin code.

## P2 — Architecture and capability gaps

10. **Large API module.** Most API routes and workflow logic live in `backend/app/main.py`; split into routers/services gradually while preserving owner checks and route-level regression tests.
11. **Static source registry.** The 38 collector registry entries are curated and hardcoded. No general provider contract, configurable priority/fallback, dynamic discovery or explicit health-test operation exists. Discovery must remain recommendation-only until a source is approved and schema/terms/domain constraints are validated.
12. **No complete persisted settings center.** Current operator configuration is backend environment state. A future settings UI requires schemas, authorization, audit, persistence, validation and server-only secret handling before exposing editable controls.
13. **Social coverage is uneven.** Platform operations are implemented by fixed checks/extractors and have varying evidence quality, anti-bot behavior and authentication gates. There is no uniform adapter coverage or general Story lookup API.
14. **AI orchestration is not autonomous.** Analyst and task-prompt workflows exist, but no bounded multi-agent executor with cost/call/time limits, pause/stop, tool permission contracts and approval gates exists.
15. **PDF is a basic text renderer.** `/report.pdf` returns a custom minimal PDF. It is not a polished page-layout engine with robust wrapping, typography, charts and report appendix layout.
16. **Frontend workflow coverage is shallow.** Three Vitest files cover 15 test cases; no browser E2E or visual regression harness covers registration, collection lifecycle, provider failure, exports or cross-device behavior.
17. **Migration paths overlap.** Custom idempotent runtime migration logic and Alembic are both present; consolidate the production migration/runbook.

## Completed in audit follow-up

- Collector metadata no longer claims all registry entries are live/healthy; it reports `runtime_health=not_checked`, configuration state and only `collect` as generic supported operation.
- `/api/v1/modules` now includes per-user recent module-run summaries; the UI says modules are registered and labels health as unprobed.
- Cache hits preserve original fetch/expiry time; evidence freshness derives from source observation time instead of cache retrieval time. Regression tests cover cache replay and live identical re-fetch.
- Central `safe_http_post_form` / `safe_http_post_json` use explicit destination allowlists, DNS pinning, no redirects, bounded bodies and response-type validation; direct `requests.post`/`requests.request` calls were removed from app source and covered by `test_safe_http.py` plus adapter tests.
- Persistent SSE event IDs/replay, atomic SQL task claims, task leases/heartbeats/fencing and expired-lease dead-letter recovery were added. Live notifications remain process-local.
- Current full test/build verification is recorded in `DEVELOPMENT_STATUS.md`, `FIRST_RELEASE_AUDIT.md` and `ARGUS_6_FINAL_AUDIT.md`.
