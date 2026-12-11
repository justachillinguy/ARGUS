# First release preparation and operator runbook

**Status: preparation only; ARGUS is not approved for `v1.0.0` or public production release.** The first-release audit remains the source of record: [`FIRST_RELEASE_AUDIT.md`](FIRST_RELEASE_AUDIT.md). This document does not authorize a tag, GitHub Release, deployment, or legal statement. No release/tag automation is configured to publish anything.

## Release lineage and packaging

See [the next-generation audit](NEXT_GENERATION_AUDIT.md) for the latest branch and artifact history. Historical versions and withdrawn downloads stay in the release log. Produce fresh artifacts from the same commit, recording signing and native runtime checks independently. The bundled engine is tested separately from the APK and installer. Candidate staging can include only the verified editions that were built. Do not copy a previous binary into a new candidate.

The release following v0.2.11-rc.1 should include a fresh Windows x64 setup EXE. The Windows installer workflow runs for `v*-rc.*` tags when Actions is enabled. Use its installer only after the clean-install and bundled-engine smoke tests pass. Match `WINDOWS-BUILD.json` to the release tag’s commit and include the actual signing status in the release notes. The prior Windows installer belongs to its original release. If a hosted runner is unavailable, build and run the same checks on an isolated Windows x64 machine before publishing the Windows asset.


## Current support scope

ARGUS is a local-first FastAPI/React application with SQLAlchemy persistence, passive public-source collectors, evidence/analysis/reporting workflows, and an optional PostgreSQL deployment. The task runner is in-process and collector work may block; do not horizontally scale API processes or advertise a durable independent worker. Optional external search, AI and provider integrations carry their own terms, availability, privacy and rate limits. Use only targets and data for which you have authorization.

## Before any candidate build

1. **Legal/provenance gate:** replace the placeholder in root `LICENSE` only after the actual rights holder(s) confirm ownership and grant the intended MIT license; verify all contributors' rights. Review the complete source and generated-container notice set, including LGPL psycopg packaging. Keep the optional separately deployed SearXNG service clearly separate and comply with its AGPL-3.0 source/notice terms. Obtain qualified legal review; this repository is not legal advice.
2. **Security gate:** close remaining P0/P1 audit findings, including authentication abuse protection, URL-token exposure, authorization coverage, provider egress, database migration and recovery, errors/logging, and storage retention. Production configuration now rejects the known placeholder/short signing key, wildcard trusted hosts/CORS, known bootstrap, non-HTTPS CORS, and token lifetimes outside 5–120 minutes. It does not establish secret entropy, manage rotation, provide rate limits, or validate external infrastructure.
3. **Dependency gate:** update source ranges and both Python locks intentionally; validate the exact resolved production graph, native dependencies, licenses/notices, and vulnerability advisories. Check frontend lock with `npm ci`/`npm audit`; check Python lock with `pip-audit -r backend/requirements.lock`. Review scanner output rather than suppressing it.
4. **Operations gate:** build and run the Docker image with the required trusted host/CORS/TLS configuration; exercise PostgreSQL migrations, restart/recovery, upload persistence, full backup/restore, reverse-proxy SSE and logs, resource limits, and rollback from the previous supported release. Docker, PostgreSQL, restore and browser workflows were not validated in this environment.
5. **Product quality gate:** run backend/frontend tests and TypeScript/build, keyboard and screen-reader review, automated accessibility checks, real device/browser coverage (320px through desktop), and a performance budget on production bundles. Confirm no false service/feature claims remain.
6. **Documentation gate:** reconcile `README.md`, `CHANGELOG.md`, `DEVELOPMENT_STATUS.md`, `SECURITY.md`, support policy, data retention, deployment/restore instructions, required environment variables, version values, and all known limitations.
7. **Approval gate:** obtain explicit maintainer authorization for creating a tag/release. This task has not received that authorization. Confirm branch, clean checkout, reviewed commit, release notes, artifacts, SBOM/notice files, and rollback plan immediately before authorization.

