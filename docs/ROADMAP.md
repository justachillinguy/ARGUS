# ARGUS implementation roadmap

This is a staged plan for improving the existing application without replacing working flows or pretending unsupported providers are functional. **Planned** means not implemented; a phase is not complete until its code, tests and observable behavior land together. Priority is given to correctness, source attribution, safety and reliability before new provider counts.

## Phase 1 — Audit and truthful feature inventory (in progress)

- [x] Inspect the repository structure, stack, route declarations, SQL models, settings, collector registry, frontend pages, deployment files and test suites.
- [x] Run backend tests, frontend tests, TypeScript check and production build; record unrun live checks.
- [x] Document observed behavior and known gaps in `AUDIT.md`.
- [x] Update `ARCHITECTURE.md` and `FEATURE_INVENTORY.md` to describe actual components, limits and unmapped controls.
- [x] Keep statuses evidence-based; collector metadata and module UI now separate implementation/configuration/recent run records from unprobed provider health. Some static integration configuration labels remain documented as not health-checked.

**Acceptance:** audit names real module IDs and concrete code paths; no unsupported provider or autonomous-agent behavior is described as shipped.

## Phase 2 — Evidence correctness and provider operations (P0)

1. **Honest collector metadata** — *base collector and module page done; explicit probes remain planned*
   - [x] Separate implementation state, credentials/configuration state and last run outcome from actively probed provider health.
   - [x] Replace generic `collect`/`pivot` claims with implemented operations only.
   - [x] Remove the “all modules active” UI assertion.
   - [ ] Never run an unannounced health probe; add a credential-safe, rate-limited explicit “test connection” only for adapters that can support one.

2. **Cache freshness and provenance** — *done*
   - [x] Carry the original cache fetch timestamp through cache retrieval.
   - [x] Preserve `collected_at` versus `retrieved_at`; cached evidence must not be stamped as newly observed.
   - [x] Make freshness state derive from source collection time and expiration.

3. **Execution constraints**
   - Mark current execution as a single-process/single-runner capability; remove or clearly deprecate inert concurrency settings.
   - Add structured logging and a visible failure reason without exposing credentials or raw sensitive values.
   - Bound SSE subscriber memory and test event cleanup/backpressure.

**Acceptance:** tests prove no cache hit promotes expired/aging evidence to fresh; provider/catalog UI says “not checked” when no health check occurred; fake provider failure is visible and does not claim healthy.

## Phase 3 — Cohesive workspaces and settings (P1)

- Preserve the current React application and redesign navigation around actual existing capabilities: overview, investigations, entity/social/email/phone/domain/web/media/exposure/geo workspaces, AI, reports and settings.
- Keep investigator context and target/scope visible in the investigation workspace.
- Move runtime configuration out of the collection dashboard. Build a Settings API/UI for values that have a safe persistence model; keep provider secrets backend-only.
- Define schema-backed preferences, defaults, validation, authorization and audit events before adding editable controls.
- Show integrations as `configured`, `missing credentials`, `not applicable`, `not wired` or `not checked`, never infer provider uptime from an API key.

**Acceptance:** settings survive reload; secrets are write-only and never returned; invalid values are rejected; every setting control has an implemented server-side effect and tests.

## Phase 4 — Provider contracts and safe search broker (P1/P2)

- Introduce an approved adapter contract: stable ID, domains, entity inputs, supported operations, input/output schemas, auth needs, timeouts, size limits, rate policy, privacy/terms note, confidence and test hooks.
- Migrate existing collectors incrementally; retain `Collector` compatibility while contracts are tested.
- Add a search abstraction that uses only providers with documented/allowed interfaces or permitted public indexes. No scraping behind login, CAPTCHA evasion, undocumented endpoints or arbitrary HTML-tool execution.
- Make source/tool discovery recommendation-only. Validate domains, schemas and policy before an administrator can approve a new adapter.
- Add per-provider fallback only where a second registered adapter actually exists. Stale cached results must be identified as stale, not returned as fresh fallback.

**Acceptance:** contract tests reject undeclared domains, malformed inputs, oversized responses and timeout overruns; discovery cannot execute its own results; provider failure and fallback order are observable.

## Phase 5 — Social adapters and evidence correlation (P2)

- Describe per-platform operations explicitly (profile, posts, public comments, visible metrics, public links, stories only when genuinely supported).
- Use the current public extractors as adapters; do not claim uniform platform coverage. Track authentication gates, private-account limits, rate limits, anti-bot blocks and provider-specific unavailable states.
- Add only documented, permitted provider integrations. TikTok Stories and Instagram Stories remain unavailable unless a supported integration proves otherwise.
- Correlate repeated profile URLs, exact disclosed links and other explainable evidence. Shared handles and social interactions remain leads, not identity proof.

