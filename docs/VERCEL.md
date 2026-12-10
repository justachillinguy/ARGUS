# Vercel frontend deployment (native Git integration)

ARGUS supports Vercel as a **static frontend host** using Vercel's native Git integration. GitHub Actions runs independent source verification; it neither deploys Vercel nor publishes releases. A successful Vercel frontend build does not deploy or verify the ARGUS API, database, upload storage, or task execution.

## Configure a Vercel project

1. Import this Git repository through Vercel's native Git integration. In the Vercel project Git settings, set `main` as the production branch and enable Preview deployments for pull requests/feature branches. Keep deployment promotion manual. The independent verification workflow must not carry Vercel deployment credentials. These project settings require operator access and are not verifiable from this repository.
2. Set **Root Directory** to `frontend` and leave “include files outside the root directory” disabled. The frontend build is self-contained.
3. Use the Vite framework preset, Node.js `22.x` (enforced by `frontend/package.json` `engines.node: ^22.12.0`), install command `npm ci`, build command `npm test && npm run build`, and output directory `dist`. `frontend/vercel.json` records the locked install, test-gated build/output and SPA route fallback. Vercel therefore fails the frontend deployment if Vitest, TypeScript, or the Vite build fails.
4. Set `VITE_API_BASE` in Vercel's project environment variables to the HTTPS origin of the separately operated ARGUS API, with no trailing slash. Use the API hostname you actually configured; no production address is supplied by this repository. Set it for Preview and Production separately as needed. This value is public browser configuration, **not a secret**.
5. Deploy a Preview first. Verify login, one read-only workflow, an investigation export/import, image media loading, and browser console/network errors against the preview API. Production promotion remains a maintainer decision and is not performed by this guide.

Without `VITE_API_BASE`, frontend requests use same-origin relative `/api` paths. That is suitable for the bundled local application and Vite development proxy, but not for a static Vercel frontend unless an API proxy is separately configured. Never set a browser-facing API URL to `localhost` or `127.0.0.1`.

## Isolated Preview authentication check

Vercel's build still runs Vitest and the production frontend build for every native Git Preview. The Playwright check below runs **after** the Preview is available; a green Vercel build alone is not a green authentication check. Run it on each pull request before merging, or run the same command from a trusted runner listening to Vercel deployment-ready events. Neither this command nor the Vercel configuration promotes or publishes anything.