## Reproducible checks

Run from a clean checkout, using Python 3.11 and Node.js `^22.12.0`. Install the backend development lock and `pip-audit` into the selected virtual environment, then run:

```sh
cd backend
python -m pip install --require-hashes -r requirements-dev.lock
python -m pip install pip-audit
cd ..
./scripts/release_check.sh
```

`scripts/release_check.sh` requires pytest and pip-audit (it fails rather than silently skipping the Python scan), runs backend compilation and the full suite, reruns focused security/portability/graph/search/lifecycle integration tests, audits the production Python lock, performs `npm ci` and npm audit, runs Vitest, and runs the TypeScript-plus-Vite build. The full suite includes the import/export round-trip and attachment tests; the focused set makes these release-sensitive suites visible in the output. The read-only GitHub Actions verification job runs these source checks too. A green run does not prove packaged-device runtime, Docker, live provider, Vercel deployment, browser accessibility, or backup/restore behavior.

**GitHub Actions verification is read-only and has no publishing or signing credentials.** `scripts/check.sh` remains the lighter developer check and skips Python SCA when `pip-audit` is absent. Vercel's static frontend build uses `npm ci` and `npm test && npm run build`; it does not execute backend checks. Configure branch protection to require Verify ARGUS before merging a release candidate. An authorized maintainer must verify the exact integration commit and review packaged-artifact evidence before any promotion. Dependency updates require regenerating Python locks with pip-tools using `--generate-hashes --allow-unsafe` for Python 3.11; review the complete generated diff. Frontend uses committed `package-lock.json` and `npm ci`.

## Production configuration

For Compose, copy root `.env.example` to `.env`, replace every `REPLACE_ME`, set a unique randomly generated 64-hex-character `SECRET_KEY` and strong database password, and configure `TRUSTED_HOSTS` as a comma-separated list of public hostnames behind your TLS reverse proxy. `CORS_ORIGINS` must be explicit HTTPS origins (it may be empty for same-origin deployments). Compose also adds localhost/loopback hosts for its internal health probe. Do not expose port 8000 directly to the public Internet. Terminate TLS at a trusted reverse proxy, restrict direct network access to the app/database, protect `.env`, persistent volumes and backups, and verify logs do not capture query-string tokens.

Example secret generation (store the outputs in a secrets manager, not shell history or source control):

```sh
openssl rand -hex 32
openssl rand -base64 36
```

Compose uses PostgreSQL and requires `POSTGRES_PASSWORD`, `SECRET_KEY`, and `TRUSTED_HOSTS`. Its database URL interpolation assumes a password safe for URL userinfo; if using reserved URL characters, configure a correctly URL-encoded connection string through a deployment secret mechanism and test it. `ARGUS_BOOTSTRAP_DEFAULT_ADMIN` must stay false in production. Prefer first-user registration only over any default credentials.

```sh
docker compose config
docker compose build --pull
docker compose up -d
docker compose ps
```

These commands are a planned operator procedure, **not evidence of a tested deployment**. Check `GET /api/health` as a process liveness endpoint, not a full readiness/backup/worker status assertion. Compose ports bind to loopback; an operator-managed TLS proxy and restrictive firewall are still required.

## Backups, migration and rollback

The persisted application data includes the PostgreSQL database plus the `argus-data` volume (uploads and local persistent files). Investigation export/import is not a full backup. Before production use, operators must establish encrypted off-host snapshots for both database and file volume, retention and access policy, then demonstrate a restore to an isolated environment and verify the restored data and uploaded media. Schedule a consistent DB+file snapshot or maintenance window; database-only dumps may not match referenced uploads. The project currently ships no tested one-command full backup/restore automation; do not claim point-in-time recovery or a tested RPO/RTO.

Before schema-affecting upgrades, take and verify a full backup. The app performs startup schema initialization/migration; migration history, rollback and concurrent-startup behavior are not yet maturely verified. Do not assume an application rollback can reverse schema changes. Restore the paired pre-upgrade backup in an isolated system if rollback is needed, and preserve the failed deployment evidence for investigation.