**Acceptance:** fixture-driven tests for each adapter operation and unavailable states; evidence includes source URL/time and limitations; no private data collection.

## Phase 6 — Entity resolution, graph and evidence lifecycle (P2)

- Keep evidence, entity, relationship and analyst-decision records distinct.
- Attach exact evidence references and explanations to every inferred edge; keep unresolved candidate matches separate.
- Add timeline/evidence panel views, verified/disputed notes, duplicate review and graph incremental updates.
- Add retention, deletion, backup/restore and export-redaction policy before broadening persisted ingestion.

**Acceptance:** no merge from identifier similarity alone; each candidate edge is reversible and auditable; retention jobs and exports have tests.

## Phase 7 — Bounded AI agents (P3)

- Extend the existing analyst and approval-oriented task-prompt system; do not market it as autonomous until execution exists.
- Agent plans must be typed and permissioned, treat retrieved content as untrusted data, cite evidence IDs, and receive no direct credential or arbitrary-network tool.
- Add maximum duration, calls, cost/tokens, parallel jobs, retries, pause/resume/cancel, human approval for sensitive tasks, and a hard end condition.
- Keep model-generated claims as hypotheses; only collector evidence can establish observations.

**Acceptance:** deterministic fake-tool tests cover budget exhaustion, prompt injection, cancellation, retries, untrusted provider content and no-evidence claims.

## Phase 8 — Runtime reliability and scale (P3)

- For the current Termux/single-instance mode, harden the SQL queue and make limitations explicit.
- If multi-worker support is required, move to a durable broker/worker design with claims/leases, atomic dedupe, dead-letter handling and shared event transport; do not scale the current in-memory event bus horizontally.
- Add guarded POST egress, retry/backoff by provider policy, circuit breakers, cache coalescing, pagination, database indexes, structured logs and metrics.

**Acceptance:** restart and concurrent-worker integration tests prove no duplicate task execution or lost job state; measured latency and memory budgets accompany claims.

## Phase 9 — Reports and end-to-end quality (ongoing)

- Improve PDF/HTML report layout and evidence appendices while preserving JSON/CSV/Markdown.
- Test formula injection, HTML escaping, PII redaction and evidence-source links in every format.
- Add browser-based tests for registration/login, investigation lifecycle, error states, mobile layout, provider status and exports.
- Keep a supported runtime/test matrix and review dependency advisories without forced major-version upgrades.

**Acceptance:** the documented test script passes from a clean install; workflows have browser coverage; every advertised format opens and preserves provenance.

## Provider Scout slice (2026-12-07)

- [x] Added consent-gated GitHub repository and optional Brave web-index discovery. Searches send only the entered phrase to explicitly selected services; the UI warns not to include targets or personal data. Brave requires a backend-only `BRAVE_SEARCH_API_KEY` and may incur usage charges.
- [x] Persisted per-user candidate metadata and a transparent, bounded GitHub metadata signal score. This is not a trust, safety, policy, license-compatibility, or provider-health rating.
- [x] Added analyst review/rejection records and visible limitations. Search results are untrusted; only HTTPS candidate links are retained, and candidate URLs are never fetched.
- [x] Enforced recommendation-only behavior: there is no candidate execution, adapter installation, or runtime approval path. Manual review state does not authorize execution.
- [ ] Add provider contract implementations, policy/licensing review workflow, and broader evaluation signals in separate tested slices; no social provider was approved or integrated here.

## Current implementation checkpoint

- Audit, module inventory, architecture and current limitations are documented in `AUDIT.md`, `FEATURE_INVENTORY.md` and `ARCHITECTURE.md`.
- Collector metadata no longer asserts runtime health without a probe; module listings include recent per-user run summaries.
- Cached evidence retains source observation time and regression tests prevent cached replay from refreshing freshness.
- Prior verification before this branch's additions: backend **90 passed, 1 warning**, frontend **13 passed**, production build/typecheck succeeded; see `DEVELOPMENT_STATUS.md` for this branch's latest checks.
- Existing collectors, task planner, evidence pipeline, graph, AI-assisted analyst, reports and consent-gated Google workflows remain the functional base.
- This follow-up adds bounded seed-to-variant generation and contextual indexed-reference query compilation, both authenticated and tested. Candidate availability checks and search-provider execution are not part of these features.
- Dynamic provider discovery, persisted settings, fully autonomous multi-agent execution, distributed workers, active provider health checks, global platform-complete adapters, Thread Trace reconstruction and a polished PDF engine are **not** complete.
- The reference `divinelabio/argus` CLI and its MIT license were reviewed; no source code was reused. Some passive reconnaissance concepts overlap existing ARGUS collectors, while DoH/DNSSEC/archive history/technology fingerprinting remain planned gaps.
- Latest verification for this branch is recorded in `DEVELOPMENT_STATUS.md`.
