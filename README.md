# ARGUS OSINT

**ARGUS** is a local-first, evidence-led OSINT investigation workspace. This repository provides a runnable baseline with a React/TypeScript interface, FastAPI service, SQLAlchemy persistence, passive collection modules, entity correlation, graph data, audit trail, an evidence-bounded analyst and exportable reports.

> **Scope note:** This is the first working foundation of the much larger master specification, not a claim that every enterprise feature is complete. Implemented functionality and outstanding work are tracked in `DEVELOPMENT_STATUS.md`.

## Quick start — Termux

Download the ZIP as `ARGUS_OSINT.zip` into Android's Downloads folder, then paste this one-liner in Termux:

```bash
pkg install -y python nodejs-lts rust clang make pkg-config libffi openssl unzip && termux-setup-storage && unzip -o ~/storage/downloads/ARGUS_OSINT.zip -d ~ && cd ~/argus && bash install.sh && argus
```

Open **http://127.0.0.1:8000** in your browser and create the first administrator account.

After installation, use `argus` to start ARGUS. Other commands are `argus status`, `argus stop`, `argus restart` and `argus logs`.

Detailed Android instructions: [`docs/TERMUX.md`](docs/TERMUX.md).

## Desktop development

Requirements: Python 3.11, Node.js `^20.19.0 || >=22.12.0`, npm. This repository is still in pre-release preparation; see [`docs/FIRST_RELEASE_AUDIT.md`](docs/FIRST_RELEASE_AUDIT.md) and [`docs/RELEASE.md`](docs/RELEASE.md) before any production deployment. Root `LICENSE` is an MIT template with a copyright-holder placeholder that must be resolved before public distribution; see [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md).

```bash
# Backend
cd backend
python -m venv .venv
# Linux/macOS: source .venv/bin/activate
# Windows PowerShell: .venv\Scripts\Activate.ps1
pip install --require-hashes -r requirements-dev.lock
cp .env.example .env
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000

# In another terminal
cd frontend
npm ci
npm run dev
```

