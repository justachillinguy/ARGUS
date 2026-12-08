# Installation, configuration, and troubleshooting

ARGUS is a local-first application. Native desktop development and Termux use SQLite by default. Docker Compose uses PostgreSQL. A Vercel project in this repository is for the static frontend only; the API and durable state must run elsewhere. These instructions do not claim a production deployment has been tested.

## Supported toolchain used by the repository

- Python **3.11** for the committed hash-locked Python environments.
- Node.js `^20.19.0 || >=22.12.0` and npm for the frontend.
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

## Linux and macOS — native local development

Install Python 3.11, Node.js/npm from a trusted package manager or official distribution, then:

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

## Android / Termux

### Windows PowerShell

Run the automated Windows installer from the repository root:

```powershell
powershell -ExecutionPolicy Bypass -File .\install.ps1
```

It creates `backend\.venv`, installs Python dependencies, builds `frontend\dist`, writes a loopback `backend\.env` with `ENVIRONMENT=development` and explicit `TRUSTED_HOSTS=127.0.0.1,localhost`, and launches ARGUS via `argus_cli.py start`.

### Linux, macOS & Termux

Use `bash install.sh` or the dedicated [`TERMUX.md`](TERMUX.md) steps. `install.sh` copies the source to `~/.argus`, builds the web app, installs dependencies, and creates a local `.env` with `ENVIRONMENT=development` and loopback operation. On a new empty local database it creates a captive `argus@localhost` administrator with initial password `argus`; the UI requires an immediate password change. This is a localhost-only convenience and must not be enabled for production/network exposure. Existing non-empty databases are not replaced by the bootstrap routine.

## Vercel frontend — native Git integration

Follow [`VERCEL.md`](VERCEL.md): connect the repository with Vercel's native Git integration, set the project root to `frontend`, and set `VITE_API_BASE` to the actual HTTPS API origin. Vercel hosts the built static frontend only. Keep FastAPI, database, uploads, and the single-process task execution on persistent infrastructure. Do not use serverless ephemeral files for SQLite or media, and never configure the browser to call localhost.

## Environment and secrets

- Native development settings are loaded from `backend/.env` when launching from `backend/`; the example is `backend/.env.example`.
- Compose reads root `.env`; its template is root `.env.example`.
- Keep all credentials, Fernet keys, session signing keys, database URLs with passwords, and provider keys out of the frontend and source control.
- `VITE_API_BASE` is public frontend configuration. It must not contain credentials.
- Production configuration validates a sufficiently long non-placeholder `SECRET_KEY`, explicit trusted hosts, HTTPS-only explicit CORS origins (or none), no default admin bootstrap, and access-token lifetimes from 5 to 120 minutes. These checks are not a complete security review and do not validate key entropy, backups, proxy headers, or service availability.
- A locally configured AI/search/provider integration does not prove provider connectivity; use explicit provider workflows and review their privacy, rate, cost, and terms implications.

## Updates, backups, and portability

Before any update that changes schema or stored files, take a consistent, protected backup of both database and uploaded media and test restoring it elsewhere. No complete tested one-command backup/restore is supplied. The investigation bundle is checksummed portable JSON and includes valid image uploads it can find, but it does **not** contain users, credentials, full audit history, all app configuration, all database tables, logs, or provider cache; it is not a database backup. Import creates new owner-scoped investigations with remapped IDs and new upload filenames; it does not overwrite existing records.

Keep runtime configuration and private data when upgrading the Termux source copied to `~/.argus`; `install.sh` deliberately copies code but not the local `.env`, database, logs, PID, or virtual environment over an existing install.

## Troubleshooting

| Symptom | Checks |
|---|---|
| Frontend loads but API calls fail | Ensure FastAPI is running on port 8000. In Vite development, retain the `/api` proxy. On Vercel, set `VITE_API_BASE` to the actual HTTPS API origin and configure that origin's exact CORS allowlist. |
| `Invalid host header` | Add the actual request hostname to production `TRUSTED_HOSTS`; never use `*` in production. |
| Browser CORS error | Check the exact scheme/host/port of the frontend origin against `CORS_ORIGINS`. Production only accepts explicit HTTPS origins or an empty same-origin list. |
| Production refuses to start | Replace placeholders; provide a unique secret of at least 32 characters, an explicit trusted-host list, valid HTTPS CORS origins, and a 5–120 minute token lifetime; leave bootstrap disabled. |
| SQLite path/data seems missing | Launch native Uvicorn from `backend/`; SQLite path is relative to that working directory. Protect and back up `backend/data/` and `backend/.env`. |
| Uploaded image is missing after restore | Restore the media directory together with the matching DB snapshot. A JSON investigation export only carries an upload if it exists and is within the export size limits. |
| Termux process stops | Keep Termux available and review Android battery-optimization behavior. `argus status` and `argus logs` help diagnose local startup issues. |
| npm/Python dependency install fails | Confirm supported runtime versions, internet access, disk space, and complete compiler libraries for the platform. Review the actual package error; do not silently replace hash-locked desktop installs with unreviewed versions. |
| Docker command is missing | Install Docker Engine and the Compose plugin, or use the native SQLite setup instead. Docker is not a prerequisite for ARGUS. |

## Manual verification

Run `./scripts/check.sh` from the repository root. It runs backend compile/tests, Python dependency audit if `pip-audit` is installed, and frontend clean install/audit/tests/build. It does not replace a container run, browser E2E, accessibility review, backup/restore rehearsal, live-provider check, or deployment smoke test. The project intentionally does not use GitHub Actions.
