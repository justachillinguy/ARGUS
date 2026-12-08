# ARGUS product-completion checklist

**Baseline date:** 2026-12-07 UTC
**Checkout:** `arena/1a648af4-argus` fast-forwarded to `115d32d0ab0e2abaa63f22339a3b63c675ec916f` (latest `origin/main` at audit time)
**Purpose:** Track end-to-end product completion against the current product brief. A route, button, component, collector registration, or old status note is not proof that a user workflow is complete. Check an item only when the user-visible path persists validated data, handles errors honestly, respects authorization/scope, and has meaningful automated coverage. This checklist is separate from (and does not override) the release gates in [FIRST_RELEASE_AUDIT.md](FIRST_RELEASE_AUDIT.md).

## Stage 0 — Truth audit and baseline

- [x] Confirm branch, commit and clean starting worktree. No implementation changes were present at the start of this audit.
- [x] Review current route/model/schema/auth, runner/planner/task lease/event flow, search service, investigation forms, graph UI, utility pages and existing feature/audit/debt documents.
- [x] Run the current local verification: `PATH=backend/.venv/bin:$PATH ./scripts/check.sh` — backend **141 passed, 1 Starlette/httpx deprecation warning**; frontend **15 passed in 3 files**; `npm audit --audit-level=moderate` **0 vulnerabilities**; TypeScript and production build passed. A separate `backend/.venv/bin/pip-audit -r backend/requirements.lock` run found **no known vulnerabilities**.
- [x] Record limits: Docker/Compose, PostgreSQL runtime/migrations, browser E2E, accessibility/screen-reader, responsive visual review, backup/restore, live providers, and any deployment were not verified.
- [ ] Complete a control-by-control audit of every remaining frontend page/component, API authorization path, and user-visible failure/empty/loading state before marking the full product audit complete.

## Stage 1 — Core workflows and reliability (P0)

### Identity, access and investigation lifecycle
- [ ] Verify first-user setup, login/logout/token expiry/password rotation and role gates end-to-end; test duplicate registration races, inactive users, ownership boundaries, IDOR attempts and useful validation/error responses.
- [ ] Verify investigation create/read/update/delete, primary and secondary targets, target normalization, authorization scope, image upload, and durable persistence after restart.
- [ ] Verify run, one-module run, pause, resume and cancel through actual task outcomes; show queued/running/retrying/completed/failed/dead-letter counts and safe actionable errors without claiming success for partial results.
- [ ] Test SQL task claims, lease expiry/recovery, retry/backoff, duplicate scheduling and crash/restart behavior using realistic concurrent sessions and SQLite; document the supported single-process execution boundary. No distributed-worker claim until separately implemented and tested.
- [x] Unit-test bounded SSE queue saturation handling and removal of empty subscriber buckets on disconnect; a full queue no longer raises on the subscriber event loop. Persisted replay remains the authoritative event source.
- [ ] Test SSE replay/live event behavior end-to-end in a browser, including reconnect cursors, slow clients and disconnect cleanup; live fan-out remains process-local and multi-worker delivery is unsupported.

### Evidence, provenance and analyst review
- [ ] Trace source URL/ID, observed and retrieved timestamps, freshness, reliability, verification tier and cache behavior through collection, persistence, UI, graph and exports.
- [ ] Ensure collector/provider failures and unavailable/blocked/rate-limited responses remain explicit and cannot appear as healthy or as verified findings.
- [ ] Verify entity resolution candidates, explanations, accept/reject/undo auditability and investigation ownership. Never auto-merge ambiguous identities or merge on identifier similarity alone.
- [ ] Verify contradiction, hypothesis, annotation and evidence workflows persist; keep model/heuristic hypotheses distinct from observations and cite exact evidence records where applicable.
- [ ] Review collection boundaries and every provider operation for authorized, bounded public access; no login/CAPTCHA/paywall bypass, private account access, arbitrary discovery execution or silent provider substitution.

**Stage 1 acceptance:** browser/API workflow tests cover auth → create scoped investigation → schedule work → visible progress/failure → persisted evidence/provenance → analyst review → restart/reload. Tests include unauthorized cross-owner access, invalid inputs, timeouts/provider failures and interruption/recovery. Existing test counts alone do not satisfy this acceptance criterion.

## Stage 2 — Graph, search, reports and portability (P1)

