# ARGUS first-release readiness audit

**Current audit date:** 2026-12-07 UTC
**Current checkout:** active branch `arena/1a648af4-argus`, audited base `115d32d0ab0e2abaa63f22339a3b63c675ec916f` (latest `origin/main` at audit time); current working changes are under review. This slice adds target-type consistency, a strict local release-check script, and a Vercel frontend test gate. No deployment or release action was taken.
**Decision: NO-GO for a public `v1.0.0` release, production promotion, or legal license assertion.** This is a code/documentation readiness review, not a legal opinion, penetration test, WCAG certification, provider-availability survey, or successful deployment report.

## Executive status

ARGUS is a substantial local-first application, with a React/TypeScript frontend, FastAPI API, SQLAlchemy persistence, SQLite local mode, optional PostgreSQL Compose mode, a curated passive collection catalog, evidence workflows, analysis, graphing, reports, and a regression suite. It is not yet a certified production product. The branch improves manual verification, investigation portability, frontend identity, and deployment documentation; it does not close the release gates below.

There are **no active GitHub Actions workflows**. The user's deployment preference is Vercel's native Git integration for the static frontend. `frontend/vercel.json` and `docs/VERCEL.md` describe that frontend-only path; no Vercel project, API, persistent service, production hostname, or successful deployment is claimed. The stateful API, database, uploaded images, and in-process task runner remain the operator's separate persistent-service responsibility.

## Current implementation and verification snapshot

Final branch-local verification was run after the target-type, Vercel gate, release-check script, and documentation changes. Historical test results in other audit/status documents describe earlier commits and are not proof for this checkout.

- `./scripts/release_check.sh`: backend `compileall` passed; full Python 3.11 suite **141 passed**; focused security, safe-HTTP, config, target, portability, graph, search and lifecycle suites **45 passed**; one Starlette/httpx deprecation warning. Frontend clean `npm ci` passed; `npm audit --audit-level=moderate` found **0 vulnerabilities**; frontend **15 passed across 3 files**; TypeScript and Vite production build passed.
- `pip-audit -r backend/requirements.lock`: **No known vulnerabilities found** (pip-audit 2.10.1 run on 2026-12-07). Scanner coverage and advisories can change; re-run at release time.
- Latest Vite build: main JS chunk **232.14 kB minified / 75.58 kB gzip**; graph page **217.53 kB / 70.96 kB gzip**. This is build output, not measured browser performance.
- `frontend/vercel.json` parsed as valid JSON. No Vercel project, preview, backend, Docker/Compose, PostgreSQL, browser E2E, accessibility, backup/restore, or live provider validation was performed.
- No Docker/Compose/PostgreSQL runtime, data migration, backup/restore rehearsal, Vercel deployment, browser E2E, responsive visual QA, WCAG/axe, screen-reader, or live third-party provider validation has been performed for this checkout.

## Work reflected in current checkout

- Production config rejects known placeholder/short session secrets, wildcard trusted hosts/CORS, default bootstrap, non-HTTPS CORS origins, and token lifetimes outside the configured 5–120 minute range. This does not assess secret entropy, rotation, rate limiting, proxy configuration, or infrastructure.
- Python production/development dependency locks use hashes; frontend routes are code-split. Prior lock scans/build results are recorded above as historical evidence until rerun.
- `LICENSE` contains standard MIT license text but retains an explicit unconfirmed copyright-holder placeholder. `THIRD_PARTY_NOTICES.md` is a metadata inventory, not an audited set of every upstream notice/license file.
- The optional SearXNG service is a separate upstream AGPL-3.0 service accessed over HTTP; it is not ARGUS MIT code. LGPL-licensed psycopg packages also require distribution/legal review.
- `scripts/check.sh` is a local/manual verification entry point. No Actions workflow or CI service is activated.
- Vercel configuration targets `frontend/` static output. A persistent external API/storage setup and actual preview remain operator work.
- Investigation portability now has single-investigation and bulk export, an embedded SHA-256 corruption check (not a signature or proof of source authenticity), bounded import request size, image attachment checksums/content validation, upload filename remapping, timestamp preservation, and ID remapping. The bundle remains investigation interchange—not a full database backup—and malformed/unavailable historical attachments cannot be restored silently.
- README/install documentation now differentiates native development, Termux, Docker, and Vercel; install paths and the local Termux bootstrap behavior must be verified on the respective operating systems before calling them supported production installs.

## Release gate register

