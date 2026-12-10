# ARGUS Multi-Platform Implementation Audit (Baseline)

Date: 2026-12-09
Branch: `main` (`42d3ed5`)
Audited against actual codebase, test execution, and local build tooling.

## 1. Environment & Toolchain Availability
- **Node.js / npm**: Installed (`node`, `npm`, `npx`).
- **Python**: `backend/.venv` (Python 3.12 with production deps + `pytest`, `httpx`), `uv` installed, `pyinstaller` installed globally (`C:\Python314\Scripts\pyinstaller.exe`; will install in `.venv` for exact dependency bundling).
- **Rust / Cargo**: Installed (`rustc 1.98.1`, `cargo 1.98.1`), Visual Studio 2022 + WebView2 Runtime (`158.0.4370.61`) installed.
- **Android SDK**: Installed (`C:\Android\android-sdk` with `platforms/android-33..36`, `build-tools/34..36`, `platform-tools/adb`), JDK 17 (`C:\Program Files\Microsoft\jdk-17.0.19.10-hotspot`).

## 2. Baseline Verification Results
- **Frontend unit tests (`npm test`)**: 5 files, 22 tests passed (Vitest).
- **Frontend build (`npm run build`)**: `tsc -b && vite build` passed (code-split chunks; largest JS chunk `247.93 kB`).
- **Backend tests (`pytest -q`)**: Initially failed 28/150 when `backend/.env` existed locally (`TRUSTED_HOSTS=127.0.0.1,localhost` rejected Starlette `TestClient`'s `testserver` host). Fixed `conftest.py` / `config.py` with `ARGUS_IGNORE_DOTENV=1` for deterministic pytest isolation without touching developer `.env`.

## 3. Feature Status Classification

### Verified Working
- **Core OSINT Engine & API**: FastAPI app (`backend/app/main.py`) with SQLAlchemy models, idempotent `migrate_schema`, 38 registered collectors, task planner/runner, SSE (`/api/v1/investigations/{id}/events`) via Bearer header, entity/relationship/evidence/contradiction/hypothesis/timeline/report/portability endpoints.
- **First-Admin Registration & Bootstrap**: Atomic `is_initial_admin` partial unique index, scrypt password hashing, forced password rotation on `argus`/`argus` bootstrap, account-wide logout via `auth_token_version`.
- **Owner-Scoped Media**: `/api/v1/investigations/upload-image` + `UploadedMedia` + `/api/v1/media/{filename}` with Bearer auth.
- **Portability Export/Import**: Checksummed JSON bundles (`portability.py`) with attachment rehoming and ID remapping.
- **Frontend Workstation & Brand Identity**: Obsidian/crimson/amber/gold palette (`theme.css`), `ArgusEyeMark`, React Flow Graph 2.0, Investigation Workspace, Search Fabric, Provider Scout, Dorks, Username Workbench, Intelligence Engine.

### Implemented but Unverified / Partial
- **PWA Installability**: `manifest.webmanifest` and icon PNGs exist in `frontend/public/`, `index.html` links them, but **no Service Worker**, no offline fallback screen, no cache versioning/update handler, and no install prompt/verification exist.
- **Mobile Experience**: Responsive CSS breakpoints (`760px`, `480px`, `360px`) and slide-out drawer exist, `Layout.tsx` has mobile menu open/Escape test, **but** there is no bottom mobile navigation bar, `WorkspacePage` renders dense desktop action strips/9 horizontal tabs/all panels on phones, `GraphPage` lacks a mobile compact relationship-list view and touch-scroll conflict protection, and `SettingsPage` is static informational cards + password change only.
- **Authentication & Session Lifecycle**: `access_token_minutes` defaults to 720m in dev (60m in prod), tokens are stored in `sessionStorage` (lost on tab/app close), there is no refresh-token rotation or revocation table, no user self-registration after initial admin (unless enabled/designed), no password reset/verification honesty block, and no server endpoint switcher.

### Missing
- **Guest Mode & Anonymous Sessions**: No guest role/identity, no `POST /api/v1/auth/guest` endpoint, no guest rate limits/quotas, no guest expiry/retention policy, no Continue as Guest UI.
- **Guest-to-Account Conversion**: No transactional guest workspace claim/transfer endpoint, no preview summary, no collision/rollback protection.
- **Multi-User Open Registration (Server Mode)**: Currently `POST /api/v1/auth/register` returns 403 as soon as `User.count() > 0`. Need safe configurable/self-service registration for normal `analyst` accounts (preserving initial-admin protections) so users on a server or converting from guest can register accounts.
- **Settings & Server Connection Management**: No server endpoint switcher (Local vs Remote Server mode), connection test, session expiry display, guest workspace management (expiry warning, export, delete), or backup/recovery controls.
- **Android Native App (Capacitor)**: Not initialized (`capacitor.config.*`, `android/` project, native plugins, APK build missing).
- **Windows Desktop App (Tauri 2 + Bundled Backend)**: Not initialized (`src-tauri/`, Rust lifecycle manager, PyInstaller backend spec/packaging, Windows AppData paths, `ARGUS-Setup-x64.exe` installer missing).
- **Browser E2E Tests**: No Playwright suite verifying full guest -> investigate -> graph -> export -> register/convert -> logout -> login -> mobile viewport flows.
