# ARGUS — Evidence-led OSINT workspace

![ARGUS mark](frontend/public/argus-mark.svg)

**ARGUS** is a local-first investigation workspace built with React/TypeScript, FastAPI, and SQLAlchemy. It organizes authorized public-source collection into investigations, entities, relationships, provenance-bearing evidence, analysis, graph exploration, and reports. SQLite supports a single-device setup; PostgreSQL is an optional Docker deployment.

> **Release status: NO-GO.** This is a working pre-release baseline, not a production-certified security product. Copyright ownership is not confirmed, the MIT license file still contains a deliberate rights-holder placeholder, and several security, legal, accessibility, browser, backup/restore, and deployment checks remain open. See the [first-release audit](docs/FIRST_RELEASE_AUDIT.md) and [release runbook](docs/RELEASE.md). No final release tag or public release is authorized.

## Start locally

### Windows, macOS, or Linux — native development

Install Python 3.11, Node.js `^22.12.0`, and npm. In one terminal:

```bash
cd backend
python -m venv .venv
# macOS/Linux: source .venv/bin/activate
# Windows PowerShell: .venv\Scripts\Activate.ps1
python -m pip install --require-hashes -r requirements-dev.lock
cp .env.example .env          # PowerShell: Copy-Item .env.example .env
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

In a second terminal:

```bash
cd frontend
npm ci
npm run dev
```

Open the Vite URL shown in the terminal (normally `http://localhost:5173`). The Vite development server proxies `/api` to the local FastAPI service. Create the first administrator account in the UI. See the [complete install guide](docs/INSTALL.md) for Windows shell details, bundled production build, configuration, Docker, upgrades, and troubleshooting.

### Android / Termux

ARGUS supports the existing local SQLite workflow in Termux. Install Termux packages, extract the repository archive, run `bash install.sh` from the extracted repository root, then use `argus` and open `http://127.0.0.1:8000`. Detailed, current steps and data paths are in [`docs/TERMUX.md`](docs/TERMUX.md). Termux is not a public Internet deployment.

### Docker Compose

The repository includes a PostgreSQL-backed Compose option. Set unique secrets and trusted host configuration in a private root `.env` before startup:

```bash
cp .env.example .env
# Edit .env: replace all REPLACE_ME values and set the actual host/CORS settings.
docker compose config
docker compose up --build -d
```

The API port binds to loopback by default. Add a trusted TLS reverse proxy before remote access. Docker/Compose, PostgreSQL, production migration behavior, and paired backup/restore have not been runtime-verified in this environment. The task runner is in-process and sequential; do not scale this configuration horizontally. See the [deployment runbook](docs/RELEASE.md).

### Vercel frontend hosting

Vercel's **native Git integration** is supported for the static frontend only. Set the Vercel project root directory to `frontend`, configure `VITE_API_BASE` to the actual HTTPS origin of a separately hosted API, and keep the API/database/media on persistent infrastructure. Do not deploy FastAPI or SQLite/uploads on Vercel's ephemeral serverless filesystem. No production URL or successful deployment is claimed here. See [Vercel setup and boundaries](docs/VERCEL.md).

## What is in the working baseline

- First-user administrator registration, signed bearer sessions, owner-scoped investigations, and admin account/audit utilities.
- Passive public-source collectors for supported domains, URLs, public IPs, email domains/addresses with authorization, usernames, organization identifiers, certificates, and other documented targets. Coverage and freshness vary by source; a configured provider is not proof of availability.
- Investigation planning and SQL task records, evidence capture, entity/relationship correlation, graph exploration, contradictions/hypotheses, timelines, and JSON/CSV/HTML/Markdown/PDF reporting.
- Owner-consented Google OAuth capabilities with separate scope/consent requirements; Google numeric identifiers are not guessed across namespaces.
- Search Fabric and Provider Scout workflows with explicit provider/query consent; optional SearXNG is a separate AGPL-3.0 service, not ARGUS code.
- JSON investigation portability export/import with integrity metadata, ID remapping, and available uploaded-image attachments. This is investigation interchange, **not** a full account/database backup.
- Frontend route splitting, responsive shell, keyboard skip link, visible focus/reduced-motion rules, and a black/crimson/silver visual direction. Full device/browser and accessibility audits remain outstanding.

See the [feature inventory](docs/FEATURE_INVENTORY.md) for exact implemented, partial, gated, and not-built boundaries. Do not interpret public search results, candidate matches, or analyst/model hypotheses as verified target ownership.

## Safety and privacy

Use ARGUS only for a legitimate, authorized purpose. Do not use it for intrusion, credential attacks, account access, stalking, doxxing, or bypassing authentication, CAPTCHAs, paywalls, or other controls. Network collection is designed for bounded public lookups, but some fixed-host POST integrations remain outside the common guarded GET client; see [security notes](docs/SECURITY.md) and [technical debt](docs/TECHNICAL_DEBT.md).

Investigation material can be sensitive. Local database files and upload media are not application-encrypted at rest. Protect devices, API hosts, database volumes, `.env` files, and paired backups. External search/AI providers may receive user-selected queries under their own privacy terms.

## Validation — no GitHub Actions

This repository intentionally has **no active GitHub Actions workflows**. For local/manual developer checks, run `./scripts/check.sh`. Before release-candidate review, install pytest and `pip-audit` in the backend virtual environment and run `./scripts/release_check.sh`; it fails if the required Python scanner is missing and adds focused security, portability, graph, search and lifecycle test suites. Vercel native Git integration runs the frontend `npm test && npm run build` gate only; it does not execute backend tests or deploy the API.

These scripts do not validate Docker runtime, a live provider, a Vercel deployment, backup/restore, browser E2E, screen readers, or WCAG conformance. See [contributing](CONTRIBUTING.md).

## Project documentation

- [Installation matrix and troubleshooting](docs/INSTALL.md)
- [Vercel frontend deployment](docs/VERCEL.md)
- [Current-state architecture](docs/ARCHITECTURE.md)
- [Feature inventory](docs/FEATURE_INVENTORY.md)
- [Product-completion checklist and acceptance criteria](docs/PRODUCT_COMPLETION_CHECKLIST.md)
- [Repository audit](docs/AUDIT.md)
- [ARGUS 6.0 final production-readiness audit](docs/ARGUS_6_FINAL_AUDIT.md)
- [First-release audit / NO-GO gates](docs/FIRST_RELEASE_AUDIT.md)
- [Security, privacy, and operational safeguards](docs/SECURITY.md)
- [Termux install and operations](docs/TERMUX.md)
- [Release runbook — preparation only](docs/RELEASE.md)
- [Third-party license/notice inventory](THIRD_PARTY_NOTICES.md)
- [Changelog](CHANGELOG.md)

## License and rights

The root [`LICENSE`](LICENSE) contains MIT license text with an **unconfirmed copyright-holder placeholder**. Do not treat it as a completed grant or distribute ARGUS under MIT until the actual rights holder(s) confirm ownership and authorization. Third-party components retain their own licenses; see [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md). No legal review or complete source/container notice audit is claimed.
