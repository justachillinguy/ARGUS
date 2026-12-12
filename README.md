<div align="center">

<picture>
  <img src="assets/argus-hero.svg" alt="ARGUS — Evidence-First OSINT Investigation Platform" width="100%" />
</picture>

<br />

### SEE THE CONNECTIONS. FOLLOW THE EVIDENCE.

**ARGUS** is an open-source, evidence-first **OSINT (Open-Source Intelligence)** investigation platform that turns public clues into structured, source-backed investigations.

![License: MIT](https://img.shields.io/badge/License-MIT-FFAA32?style=for-the-badge&labelColor=0C0D13)
![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-FF592E?style=for-the-badge&labelColor=0C0D13)
![React 18 + FastAPI](https://img.shields.io/badge/Stack-FastAPI%20%2B%20React%2018-FFD15C?style=for-the-badge&labelColor=0C0D13)
![38 Collectors](https://img.shields.io/badge/Collectors-38%20Registered%20%7C%2014%20Target%20Types-FF3046?style=for-the-badge&labelColor=0C0D13)

[What is ARGUS?](#1-what-is-argus) · [Quick Installation](#4-quick-installation) · [Multi-Platform Apps](#45-multi-platform-apps-pwa-android--windows) · [Guest Mode & Accounts](#55-guest-sessions-accounts--conversion) · [First Investigation](#5-your-first-investigation-in-10-minutes) · [Capability Matrix](#6-verified-capability-matrix) · [Architecture](#12-project-architecture) · [Troubleshooting](#10-troubleshooting)

<br />

<img src="assets/argus-showcase.gif" alt="ARGUS Live Investigation Showcase" width="880" />

</div>

---

## Get started

**ARGUS helps you turn public evidence into a case you can explain.** Start with a domain or website you own or are authorized to research. Review the source behind a finding, then use the graph to follow relationships without confusing a possible match with a confirmed one.

- **Windows x64:** [Download the current installer](https://github.com/an0nperson/ARGUS/releases/latest). It bundles the local backend. The v0.2.13 installer is unsigned; verify the checksum and read the release notes before installing.
- **Android:** The same release offers the **Connected** APK. It needs the ARGUS engine running in **Termux** and is debug-signed. Follow the in-app setup guide and check the upgrade notes before replacing an older APK.
- **Support development:** [Optional Bitcoin donations](#15-support-argus).
- **Try the first-case challenge:** [Follow one graph link back to its source and tell us where you got stuck](https://github.com/an0nperson/ARGUS/issues/30).
- **Help improve ARGUS:** [Report a bug or suggest an improvement](https://github.com/an0nperson/ARGUS/issues). Include your platform and version, but leave out real targets, credentials, and case data.

---

## Table of Contents

1. [What is ARGUS?](#1-what-is-argus)
2. [Why ARGUS Exists](#2-why-argus-exists)
3. [Interface Gallery](#3-interface-gallery)
4. [Quick Installation](#4-quick-installation)
   - [Multi-Platform Apps (PWA, Android & Windows)](#45-multi-platform-apps-pwa-android--windows)
   - [Guest Sessions, Accounts & Conversion](#55-guest-sessions-accounts--conversion)
5. [Your First Investigation in 10 Minutes](#5-your-first-investigation-in-10-minutes)
6. [Verified Capability Matrix](#6-verified-capability-matrix)
7. [Intelligence Pipeline](#7-intelligence-pipeline)
8. [Core Features](#8-core-features)
9. [Configuration Reference](#9-configuration-reference)
10. [Troubleshooting](#10-troubleshooting)
11. [Security, Ethics & Responsible Use](#11-security-ethics--responsible-use)
12. [Project Architecture](#12-project-architecture)
13. [Development & Testing](#13-development--testing)
14. [License](#14-license)

---

## 1. What is ARGUS?

**OSINT (Open-Source Intelligence)** means gathering and connecting **publicly available information** — such as domain registration records, DNS routing, SSL certificates, public web metadata, usernames, code repositories, or mobile app listings — to understand how people, organizations, and infrastructure relate.

Most investigators start with dozens of browser tabs, spreadsheets, and disconnected CLI scripts. **ARGUS unifies that workflow into one local-first workstation:**

- **Never used OSINT tools before?** Paste a single public clue (for example a domain, IP address, email, phone number, username, company name, or public image). ARGUS automatically detects the indicator type, selects relevant public collectors, and builds an interactive case brief in plain language.
- **Experienced analyst?** Inspect raw collector evidence, review entity resolution candidates, trace shortest paths in Knowledge Graph 2.0, inspect competing hypotheses and contradictions, pivot across 38 registered collectors, and export portable 15-section intelligence dossiers.

> [!NOTE]
> **Evidence and uncertainty:** Follow source references to review observations. Inferences, hypotheses, and candidate matches are not verified facts. A confidence label is not a guarantee of accuracy.

---

## 2. Why ARGUS Exists

| Principle | How ARGUS Enforces It |
|---|---|
| **Evidence-First Ledger** | Every entity and relationship links directly back to underlying collector observations (`EvidenceRecord`). |
| **Clear Uncertainty Modeling** | Heuristic inferences and unresolved entity merges are surfaced as reviewable **Hypotheses** and **Contradictions**, never disguised as verified fact. |
| **Built for Beginners & Analysts** | Progressive disclosure surfaces an at-a-glance **Situation Brief** on every investigation while preserving full raw JSON, graph filtering, and manual pivoting. |
| **Local-First Control** | Runs on local SQLite (`argus.db`) by default with zero mandatory cloud accounts, API keys, or external SaaS dependencies. |
| **No Fabricated Results** | When a collector is unavailable, rate-limited, or disabled (`ip.ports` opt-in, SearXNG unconfigured, etc.), ARGUS records the real status explicitly. |

---

## 3. Interface Gallery

<table>
  <tr>
    <td width="50%">
      <strong>Operational Overview</strong><br />
      <sub>Live investigation counts, findings awaiting review, agent activity, graph changes, and one-click quick start.</sub><br /><br />
      <img src="assets/screenshots/dashboard-overview.png" alt="ARGUS Operational Dashboard" />
    </td>
    <td width="50%">
      <strong>Investigation Workspace</strong><br />
      <sub>4-part Situation Brief, live collector progress, evidence provenance, timelines, and multi-tab analysis.</sub><br /><br />
      <img src="assets/screenshots/workspace-overview.png" alt="ARGUS Investigation Workspace" />
    </td>
  </tr>
  <tr>
    <td width="50%">
      <strong>Knowledge Graph 2.0</strong><br />
      <sub>Interactive React Flow graph with 5 layout presets, shortest-path tracing, neighborhood focus, and SVG export.</sub><br /><br />
      <img src="assets/screenshots/graph-explorer.png" alt="ARGUS Knowledge Graph" />
    </td>
    <td width="50%">
      <strong>Authentication & Mobile-Ready Shell</strong><br />
      <sub>Consistent dark obsidian brand aesthetic with desktop collapsible navigation and responsive mobile drawer.</sub><br /><br />
      <img src="assets/screenshots/auth-login.png" alt="ARGUS Login Screen" />
    </td>
  </tr>
</table>

---

<div align="center">
  <img src="assets/argus-divider-quickstart.svg" alt="Quick Installation" width="100%" />
</div>

## 4. Quick Installation

Choose your platform below. Each installer creates an isolated Python virtual environment (`backend/.venv`), installs dependencies, builds the React frontend bundle, writes a safe local `backend/.env`, and starts ARGUS on `http://127.0.0.1:8000`.

### Prerequisites

- **Python** `3.11+`
- **Node.js** `18+` and **npm**
- **Git**

---

### Windows (PowerShell)

```powershell
git clone https://github.com/an0nperson/ARGUS.git
cd ARGUS
powershell -ExecutionPolicy Bypass -File .\install.ps1
```

If port `8000` is in use or you prefer managing the server explicitly:

```powershell
python argus_cli.py status
python argus_cli.py start
```

---

### Linux & macOS

```bash
git clone https://github.com/an0nperson/ARGUS.git
cd ARGUS
bash install.sh
```

Launch or inspect anytime via the CLI:

```bash
python3 argus_cli.py status
python3 argus_cli.py start
```

---

### Android (Termux)

Install required Termux packages first (using Termux's native `python-cryptography` package so pip never compiles Rust/C cryptography extensions), then run `install.sh` (full Termux guidance is in [docs/TERMUX.md](docs/TERMUX.md)):

```bash
pkg install -y python python-cryptography nodejs-lts git
git clone https://github.com/an0nperson/ARGUS.git
cd ARGUS
bash install.sh
argus
```

> [!TIP]
> `install.sh` automatically detects Termux, installs/validates native `python-cryptography`, builds `backend/.venv` with `--system-site-packages`, configures `ENVIRONMENT=development` + `TRUSTED_HOSTS=127.0.0.1,localhost` (or safely backs up and migrates legacy Termux `.env` files), and binds `127.0.0.1:8000` by default. Use `argus doctor` to diagnose any setup issue.

---

### First Sign-In

1. Open **`http://127.0.0.1:8000`** in your browser.
2. When `ARGUS_BOOTSTRAP_DEFAULT_ADMIN=true` is enabled in local development, the login screen displays the default local workspace credentials or lets you register your own local account on the **Register** tab.
3. On a fresh database, ARGUS prompts default-admin accounts to set a personal password immediately.

> [!CAUTION]
> Never expose a `ENVIRONMENT=development` or `ARGUS_BOOTSTRAP_DEFAULT_ADMIN=true` instance to the public internet. For network deployments, configure HTTPS, explicit `TRUSTED_HOSTS`, strong `SECRET_KEY`, and `ARGUS_BOOTSTRAP_DEFAULT_ADMIN=false`.

---

### 4.5 Multi-Platform Apps (PWA, Android & Windows)

Get the current **Windows x64 installer** or **Connected Android APK** from [GitHub Releases](https://github.com/an0nperson/ARGUS/releases/latest). The release notes list the exact filenames, signing status, setup requirements, and checksums.

ARGUS delivers one shared frontend (`frontend/src/`) and FastAPI contract across three platforms (see [docs/MULTIPLATFORM_ARCHITECTURE.md](docs/MULTIPLATFORM_ARCHITECTURE.md) for full architecture and build details):

| Platform | Deliverable & Mode | Notes |
|---|---|---|
| **Web / PWA** | Installable via Chrome/Edge (`manifest.webmanifest`, service worker `sw.js`, honest `offline.html` fallback) | Short-lived in-memory JWT + `HttpOnly` rotating refresh cookie + CSRF protection |
| **Android APK** | Capacitor 6. The default Android build and published v0.2.0 app connect to a server. The [standalone Android source build](docs/ANDROID_STANDALONE.md) embeds the local backend. | Local Workspace needs neither Termux nor a remote server. Internet status is independent of workspace location; the Android standalone supports a manual public DNS lookup when online, not general investigation execution. |
| **Windows Desktop** | Tauri 2 + PyInstaller NSIS installer (`scripts/build_windows.ps1` → `desktop/dist/ARGUS-Windows-x64-Setup.exe`, unsigned) | **Zero Python/Node setup required**: bundles `argus-backend.exe`, spawns it on an ephemeral loopback port (`127.0.0.1`) with shutdown handshake, stores user data in `%APPDATA%\org.argus.osint.desktop\data` and credentials via Windows DPAPI |

#### Local Workspace vs. Connected Server
- **Local Workspace:** Data lives exclusively on the current machine (`%APPDATA%\org.argus.osint.desktop\data\argus.db` on Windows Desktop, `backend/data/argus.db` via CLI/Termux). Accounts and guest sessions are local to that database. Local does not mean disconnected from the internet.
- **Standalone Android build:** Local workspaces and accounts stay in app-private storage. Use a portable bundle to move investigations from a previous Termux installation or another server.
- **Connected Server:** Configure a self-hosted HTTPS ARGUS server in **Settings** (or on the Auth screen) with a live health check. Accounts belong to the backend instance where they are registered; multi-device access works when devices connect to the same server. Switching servers does not migrate data between servers automatically.

---

### 5.5 Guest Sessions, Accounts & Conversion

- **Continue as Guest:** Opens an isolated, server-authenticated guest workspace immediately without forcing signup (`role="guest"`, 24-hour rotating session, 7-day workspace retention warning, strict owner isolation, passive/non-credentialed collectors, quotas).
- **Register & Sign In:** Supports public account registration (`ALLOW_PUBLIC_REGISTRATION=true` for public nodes or `POST /api/v1/auth/guest/convert` from a guest workspace), password visibility toggle, refresh-token rotation with replay detection, and real logout revocation.
- **Transactional Guest-to-Account Conversion:** Click **Save to Account** anytime while in Guest Mode to create a new account or sign into an existing account, preview exact item counts (`investigations · entities · evidence · attachments`), export a backup bundle, and atomically transfer your entire workspace without orphaned files or partial commits.
- **Local Password Recovery:** Because no default SMTP server is bundled, forgot-password emails are not sent; server administrators can reset local accounts safely via `python argus_cli.py reset-password <email>`.
- **Desktop Data Retention & Backup:** Upgrading or uninstalling `ARGUS-Setup-x64.exe` preserves `%APPDATA%\org.argus.osint.desktop\`. Back up your desktop workspace by stopping ARGUS Desktop and copying `%APPDATA%\org.argus.osint.desktop\data\`.

---

## 5. Your First Investigation in 10 Minutes

Follow this walkthrough using the reserved IANA documentation domain **`example.com`** — safe, legal, and ideal for seeing ARGUS work end-to-end:

1. **Open the Overview Dashboard** after signing in.
2. Notice the **New to OSINT? Start in 3 steps** banner and the **Quick investigation** bar at the top.
3. Type **`example.com`** into the Quick investigation input and click **Investigate** (no need to pick the type manually — ARGUS auto-detects `domain`).
4. You are taken directly into the **Investigation Workspace** for `example.com`.
5. Watch the top **Investigation situation brief** summarize four questions at a glance:
   - **1. Investigating:** `example.com (DOMAIN)`
   - **2. Engine & Agents:** current task state and analysis mode
   - **3. Sources Consulted:** how many of the scheduled collectors completed or failed
   - **4. Verified vs Uncertain:** high-confidence matches, hypotheses, conflicts, and suggested pivots
6. Switch to **Planner & Evidence** to see every underlying DNS, RDAP, TLS Certificate Transparency, and web metadata observation with exact source attribution and timestamps.
7. Open **Graph 2.0** (button in header or sidebar **Intelligence graph**) to visually trace `example.com` → nameservers (`a.iana-servers.net`), IP addresses (`93.184.215.14`), ASN routing (`AS15133`), and TLS certificates.
8. Try **Path from → Path to** inside Graph 2.0 or switch between **Constellation**, **Hierarchical**, **Radial**, and **Grid** layouts.
9. Review **Hypotheses, Conflicts & Matches** in the workspace to approve or reject candidate pivots and entity merges.
10. Click **Portable export** (`.zip` bundle) or open **Reports** to generate a full **15-section** dossier in **Markdown, HTML, JSON, CSV, or PDF**.

---

<div align="center">
  <img src="assets/argus-divider-capabilities.svg" alt="Verified Capability Matrix" width="100%" />
</div>

## 6. Verified Capability Matrix

The matrix below reflects what is **actually implemented and verified in this repository** (`backend/app/collectors/registry.py`, `docs/FEATURE_INVENTORY.md`), without exaggeration:

| Category | Status | What ARGUS Actually Supports |
|---|---|---|
| **Domain Intelligence** | `Implemented` | DNS records (`A/AAAA/MX/NS/TXT/CNAME`), WHOIS/RDAP, Certificate Transparency (`crt.sh`), TLS inspection, Wayback snapshots, subdomain discovery, tech fingerprinting |
| **Network & IP Intelligence** | `Implemented` (`ip.ports` opt-in) | RDAP/ASN/prefix lookups, reverse DNS, IP geolocation metadata, passive routing context; active TCP port probing disabled by default (`ENABLE_ACTIVE_PORT_CHECKS=false`) |
| **Email & Identity** | `Implemented` | Email syntax & MX/SPF/DMARC DNS validation, Gravatar/public profile hints, GitHub commit/email correlation |
| **Username Investigation** | `Implemented` | Multi-platform public profile collectors + **Username Workbench** permutation generator (syntax candidates only — no blind automated scraping claims) |
| **Person & Organization** | `Implemented` | Public registry/corporate search hooks, Wikidata/Wikipedia context, public web mention collectors, alias expansion |
| **Code & Technical Footprints** | `Implemented` | GitHub public user/org/repo collectors, technology stack & header analysis, robots/sitemap inspection |
| **Apps & Play Games OSINT** | `Implemented` | Google Play package lookup (`HTMLParser` + JSON-LD metadata), curated catalog import/matching, developer attribution & cross-correlation |
| **Search Fabric** | `Implemented` (external engine optional) | Native DuckDuckGo HTML/API provider + optional self-hosted **SearXNG** adapter; Brave paid adapter intentionally disabled without quota guard |
| **Contextual Dorking (GHDB)** | `Implemented` | Target-aware Google/Bing/DuckDuckGo/GitHub query builder opening curated investigation queries on user click (no automated search bot scraping) |
| **Phone Intelligence** | `Partial` | Library-backed parsing (`phonenumbers`), country/carrier/line-type classification, number-format normalization — no live telecom SS7/HLR queries |
| **Crypto & Blockchain** | `Implemented` | Address format detection (`BTC`, `ETH`, `SOL`, etc.) and public explorer metadata lookups where public APIs are reachable |
| **Image & Media Intelligence** | `Implemented` | EXIF metadata extraction, perceptual/cryptographic hashing, size/dimension telemetry, and authenticated media retrieval |
| **Certificates & File Hashes** | `Implemented` | X.509/CT serial lookups and hash enrichment collectors (`hash`, `cert`) |
| **Google Owner OAuth Telemetry** | `Opt-In` | Strict PKCE + email-verified owner-only OAuth (`Play Games me`, primary Calendar, Workspace `my_customer` with explicit consent). Bare GAIA IDs marked shape-only/unverified |
| **AI Correlation & Analyst Mode** | `Optional` | Local deterministic correlated analyst always works offline; optional external OpenAI, Anthropic, or local Ollama integration |
| **Knowledge Graph 2.0 & Resolution** | `Implemented` | Interactive React Flow graph (5 modes, shortest path, neighborhood depth, SVG export) + human-in-the-loop entity merge/split |
| **Map Intelligence (GeoINT)** | `Implemented` | Interactive Leaflet world map with OpenStreetMap/GeoJSON boundaries, Canvas heatmap, precision/admin-aware clustering, heuristic 0–100 independent-source corroboration, contradiction penalties, temporal shifts, unmapped/Nominatim cache, and separate phone numbering context (see [docs/MAP_INTELLIGENCE.md](docs/MAP_INTELLIGENCE.md)) |
| **Background Scaling & Live SSE** | `Single-Node` | In-process sequential `BackgroundTasks` runner (`runner.py`) with DB task leases & process-local SSE (`events.py`); multi-worker Celery/Redis broker is not built |

> [!IMPORTANT]
> Full technical boundaries — including what requires external instances (SearXNG) or optional credentials (LLM providers, Google Owner OAuth) — are transparently cataloged in [docs/FEATURE_INVENTORY.md](docs/FEATURE_INVENTORY.md).

---

<div align="center">
  <img src="assets/argus-divider-pipeline.svg" alt="Intelligence Pipeline" width="100%" />
</div>

## 7. Intelligence Pipeline

```text
┌─────────┐    ┌──────────┐    ┌────────────┐    ┌───────────────┐    ┌─────────────┐    ┌──────────────┐    ┌───────────┐
│ TARGET  │ ─▶ │ PLANNING │ ─▶ │ COLLECTION │ ─▶ │ NORMALIZATION │ ─▶ │ CORRELATION │ ─▶ │ VERIFICATION │ ─▶ │ REPORTING │
└─────────┘    └──────────┘    └────────────┘    └───────────────┘    └─────────────┘    └──────────────┘    └───────────┘
 Auto-detect    Score 38        Safe SSRF-        Canonical          Cross-target       Hypotheses vs      15-Section
 14 types &     collectors      guarded HTTP      Entity & Edge      pivots & entity    contradictions &   PDF/MD/HTML/
 normalize      by mode         w/ rate limits    deduplication      resolution cues    user sign-off      JSON/CSV
```

---

## 8. Core Features

- **38 Registered Collectors across 14 Target Types:** `domain`, `ip`, `url`, `email`, `username`, `name`, `organization`, `phone`, `crypto`, `hash`, `cert`, `asn`, `image`, and `gaia`.
- **Execution Modes:** `fast` (essential passive checks), `standard` (balanced suite), `deep` (extended collectors + correlation pivots), plus optional **Adaptive Expansion**.
- **Interactive Knowledge Graph 2.0:** Switch between *Standard*, *Clusters*, *Infrastructure*, *Identity*, and *Evidence* lenses; filter by minimum confidence, entity type, source collector, or relationship family; trace shortest directed/undirected paths; export vector SVGs.
- **Evidence Provenance & Contradiction Tracking:** Every entity claim tracks `source_count`, `confidence`, direct `EvidenceRecord` items, and flagged `contradictions` or unresolved `hypotheses`.
- **Portable Evidence Archives:** Export and import self-contained `.zip` investigation bundles with schema metadata and attachments (`portability.py`).
- **Operational Telemetry & Health:** Real backend-computed metrics on dashboard, collector failure tracking, Provider Scout recommendations, and structured JSON logs with credential redaction.

---

## 9. Configuration Reference

Settings live in `backend/.env` (created automatically by `install.ps1` / `install.sh`). Key variables:

| Variable | Default | Purpose |
|---|---|---|
| `ENVIRONMENT` | `development` | `development` or `production` (enforces HTTPS CORS, trusted hosts, and secret strength in `production`) |
| `SECRET_KEY` | Auto-generated hex | JWT signing key (must be >= 32 random characters in production) |
| `DATABASE_URL` | `sqlite:///./argus.db` | SQLAlchemy DB URL (SQLite local default; PostgreSQL driver included) |
| `TRUSTED_HOSTS` | `127.0.0.1,localhost` | Allowed HTTP `Host` headers |
| `CORS_ORIGINS` | `http://127.0.0.1:8000,...` | Explicit allowed browser origins |
| `ARGUS_BOOTSTRAP_DEFAULT_ADMIN` | `true` (dev only) | Seeds initial local admin account if database has zero users |
| `ALLOW_PUBLIC_REGISTRATION` | `false` (`true` on local/public) | Enables self-service `/api/v1/auth/register` account creation |
| `GUEST_ENABLED` / `GUEST_RETENTION_DAYS` | `true` / `7` | Enables anonymous guest sessions and days before expired guest cleanup |
| `GUEST_MAX_INVESTIGATIONS` | `10` | Maximum concurrent investigations per guest session |
| `ENABLE_ACTIVE_PORT_CHECKS` | `false` | Enables opt-in `ip.ports` active TCP checks when explicitly set `true` |
| `SEARXNG_BASE_URL` | *(empty)* | Optional URL of your self-hosted SearXNG instance for Search Fabric |
| `OPENAI_API_KEY` / `ANTHROPIC_API_KEY` / `OLLAMA_BASE_URL` | *(empty)* | Optional AI Analyst provider configuration |

---

## 10. Troubleshooting

| Symptom | Likely Cause & Fix |
|---|---|
| **Backend fails at boot with `Production requires...` validator error** | `ENVIRONMENT=production` requires HTTPS `CORS_ORIGINS`, explicit `TRUSTED_HOSTS`, non-default `SECRET_KEY`, and `ARGUS_BOOTSTRAP_DEFAULT_ADMIN=false`. On Termux, run `argus repair` (or `bash install.sh`) to back up `.env` and migrate legacy loopback configs safely, or run `argus doctor`. |
| **Port `8000` already in use** | Run `cd backend && uvicorn app.main:app --host 127.0.0.1 --port 8080` or stop the previous instance (`argus stop`). |
| **Frontend assets return 404 when opening `http://127.0.0.1:8000`** | Build the production UI bundle first (`cd frontend && npm run build`) so `frontend/dist` exists for FastAPI to serve. |
| **SSE live updates disconnect behind a reverse proxy** | Ensure proxy buffering is disabled (`X-Accel-Buffering: no`) and read timeouts allow long-lived `text/event-stream` responses. |
| **Cryptography / `pip install` fails on Termux / ARM** | Install Termux's native package `pkg install -y python-cryptography` and re-run `bash install.sh` (do not compile cryptography via pip on Termux). Run `argus doctor` to verify `.venv` has `--system-site-packages`. |
| **AI Analyst shows "Local Correlated Mode"** | This is expected when no external LLM key is configured — ARGUS uses its built-in deterministic synthesis without sending data externally. |

---

## 11. Security, Ethics & Responsible Use

- **Authorization Only:** Use ARGUS strictly on infrastructure, indicators, and research subjects you own or are legally authorized to investigate. Respect platform Terms of Service and applicable privacy/cybersecurity laws.
- **Built-in Protections:** Outbound HTTP requests (`safe_http.py`) enforce private/loopback/link-local SSRF protections, size limits, and timeout ceilings; uploaded attachments restrict MIME/extension types; JWT tokens are never intentionally logged verbatim (`redact_sensitive`).
- **Operational Scope:** For single-user or small-team local deployments, ARGUS runs tasks sequentially inside FastAPI's in-process runner. Do not rely on ARGUS's built-in SQLite + in-process SSE setup for high-concurrency multi-tenant production clusters without adding an external worker queue and PostgreSQL.

---

## 12. Project Architecture

```text
ARGUS/
├── argus_cli.py                 # Cross-platform launcher, password reset, service controller
├── install.sh                   # Linux / macOS / Termux automated installer
├── install.ps1                  # Windows PowerShell automated installer
├── assets/                      # Permanent SVG brand marks, dividers, GIF & screenshots
├── docs/                        # Audit notes, multi-platform architecture, Termux guides
├── scripts/                     # Build & test automation (check.sh, build_android.ps1, build_windows.ps1, run_e2e.ps1)
├── mobile/                      # Capacitor 6 Android project & AndroidKeyStore secure storage plugin
├── desktop/                     # Tauri 2 Windows shell, DPAPI store, NSIS installer packaging
├── e2e/                         # Playwright desktop & mobile (390x844) end-to-end tests
├── backend/
│   ├── desktop_entry.py         # PyInstaller packaged backend entrypoint (ARGUS-Setup-x64.exe)
│   ├── requirements.txt
│   ├── app/
│   │   ├── main.py              # FastAPI routes, SSE stream, SPA/icon serving, middleware
│   │   ├── core/                # Config validation, JWT/SSE auth, DB setup, JSON logging
│   │   ├── collectors/          # 38 OSINT collectors + SSRF-safe HTTP client + registry
│   │   ├── services/            # Planner, runner, enrichment, correlation, resolution, graph, reports
│   │   └── models/schemas       # SQLAlchemy models & Pydantic request/response contracts
│   └── tests/                   # Pytest regression & integration suite
└── frontend/
    ├── public/                  # Brand SVG marks, 16..512px PNG/ICO icons, web manifest
    └── src/
        ├── components/          # Shared ArgusBrand lockups, unified Layout shell, UI primitives
        ├── pages/               # Overview, Investigations, Workspace, Graph 2.0, Workbenches
        └── theme.css            # Unified dark obsidian + crimson-to-gold design tokens
```

---

## 13. Development & Testing

```bash
# Backend checks (virtual environment)
cd backend
python -m compileall -q app tests
pytest -q

# Frontend checks
cd ../frontend
npm test
npm run build

# Browser E2E checks (desktop + mobile viewport)
cd ..
powershell -ExecutionPolicy Bypass -File scripts/run_e2e.ps1
```

Or run the repository verification script from the root directory:

```bash
bash scripts/check.sh
```

---

## 14. License

ARGUS is released under the **MIT License** — see [LICENSE](LICENSE) for full terms.

---

## 15. Support ARGUS

Bitcoin donations are optional and support ARGUS development, it's on the address below. Thank you ❤️

```text
bc1q4jmwl8s4ee388rn6jrku2lmjaawym98eqyrh7x
```