1. Choose a stable [Preview branch domain](https://vercel.com/docs/domains/working-with-domains/assign-domain-to-a-git-branch) (for example `https://preview.argus.example.org`) and a **dedicated disposable** HTTPS API (for example `https://preview-api.argus.example.org`). Never point the Preview or the check at production. Use a separate database, secrets and data directory. Enable guests and registration only on that isolated access-controlled backend; reset its data after runs. Use `ENVIRONMENT=production` for realistic HTTPS cookie policy, `ARGUS_BOOTSTRAP_DEFAULT_ADMIN=false`, `GUEST_ENABLED=true`, and `ALLOW_PUBLIC_REGISTRATION=true`. Set `TRUSTED_HOSTS` to the API host and `CORS_ORIGINS` to the exact Preview origin.
2. Set Preview-only `VITE_API_BASE` to the test API origin, and redeploy. Both hosts must be **same-site** for the current `SameSite=Lax` cookies, or put a deliberately configured same-origin API reverse proxy on the Preview host. A default `*.vercel.app` Preview and an unrelated API domain are cross-site even with correct CORS; sign-in may initially look successful but browser refresh cookies will not work reliably. With a same-origin proxy, both test origins are the Preview origin and `VITE_API_BASE` may be omitted. Ensure the proxy preserves `Set-Cookie`, forwards the correct trusted host and HTTPS scheme to the isolated API, and does not redirect API writes.
3. For a protected Preview, supply [Vercel's automation bypass secret](https://vercel.com/docs/deployment-protection/methods-to-bypass-deployment-protection/protection-bypass-automation) in the runner as `VERCEL_AUTOMATION_BYPASS_SECRET`. Never use a `VITE_*` variable, quote the value in logs, publish it, or send it to the API. The test only sends it directly to the Preview to get its first-party bypass cookie.
4. From the repository root, with Node.js 22:

   ```bash
   npm --prefix e2e ci
   (cd e2e && npx playwright install chromium)
   ARGUS_PREVIEW_URL=https://preview.argus.example.org \
     ARGUS_PREVIEW_API_ORIGIN=https://preview-api.argus.example.org \
     ARGUS_PREVIEW_TEST_DATABASE=isolated \
     npm --prefix e2e run test:preview
   ```

The check uses a new guest and a synthetic workspace with collection **off**, converts it to a new account, checks sign-out and normal sign-in, verifies the same workspace is still present, and tests browser cookie refresh with CSRF. It stops on an unexpected direct API origin, including a misconfigured production `VITE_API_BASE`. The explicit disposable-data opt-in never replaces verifying which backend the allowed origin actually serves. This does not test cold tabs, native APK/EXE authentication, or password reset.

To rehearse the same browser test locally against two loopback origins and a temporary SQLite database, install both npm dependencies, Chromium, and backend dependencies in a dedicated venv:

```bash
npm --prefix frontend ci
npm --prefix e2e ci
(cd e2e && npx playwright install chromium)
python3 -m venv backend/.venv
backend/.venv/bin/python -m pip install -r backend/requirements.txt
bash scripts/run_preview_auth_local.sh
```

The rehearsal rebuilds `frontend/dist` for loopback only; do not promote those build artifacts to Vercel. It deletes its temporary database on exit. This checks the same app path locally but does not prove a live Preview deployment, TLS, or Vercel routing.

## API, database, media and jobs are separate

Vercel deployment here builds static files only. Do **not** deploy the stateful FastAPI service as a Vercel serverless function and do not store SQLite, uploads, or task state on Vercel's ephemeral filesystem.

Operate the API as a long-running service on a platform with persistent storage. Keep one API process/instance for this release baseline: task execution is synchronous and sequential in FastAPI `BackgroundTasks`; SQL task leases do not provide an independent worker service. Event rows are persisted/replayable, but live SSE fan-out is process-local. The service supports SQLite for a single-device/local install and PostgreSQL for the existing Docker option. For a hosted deployment, configure a managed PostgreSQL database and persistent media volume or a deliberately implemented shared object-storage adapter; the repository currently uses local files for uploaded media and does not implement cloud object storage. A database alone is not a complete backup because uploaded files must be preserved alongside their database references.

Configure the backend's `ENVIRONMENT=production`, unique high-entropy `SECRET_KEY`, explicit `TRUSTED_HOSTS`, appropriate `CORS_ORIGINS`, and required database settings. Do not enable default administrator bootstrap. Terminate TLS at a trusted proxy, restrict API and database network access, and ensure proxy logs do not retain authentication tokens. With separate Vercel and API origins, use same-site HTTPS hosts for the auth cookies as described above, and configure the exact allowed browser origins; wildcard CORS is rejected in production. Preview URLs may vary, so use a controlled preview hostname or explicit per-preview configuration rather than weakening CORS.

The app should serve the frontend bundle only when built into the expected `frontend/dist` directory on the API host; Vercel does not copy its `dist` output to the backend. With a separate static host, the API handles `/api` routes and the browser calls it using `VITE_API_BASE`.

## Persistence and verification limits

- Keep DB and image uploads in durable storage with access controls and paired backup/restore procedures.
- Vercel Git integration deploys frontend commits; it does not run the repository's backend test suite or deploy the backend.
- Vercel build success is not evidence of API compatibility, database readiness, provider availability, accessibility, security review, or a production deployment.
- Docker/PostgreSQL runtime, backup/restore, and a live Vercel Preview are not verified by the local rehearsal. Record any operator-run results with the environment and date.

See [RELEASE.md](RELEASE.md), [SECURITY.md](SECURITY.md), and [FIRST_RELEASE_AUDIT.md](FIRST_RELEASE_AUDIT.md) for the release gates and remaining operational work.