| Gate | Current state | Evidence required before release |
|---|---|---|
| Rights holder and authority to license | **Open — blocker** | Written confirmation from actual rights holder(s), contribution/IP review, and approved final copyright line. Repository owner or commit author metadata is not proof of ownership. Do not replace the placeholder by guesswork. |
| Third-party license compliance | **Open — blocker** | Counsel/compliance review of exact production distributions, native/bundled notices, LGPL psycopg treatment, separate SearXNG AGPL-3.0 obligations, and complete source/container license-text packaging. Current inventory is metadata-only. |
| Security and authorization | **Open — blocker** | Account-wide server-side logout, DB-backed first-admin uniqueness, header-only media/SSE auth and owner checks are implemented with focused regressions. Still address configurable auth/API abuse controls, indirect-resource ownership review, egress, logging/error leakage, retention, migration/concurrency and deployment isolation; verify PostgreSQL race behavior and obtain independent security review appropriate to intended use. |
| Dependency vulnerability audit | **Refresh required** | Run `pip-audit -r backend/requirements.lock` and `npm audit --audit-level=moderate` on the final reviewed locks; triage any findings. A clean point-in-time scan is not a warranty. |
| Persistence, migrations, backup/restore | **Open — blocker** | Exercise target DB migration/restart, media persistence, paired database+media backup and restore, rollback/recovery, and retention procedures. Investigation exports are not full backups. |
| Deployment/availability | **Not verified** | Run Vercel Preview using native Git integration for frontend only; separately deploy/test a persistent API/database/media service with explicit CORS/host/TLS settings. Record real URLs and date only after operator verification. Do not scale the in-process sequential runner horizontally. |
| Portability round-trip | **Partial; regression tests pass** | Current tests cover owner isolation, individual/bulk route export, SHA-256 corruption rejection, evidence and annotation ID remapping, preserved evidence timestamps, and valid image attachment checksums/content/filename remapping. Still test large/deep hostile JSON, unknown/duplicate references, missing/corrupt/oversize media, broader legacy bundles, and clean-database round-trips. |
| Desktop/Termux install | **Documented, not matrix-tested** | Clean install and upgrade checks on Windows, macOS, Linux, and Termux; verify SQLite path, bootstrap, static frontend, backup paths, and upgrade behavior. Keep known bootstrap credentials local/captive only. |
| UX/accessibility | **Partially implemented; open** | Keyboard/screen-reader review, axe/WCAG checks, focus and contrast testing, screenshots and workflows at 320px/mobile/tablet/desktop, browser E2E, and graph/table interaction checks. Current shell/theme changes are not conformance evidence. |
| Release approval | **Not granted** | Explicit maintainer approval for an actual release commit/tag and production promotion. This work does not create a final tag, GitHub Release, or production deployment. |

## Architecture and safety limits that must remain explicit

- Collection registry is curated and fixed; provider configuration is not provider health. Network operations are not all centralized in one egress client.
- Task records use SQL conditional claims, worker leases/heartbeats, stale-lease recovery and fencing, but execution still runs sequentially through FastAPI `BackgroundTasks`; there is no independent durable worker or horizontal scaling contract. SSE events persist and replay by ID, while live fan-out remains process-local.
- SQLite data and upload files are not application-encrypted at rest. Local device, host, database, `.env`, and backups require operator protection.
- Search results and username/provider candidates are unverified leads. Store listings do not prove target ownership. AI output/hypotheses require analyst verification.
- The plugin subprocess is not an OS sandbox. Optional integrations have independent privacy, availability, quota, cost, and license terms.
- No authentication rate limiter, MFA/SSO, full data-retention workflow, tested recovery point/object-storage service, or formal migration chain is claimed.
- Vercel serves frontend static files only. Serverless ephemeral storage must not hold SQLite, uploads, or background task state. The current upload implementation is local filesystem-based; no shared object-store adapter is implemented.

## Historical baseline

The first audit snapshot and pre-remediation findings are preserved in Git history and supporting documents. Older text in `docs/AUDIT.md`, `docs/ARCHITECTURE_AUDIT.md`, `DEVELOPMENT_STATUS.md`, and legacy ARGUS 4/5.1 audit files includes dated counts and states from earlier branches. Treat those as historical snapshots unless explicitly corroborated by the current status section and fresh commands. The current release gate register above is the source of truth for launch readiness.

## Maintainer release sequence (not authorized by this audit)

1. Resolve ownership, contribution provenance, license text, and all third-party notice obligations.
2. Close or formally accept every security, operations, quality, and compatibility blocker for the intended support scope.
3. Rerun locked dependency audits, backend/frontend tests/build, full portability suite, platform-specific install tests, container/database/restore rehearsal, browser/accessibility checks, and Vercel Preview review.
4. Review the actual deployment, incident/rollback/backup plan, public privacy/support statements, and real hostnames.
5. Obtain explicit maintainer approval before creating any final tag, release, or production promotion. No release publication is performed by this audit.