Open the Vite URL (normally http://localhost:5173). The Vite development server proxies `/api` to FastAPI on port 8000. Create the initial admin account in the web interface.

## Docker Compose

Docker is optional and is not required for Termux. For a local PostgreSQL deployment:

```bash
cp .env.example .env
# Replace all REPLACE_ME values; set TRUSTED_HOSTS to your proxy's public hostnames,
# set CORS_ORIGINS to explicit HTTPS origins (or empty for same-origin), and configure TLS.
docker compose config
docker compose up --build -d
```

Compose requires a unique `SECRET_KEY`, strong `POSTGRES_PASSWORD`, and explicit `TRUSTED_HOSTS`; production startup rejects placeholder secrets, wildcard hosts/CORS, default admin bootstrap, insecure CORS and long token lifetimes. The Compose deployment binds the application to `127.0.0.1:8000`; configure TLS at a trusted reverse proxy before any remote access. Docker/PostgreSQL production behavior and backup/restore remain unverified in this environment. The current task runner remains in-process; do not horizontally scale this baseline. See [`docs/RELEASE.md`](docs/RELEASE.md) for honest limits and the planned operator procedure.

## What's implemented

- First-run admin registration, login and signed bearer sessions.
- Owner-scoped investigation CRUD and admin-only user provisioning/audit log endpoints.
- Domain, public IP and authorized email-domain investigation targets.
- Passive DNS, RDAP domain/IP, certificate transparency, TLS certificate inspection, public homepage metadata/security headers, reverse DNS, and email MX/SPF/DMARC checks.
- **Google Play Games, Live All-Play-Store Search, Gaming & 100+ Important Apps Registry:** Curated 100+ important platforms (Google Play Games, Steam, Discord, Roblox, Minecraft, Chess.com, Lichess, Spotify, Duolingo, GitHub, GitLab, HuggingFace, etc.) + 25,000+ verified Google Play package catalog + live Google Play Store search & package scraper (`GET /api/v1/apps/play-live` & `apps.store`) + 107 public username-profile checks + 14 direct email-source checks + optional HIBP v3 metadata lookup + deep GitHub collector (`github.deep`). Email-localpart handle results remain identity leads, and breach results never disclose password material. See [email OSINT capabilities, result semantics and password protections](docs/EMAIL_OSINT.md).
- **Google public ecosystem & numeric identifier safeguards (`google.gaia`, `gaia` target type):** A GAIA-shaped number remains unverified input; it is never cross-mapped to Maps, Blogger, Play Developer, Play Games, YouTube channel IDs, or an OIDC subject. Optional owner-bound Google OAuth (`/api/v1/google/oauth/*`) retrieves the connected ARGUS user's verified OIDC profile; separately granted scopes enable the documented Play Games `players.get(me)` profile and, with explicit per-request consent, up to 100 events from that owner's primary Calendar. OAuth tokens are encrypted server-side. A separately scoped Workspace administrator can retrieve their Workspace customer ID/domain metadata (not Chat entity/activity data). Cover photos, profile edit time, account type, global played-games history, private Chat data, and Google+ data are not represented as available. See [Google owner OAuth configuration and field availability](docs/GOOGLE_OWNER_OAUTH.md). Existing investigation JSON/report and portability exports include persisted evidence.
- **GHDB Dorks & Google OSINT Search Workbench (`/dorks`, `/api/v1/dorks*`, `dorks.osint_search`):** Exploit-DB GHDB category library + target-aware compiler + custom operator builder (`site:`, `inurl:`, `intitle:`, `intext:`, `filetype:`, exclusions) + lawful passive search index queries & direct search links without bypassing CAPTCHAs.
- **Deep Social Post & Engagement Extractor (`social.deep_extract`) & Touch-Friendly Interactive Graph (`/graph`):** Extracts publicly available profiles, posts, captions, likes/reactions, comments, shares, reposts, hashtags, `@mentions`, and bio links across TikTok, Instagram, Bluesky, Reddit, Mastodon, YouTube, Dev.to, GitHub, Medium, Substack, Threads, Twitch, HuggingFace, and RSS feeds with transparent auth/anti-bot boundary reporting, paired with persistent node-drag positioning, pinch/wheel zoom, layout reset, and quick canvas controls.
- **Palantir Multi-INT OSINT Fusion & Evidence-Based Image2Location (`/api/v1/investigations/{id}/palantir-fusion`, `/image2location`):** Synthesizes GeoINT/IMINT (EXIF GPS, DJI/IPTC XMP tags, OffsetTime meridian bands, astronomical shadow/sun chronolocation, OpenStreetMap Nominatim, Wikipedia GeoSearch), SocMINT, and CybINT into ranked evidence-cited hypotheses, geo-temporal anomaly alerts, and Street View / SunCalc / Overpass verification pivots.
- **ARGUS AI Mode (Manual / Hybrid / Full AI Agent Prompts):**
  - `manual`: Pure human analyst workflow.
  - `hybrid`: Combines human approval with optional OpenAI-compatible, Anthropic, or Ollama LLM endpoints and task prompts.
  - `ai_only` (**Full AI Mode**): Compiles tailored, task-specific prompts for external/local AI agents via `argus ai ...` CLI or `argus mcp` (Model Context Protocol stdio server) without invoking LLM HTTP endpoints directly.
- **Universal Intelligence Extraction, Decoding & Correlation Engine (`/intelligence` & `/api/v1/intelligence/*`):**
  - Ingests JSON, nested JSON, HTML, XML, Markdown, CSV, and plain text into immutable `Evidence` + `IntelligenceRecord` + `ExtractedAttribute` tables (preserving original field names/values, semantic role distinctions, `collection_timestamp` vs `source_timestamp`, and SHA-256 raw hashes).
  - Multi-candidate encoding & obfuscation analysis (Base64, Base32, hex, URL encoding, HTML entities, Unicode escapes, ROT13/Caesar shifts, reversed strings, leetspeak, gzip/zlib inside Base64/hex, nested layers, entropy & frequency statistics).
  - Advanced URL & defanged reference extraction (`hxxps://`, `[.]`, redirect params, platform identifiers) with strict private-network SSRF protections.
  - Field-level historical diffs, contradiction flagging, cross-platform correlation, and exports.
- Background module execution with per-module status/error records and cancellation between modules.
- Entity normalization/deduplication and explanatory relationships.
- Evidence-first app results: public store listings are distinct from claims that a target owns or publishes an app. Exact publisher website-domain links are distinguished from search candidates; weak candidates do not inflate app-matrix account confidence.
- Phone-number analysis reports broad numbering-plan region/original carrier metadata with explicit portability and location limitations; it does not geolocate a subscriber.
- Evidence ledger with source URL, timestamps, verification class, confidence and SHA-256 fingerprint.
- Graph endpoint and interactive React Flow canvas.
- Dashboard, investigations, entity explorer, search center, AI analyst, module registry, reports, settings, users and audit log pages.
- JSON, CSV, HTML and dependency-free PDF exports.
- OpenAI-compatible, Anthropic Messages API and Ollama-compatible LLM configurations; local evidence summary if no provider is configured.
- Termux CLI (`argus`) and optional Docker/PostgreSQL deployment.

## Important safety and privacy boundaries

ARGUS is intended for authorized security reviews, asset inventory and proportionate research using public sources. Initial IP targets must be public, globally routable single addresses. The collector network client pins connections to public IPs, rejects non-global destinations, allows only HTTP/HTTPS standard ports, caps response size and does not follow redirects by default. The RDAP collector explicitly allows up to three HTTPS-preserving redirects, validating every hop before connecting. No intrusion, port scanning, exploitation, credential attacks, account access, doxxing, private-content extraction or technical-control bypass is implemented.

Use a domain, IP, email address or company asset only where you have a legitimate purpose and authorization. Email investigations require an explicit ownership/authorization confirmation in the UI. See [`docs/SECURITY.md`](docs/SECURITY.md).

## Important files

```text
argus/
├── backend/              FastAPI, SQLAlchemy, collectors and tests
├── frontend/             React, TypeScript, Vite, Tailwind and React Flow
├── docs/                 Architecture, security, Termux and plugin SDK
├── scripts/              Developer and maintenance helpers
├── nginx/                Optional reverse-proxy example
├── install.sh            Termux installer
├── argus_cli.py          Local service controller
├── Dockerfile            Multi-stage production image
└── docker-compose.yml    PostgreSQL + ARGUS service
```

## Documentation

- [Architecture, schema and API](docs/ARCHITECTURE.md)
- [Current-state architecture audit](docs/ARCHITECTURE_AUDIT.md)
- [Feature inventory (implemented vs. interface-only)](docs/FEATURE_INVENTORY.md)
- [Technical debt register](docs/TECHNICAL_DEBT.md)
- [Implementation roadmap](docs/IMPLEMENTATION_ROADMAP.md)
- [Changelog](CHANGELOG.md)
- [Security and privacy](docs/SECURITY.md)
- [Termux installation and operations](docs/TERMUX.md)
- [Plugin SDK manifest and permissions](docs/PLUGIN_SDK.md)
- [Development status](DEVELOPMENT_STATUS.md)

## License

Internal/private project scaffold. Add an appropriate license before distributing or offering a hosted commercial service.

## Tests

```bash
cd backend
pip install -r requirements-dev.txt
pytest -q

cd ../frontend
npm install
npm test
npm run build
```
