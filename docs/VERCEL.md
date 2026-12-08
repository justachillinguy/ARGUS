# Vercel frontend deployment (native Git integration)

ARGUS supports Vercel as a **static frontend host** using Vercel's native Git integration. This repository intentionally has no active GitHub Actions workflows. A successful Vercel frontend build does not deploy or verify the ARGUS API, database, upload storage, or task execution.

## Configure a Vercel project

1. Import this Git repository through Vercel's native Git integration. In the Vercel project Git settings, set `main` as the production branch and enable Preview deployments for pull requests/feature branches. Keep deployment promotion manual; do not add a GitHub Actions workflow. These project settings require operator access and are not verifiable from this repository.
2. Set **Root Directory** to `frontend` and leave “include files outside the root directory” disabled. The frontend build is self-contained.
3. Use the Vite framework preset, Node.js `22.x` (enforced by `frontend/package.json` `engines.node: ^22.12.0`), install command `npm ci`, build command `npm test && npm run build`, and output directory `dist`. `frontend/vercel.json` records the locked install, test-gated build/output and SPA route fallback. Vercel therefore fails the frontend deployment if Vitest, TypeScript, or the Vite build fails.
4. Set `VITE_API_BASE` in Vercel's project environment variables to the HTTPS origin of the separately operated ARGUS API, with no trailing slash. Use the API hostname you actually configured; no production address is supplied by this repository. Set it for Preview and Production separately as needed. This value is public browser configuration, **not a secret**.
5. Deploy a Preview first. Verify login, one read-only workflow, an investigation export/import, image media loading, and browser console/network errors against the preview API. Production promotion remains a maintainer decision and is not performed by this guide.

Without `VITE_API_BASE`, frontend requests use same-origin relative `/api` paths. That is suitable for the bundled local application and Vite development proxy, but not for a static Vercel frontend unless an API proxy is separately configured. Never set a browser-facing API URL to `localhost` or `127.0.0.1`.

## API, database, media and jobs are separate

Vercel deployment here builds static files only. Do **not** deploy the stateful FastAPI service as a Vercel serverless function and do not store SQLite, uploads, or task state on Vercel's ephemeral filesystem.

Operate the API as a long-running service on a platform with persistent storage. Keep one API process/instance for this release baseline: task execution is synchronous and sequential in FastAPI `BackgroundTasks`; SQL task leases do not provide an independent worker service. Event rows are persisted/replayable, but live SSE fan-out is process-local. The service supports SQLite for a single-device/local install and PostgreSQL for the existing Docker option. For a hosted deployment, configure a managed PostgreSQL database and persistent media volume or a deliberately implemented shared object-storage adapter; the repository currently uses local files for uploaded media and does not implement cloud object storage. A database alone is not a complete backup because uploaded files must be preserved alongside their database references.

Configure the backend's `ENVIRONMENT=production`, unique high-entropy `SECRET_KEY`, explicit `TRUSTED_HOSTS`, appropriate `CORS_ORIGINS`, and required database settings. Do not enable default administrator bootstrap. Terminate TLS at a trusted proxy, restrict API and database network access, and ensure proxy logs do not retain authentication tokens. With separate Vercel and API origins, configure the exact HTTPS Vercel origin(s) permitted by the current CORS implementation; wildcard CORS is rejected in production. Preview URLs may vary, so use a controlled preview hostname or explicit per-preview configuration rather than weakening CORS.

The app should serve the frontend bundle only when built into the expected `frontend/dist` directory on the API host; Vercel does not copy its `dist` output to the backend. With a separate static host, the API handles `/api` routes and the browser calls it using `VITE_API_BASE`.

## Persistence and verification limits

- Keep DB and image uploads in durable storage with access controls and paired backup/restore procedures.
- Vercel Git integration deploys frontend commits; it does not run the repository's backend test suite or deploy the backend.
- Vercel build success is not evidence of API compatibility, database readiness, provider availability, accessibility, security review, or a production deployment.
- Docker/PostgreSQL runtime, backup/restore, browser E2E, and a live Vercel preview are not verified by this repository's local test commands. Record any operator-run results with the environment and date.

See [RELEASE.md](RELEASE.md), [SECURITY.md](SECURITY.md), and [FIRST_RELEASE_AUDIT.md](FIRST_RELEASE_AUDIT.md) for the release gates and remaining operational work.
