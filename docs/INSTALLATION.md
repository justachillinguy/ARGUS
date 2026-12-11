# Install ARGUS

ARGUS is a local-first application. Native desktop development and Termux use SQLite by default. Docker Compose uses PostgreSQL. A Vercel project in this repository is for the static frontend only; the API and durable state must run elsewhere. These instructions do not claim a production deployment has been tested.

## Supported toolchain used by the repository

- Python **3.11** for the committed hash-locked Python environments.
- Node.js `^22.12.0` and npm for the frontend.
- Docker Engine with the Compose plugin only for the optional Compose path.

Use a current supported OS build and install runtimes from trusted distributors. Native install steps below are development/local-use procedures, not an audited installer or production hardening profile.

## Windows PowerShell — native local development

1. Install Python 3.11 and Node.js meeting the repository's engine range; confirm `py -3.11 --version`, `node --version`, and `npm --version`.
2. From the repository root, create and start the API in one PowerShell window:

```powershell
Set-Location backend
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --require-hashes -r requirements-dev.lock
Copy-Item .env.example .env
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

If PowerShell blocks activation, follow Microsoft's execution-policy guidance for the current user; do not weaken system-wide policy. You can also run `.venv\Scripts\python.exe -m pip ...` and `.venv\Scripts\uvicorn.exe ...` without activation.

3. In a second PowerShell window:

```powershell
Set-Location frontend
npm ci
npm run dev
```

4. Open the Vite URL shown in the terminal, normally `http://localhost:5173`, and create the first administrator. Vite proxies `/api` to `http://127.0.0.1:8000`.

For a local bundled UI, stop Vite, run `npm run build` in `frontend`, then start Uvicorn from `backend`; the API serves `frontend/dist` when that directory exists.

## Linux source setup

Install Python 3.11 and Node.js 22 from trusted sources, then run these commands from a checkout. Mac users can use the same commands as a development starting point. This revision has Linux host coverage.

```bash
cd backend
python3.11 -m venv .venv
. .venv/bin/activate
python -m pip install --require-hashes -r requirements-dev.lock
cp .env.example .env
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

In a separate terminal:

```bash
cd frontend
npm ci
npm run dev
```

Visit the Vite URL printed by npm (normally `http://localhost:5173`). For a bundled local application, run `npm run build` in `frontend` and use the API's local static serving from `frontend/dist`. Run the API from the `backend` directory so its `.env` and relative SQLite path `./data/argus.db` resolve as intended.

## Docker Compose — PostgreSQL option

Docker Compose is optional. It is not required for SQLite, desktop development, or Termux.

```bash
cp .env.example .env
```

Edit root `.env` before starting:

- Replace every `REPLACE_ME` value with unique random secrets. Keep `.env` out of Git and restrict file permissions.
- `TRUSTED_HOSTS` must name the real host(s) used to reach the application, comma-separated. Compose appends localhost/loopback for its own health probe.
- Set `CORS_ORIGINS` to explicit HTTPS web origins, or empty when the application is same-origin. Production rejects wildcard and non-HTTPS CORS origins.
- Keep `ARGUS_BOOTSTRAP_DEFAULT_ADMIN=false`; the development/Termux bootstrap account is not allowed in production.
- Use a PostgreSQL password without URL-reserved characters unless you have verified correct URL encoding for `DATABASE_URL`.

Then:

```bash
docker compose config
docker compose up --build -d
docker compose ps
```

The app is bound to `127.0.0.1:8000`; expose it remotely only through a trusted TLS reverse proxy and firewall. PostgreSQL and image media use named volumes. This Compose setup is a starting point, not a validated high-availability deployment. There is no distributed worker; do not horizontally scale the API. Docker/Compose execution, PostgreSQL migrations, upload persistence across upgrade, SearXNG runtime, and paired backup/restore are not verified in this environment. See [RELEASE.md](RELEASE.md) for operational gates.

## Packaged apps and Android

- Follow [Windows](WINDOWS.md) for the published installer and the source build.
- Follow [Android](ANDROID.md) for the Connected and Standalone Preview editions. Termux runs directly on the Android device.

## Vercel frontend — native Git integration

Follow [`VERCEL.md`](VERCEL.md): connect the repository with Vercel's native Git integration, set the project root to `frontend`, and set `VITE_API_BASE` to the actual HTTPS API origin. Vercel hosts the built static frontend only. Keep FastAPI, database, uploads, and the single-process task execution on persistent infrastructure. Do not use serverless ephemeral files for SQLite or media, and never configure the browser to call localhost.

See [Configuration](CONFIGURATION.md) for provider credentials, environment variables, and deployment settings.

## Updates, backups, and portability

Before any update that changes schema or stored files, take a consistent, protected backup of both database and uploaded media and test restoring it elsewhere. No complete tested one-command backup/restore is supplied. The investigation bundle is checksummed portable JSON and includes valid image uploads it can find, but it does **not** contain users, credentials, full audit history, all app configuration, all database tables, logs, or provider cache; it is not a database backup. Import creates new owner-scoped investigations with remapped IDs and new upload filenames; it does not overwrite existing records.

Keep runtime configuration and private data when upgrading the Termux source copied to `~/.argus`; `install.sh` deliberately copies code but not the local `.env`, database, logs, PID, or virtual environment over an existing install.

See [Troubleshooting](TROUBLESHOOTING.md) for startup, network, and storage problems.

## Manual verification

Run `./scripts/check.sh` from the repository root. It runs backend compile/tests, Python dependency audit if `pip-audit` is installed, and frontend clean install/audit/tests/build. It does not replace a container run, browser E2E, accessibility review, backup/restore rehearsal, live-provider check, or deployment smoke test. GitHub Actions has separate source, Android and Windows checks.