### Graph and search
- [ ] Load and navigate relationships across the full entity set, not only the current entity page; eliminate or explicitly handle cross-page edge omissions. Validate graph filters, focus neighborhoods, paths, layouts, drill-down provenance and actions on real API data.
- [ ] Complete keyword/facet/NL/saved-search workflows with investigation scoping, pagination/limits, useful empty/error states and persisted filter restoration. Keep NL intents bounded and parameterized; show exactly what was searched.
- [ ] Verify cross-investigation search and collection comparison cannot expose hidden or unowned investigations; ensure candidate overlap is not asserted as common ownership.

### Reporting and portability
- [ ] Exercise JSON, CSV, HTML, Markdown and PDF exports using hostile/user-controlled values; test HTML escaping, spreadsheet formula injection, PII redaction, evidence references and source timestamps in every relevant format.
- [ ] Verify imports/exports round-trip on clean databases and preserve relationships, evidence provenance, IDs and attachments; cover oversized/deep/malformed inputs, missing/corrupt media, duplicate/unknown references and transactional failure behavior.
- [ ] Keep investigation interchange distinct from full DB+media backup. Validate actual paired backup/restore and recovery procedures before claiming them.

**Stage 2 acceptance:** documented E2E/API tests prove complete graph navigation, scoped search, report safety/provenance and import/export round-trips including failure cases. Do not claim professional PDF layout or full backup until verified.

## Stage 3 — Cohesive, responsive and accessible product UI (P1/P2)

- [ ] Audit every route, visible button, form, menu, table, graph action, download, external link, toast, empty/loading/error state and permission-denied state. Remove dead controls or implement/test their stated behavior.
- [ ] Deliver a cohesive black/crimson/silver visual system without replacing working features or presenting unsupported capabilities as available.
- [ ] Test real application flows at **320, 360, 375, 390, 414, 430, 768, 1024, 1280, 1440 and 1920 px**. Record screenshots only from the running app and verify no clipped controls, horizontal overflow, unreadable tables or blocked graph interactions.
- [ ] Test keyboard-only navigation, visible focus, semantics/labels, focus return for dialogs, screen-reader announcements, color contrast and reduced-motion behavior; run automated accessibility checks and manually review their findings.
- [ ] Add browser E2E and visual review for critical workflows. Component tests/mocked data and a production build are not browser E2E or device certification.

**Stage 3 acceptance:** each supported viewport has reviewed screenshots/interaction results, accessibility findings are resolved or explicitly documented, and major user workflows pass in a real browser.

## Stage 4 — Product presentation and release readiness (P3; only after Stages 1–3)

- [ ] Update product-first README and capability documentation from verified behavior; preserve explicit limitations, authorized-use guidance and release NO-GO gates.
- [ ] Create a genuine optimized animated GIF and a static PNG fallback from the real application; verify the animation, reduce size, and make the fallback usable when animation is disabled or unsupported.
- [ ] Capture genuine screenshots from the tested app at representative screen sizes. No fabricated data, UI composites represented as app captures, invented metrics, or unverified provider results.
- [ ] Re-run the local validation script and dependency scans after implementation; perform Docker/SQLite/PostgreSQL/Termux and persistence/restore checks only in environments actually available.
- [ ] Verify Vercel Preview only if operator access is available; Vercel is static frontend only. API, database, media and tasks need separate persistent infrastructure. Do not claim deploy success without inspecting it.
- [ ] Keep the public release, tag, production promotion and legal/copyright claims gated for explicit maintainer approval. The current release decision remains **NO-GO**.

## Audit notes that affect prioritization

- The codebase already has a broad functional base; avoid rebuilding it or adding provider/module counts as a proxy for completion.
- Investigation tasks have SQL records, lease owner/expiry/heartbeat fields, conditional claims, stale-lease recovery and regression tests. They are still executed by a synchronous sequential runner launched through FastAPI `BackgroundTasks`, not an independent durable worker.
- Investigation events are persisted and replayable by ID; live SSE subscribers are still served by a process-local broker. Queue saturation has unit coverage for non-raising drop-oldest behavior; end-to-end slow-client/backpressure and reconnect behavior remain unverified.
- Graph filters and pagination are present, but the UI explicitly reports relationships omitted because their endpoint entities are on other entity pages; global relationship loading remains incomplete.
- Keyword/NL search and saved-search endpoints exist, but the UI and workflows require more coverage for scopes, filters, persistence and failures.
- Public-source/provider and social coverage remains adapter-specific and best-effort. Stories, private data, login/CAPTCHA/paywall bypass and arbitrary discovered-tool execution are out of scope.
- No browser E2E, viewport matrix, accessibility certification, production deployment or restore rehearsal was performed in this baseline.