## Release artifacts (when separately authorized)

Only after all gates are closed and explicit approval is recorded, maintainers may create a signed version tag and GitHub Release using the actual approved commit, finalized MIT holder line, release notes, current notices, source archive and checksums. Verify the archive excludes secrets, local data and build artifacts; attach software bill of materials and build provenance where supported. These actions are deliberately manual and are not performed by `scripts/check.sh` or Vercel's frontend build integration.

### v0.2.2 candidate staging

The repository's `VERSION` is checked against npm metadata and lockfiles, Android Gradle, Tauri, Cargo and FastAPI by `python scripts/prepare_release.py check-version`. Build from the reviewed, clean checkout. Use separate clean output locations for standalone Android, connected Android and Windows. Do not copy previous installer bytes into a new version/tag.

- `bash scripts/build_android.sh debug standalone` builds the ARM64 test APK with the pinned wheelhouse; `bash scripts/build_android.sh debug connected` builds the server client. Staged outputs carry different app IDs and debug/release names. Exact Gradle commands and wheel prerequisites are in [Android standalone](ANDROID_STANDALONE.md).
- `scripts/build_windows.ps1` runs on a Windows build machine with the documented toolchain and produces the x64 installer. The Tauri configuration bundles the [WebView2 offline installer](https://v2.tauri.app/distribute/windows-installer/#including-the-webview2-offline-installer); this makes the download larger and must be tested on a clean Windows x64 environment with internet disabled. Its signed status is not inferred from the file extension. Validate Authenticode independently on Windows before calling any build production-signed.
- For Android production, build `release`, then sign and verify each package with the authorized key outside the repo. Do not pass passwords on command lines or through CI logs. This script checks cryptographic APK validity, identity, version code and embedded runtime markers; it does not know which non-debug certificate the owner authorized. Record the expected certificate fingerprint independently. A different signing certificate cannot install over the existing package; export portable workspaces first and plan an explicit migration. Never advise uninstalling before verifying an export.
- Save build provenance **at build time**, including the exact clean commit and artifact hashes (not a timestamp of later copying). For example:

```json
{
  "version": "0.2.2",
  "git_commit": "<full build commit SHA>",
  "artifacts": {
    "standalone": {
      "sha256": "<verified build output SHA-256>",
      "built_at_utc": "<UTC timestamp YYYY-MM-DDTHH:MM:SSZ>",
      "runtime_verification": "not_run"
    }
  }
}
```

Include only available artifact keys (`standalone`, `connected`, `windows`). A `passed` status requires a real test report reference in `verification_evidence`; do not include local paths, private URLs, secrets or investigation data. Verification claims and Windows build provenance are maintainer attestations rather than a cryptographic proof of build origin. Use a CI run or independently audited build log to corroborate them.

```sh
python scripts/prepare_release.py stage --provenance /private/build-record.json \
  --output /private/new-stage --standalone /private/standalone-test.apk \
  --aapt /path/to/Android/build-tools/aapt --apksigner /path/to/Android/build-tools/apksigner
(cd /private/new-stage && sha256sum -c SHA256SUMS.txt)
```

The staging tool writes `SHA256SUMS.txt` and `BUILDINFO.json` only after all supplied files match. It refuses to overwrite an existing stage. PowerShell `scripts/publish_release.ps1` stages only by default; `-CreateDraft` additionally requires an already-created remote tag at that exact commit and creates only a new private draft **pre-release** with GitHub CLI. It cannot replace existing assets or promote them to stable. CI has no release write credentials.

A maintainer may publish the draft as a pre-release after reviewing hashes, artifacts and the release notes. Do not promote to stable until the exact integrated commit passes required CI, all three binaries have authenticated provenance and matching hashes, signing is independently verified, and fresh Android ARM64 and Windows runtime/upgrade checks have passed. Obtain release authorization separately.
