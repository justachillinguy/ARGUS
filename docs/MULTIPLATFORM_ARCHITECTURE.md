# ARGUS Multi-Platform Architecture, Authentication & Release Guide

This document describes the verified multi-platform implementation of **ARGUS** across **Web / PWA**, **Android (Capacitor)**, and **Windows Desktop (Tauri 2 + PyInstaller)**, including anonymous Guest Sessions, Refresh Token Rotation, Transactional Guest-to-Account Conversion, Local vs. Connected Server Modes, and Reproducible Build Instructions.

---

## 1. Platform Overview

All three clients render the same React/TypeScript application (`frontend/src/`) and communicate with the same FastAPI REST & SSE backend (`backend/app/main.py`):

| Client | Shell / Packaging | Auth Credential Storage | Local Backend Support |
|---|---|---|---|
| **Web / PWA** | Vite build served by FastAPI (`frontend/dist`) or Vercel (`vercel.json`) with Web App Manifest + Service Worker (`frontend/public/sw.js`) | Short-lived in-memory JWT access token + `HttpOnly` refresh cookie (`argus_refresh`) + double-submit CSRF header (`argus_csrf`) | Runs against local CLI/Docker/Termux backend or remote HTTPS server |
| **Android APK** | Capacitor 6 shell (`mobile/`) wrapping `frontend/dist` (`org.argus.osint`) | Native AndroidKeyStore AES-256-GCM encryption via `ArgusSecureStoragePlugin.java` (`EncryptedStorage` SharedPreferences) | Connects to remote HTTPS server or explicit local loopback/LAN host (per Android Network Security Config); Android does **not** bundle Python/SQLite inside the APK (use Termux for local Android hosting) |
| **Windows Desktop** | Tauri 2 shell (`desktop/`) bundling PyInstaller FastAPI executable (`argus-backend.exe`) & NSIS installer (`ARGUS-Setup-x64.exe`) | Windows DPAPI-protected encrypted credential store (`%APPDATA%\ARGUS\desktop\credentials.bin`) + local signing key (`%APPDATA%\ARGUS\desktop\session.key`) | Starts bundled `argus-backend.exe` automatically in **Local Workspace** mode; can also switch to **Connected Server** mode |

---

## 2. Operating Modes: Local Workspace vs. Connected Server

- **Local Workspace (`mode: "local"`):**
  - On **Windows Desktop**, Tauri (`desktop/src-tauri/src/lib.rs`) allocates an ephemeral loopback TCP port (`127.0.0.1:<port>`), spawns the bundled `argus-backend.exe` (`backend/desktop_entry.py`) with `ARGUS_DATA_DIR=%APPDATA%\ARGUS\data`, passes a random `ARGUS_LOCAL_HANDSHAKE` header token for clean shutdown, waits for `/api/health` HTTP `200`, and only then shows the window.
  - On **Web / Termux / CLI**, `argus_cli.py`, `install.ps1`, or `install.sh` runs Uvicorn on `127.0.0.1:8000` using local SQLite (`backend/data/argus.db`).
  - Accounts and guest workspaces created in local mode exist **only** in that local database.

- **Connected Server (`mode: "server"`):**
  - The client stores the selected endpoint in platform-appropriate storage (`ServerConnectionPanel.tsx`, `frontend/src/lib/platform.ts`), tests `/api/health`, displays connection latency & mode metadata, and validates **HTTPS** for non-local/production servers.
  - Switching server endpoints warns the user clearly that accounts belong to the backend instance where they were registered and investigations do not automatically migrate across different servers.
  - Note: ARGUS does **not** run a centralized official cloud service or cross-database sync server. Multi-device access works whenever devices connect to the same self-hosted ARGUS backend.

---

## 3. Authentication, Guest Sessions & Security Architecture

### 3.1 Token & Session Design (`backend/app/core/security.py`, `backend/app/models.py`)

- **Short-lived Access Tokens:** JWTs (`HS256`, default 30 minutes via `ACCESS_TOKEN_MINUTES`) enforce strict `iss="argus-api"`, `aud="argus-client"`, `sub`, `ver` (`auth_token_version`), `jti`, `sid` (`auth_sessions.id`), and `gst` (`is_guest`).
- **Rotating Refresh Tokens:** Stored server-side in `auth_sessions` using HMAC-SHA256 (`refresh_token_hash`), bound to `token_family`, `client_type` (`web`, `android`, `windows`, `api`), and `expires_at`.
  - Every `POST /api/v1/auth/refresh` verifies the active session and rotates the refresh token in-place.
  - Presenting an already-rotated token triggers **replay detection**, revoking the entire session family.
- **Browser Cookie + CSRF (`client_type: "web"`):** Sets `HttpOnly`, `SameSite=Lax` (`Secure` in production) `argus_refresh` cookie + readable `argus_csrf` cookie verified on `/auth/refresh` and `/auth/logout` via `X-CSRF-Token`.
- **Native Clients (`client_type: "android" | "windows"`):** Receive rotating refresh tokens via response payload and store them exclusively in AndroidKeyStore AES-GCM (`ArgusSecureStoragePlugin`) or Windows DPAPI (`dpapi_save_secret`), never in `localStorage`.

### 3.2 Guest Sessions (`POST /api/v1/auth/guest`)

- Creates a server-side `User` row (`is_guest=True`, `role="guest"`, `guest_expires_at = now + GUEST_RETENTION_DAYS`, default `7` days) and an `AuthSession` row.
- Client never supplies a guest user ID; identity is strictly server-generated and authenticated via signed JWT + revocable `AuthSession`.
- **Guest Permissions & Quotas (`backend/app/core/config.py`, `runner.py`, `analysis.py`, `main.py`):**
  - Guests can create/run investigations, inspect evidence/graph/timeline/reports, export portable `.zip` bundles, import compatible bundles into their own workspace, upload images, and add annotations.
  - Guests receive configurable resource quotas (`GUEST_MAX_INVESTIGATIONS=10`, `GUEST_MAX_TASKS_PER_INVESTIGATION=25`, `GUEST_CREATE_RATE_LIMIT_PER_MINUTE=15`).
  - Guests are strictly blocked (`403`) from administrative user/audit endpoints, OAuth flows (`GoogleOwner`), plugin registration/deletion, monitoring schedules, Search Fabric, Provider Scout external fetches, active (`risk != "passive"`) or credentialed collectors, and external paid LLM calls (`_owner_allows_external_llm`).
  - Owner scoping and IDOR checks (`owned_investigation`, `UploadedMedia.owner_id`) isolate guests from all other guests and registered users, including cross-user media `/api/v1/media/{filename}`.
- **Retention & Cleanup:** Access tokens expire after 30 minutes without deleting workspace data. Expired guest workspaces past `guest_expires_at` are purged cleanly (investigations, related entities/evidence/events/collections, and disk files in `UPLOADS_DIR`) at backend startup and via `POST /api/v1/admin/guests/cleanup`.

### 3.3 Transactional Guest-to-Account Conversion (`backend/app/services/guest_lifecycle.py`)

`GET /api/v1/auth/guest/summary` and `POST /api/v1/auth/guest/convert`:
1. Requires an active, non-expired authenticated guest session (`sid` + JWT).
2. Validates either destination new account (`mode="register"` — respecting `ALLOW_PUBLIC_REGISTRATION` or guest signup) or destination existing registered account (`mode="login"` — verifying password and preventing two registered accounts from merging).
3. Supports **preview mode** (`confirm_transfer=false`), returning counts (`investigations`, `entities`, `evidence`, `relationships`, `attachments`, `annotations`, `collections`, `saved_searches`) before mutating data.
4. Executes an atomic database transaction moving ownership (`owner_id`) across:
   - `Investigation` (with cascading targets, entities, relationships, evidence, hypotheses, contradictions, snapshots, runs, tasks, timeline/event logs)
   - `UploadedMedia` (`owner_id`)
   - `AnalystAnnotation` (`owner_id`)
   - `MonitoringSchedule`, `InvestigationCollection`, `SearchFabricRun`, `IntelligenceRecord`, `EntityResolution`
   - Deduplicating `(owner_id, source, candidate_key)` collisions on `ProviderScoutCandidate` and conflicting `SavedSearch` names without overwriting existing destination records
5. Marks the obsolete guest user inactive and revokes all guest sessions **only after** commit succeeds; any failure rolls back cleanly leaving the guest workspace intact.

---

## 4. Windows Data Storage, Backup & Lifecycle

On Windows Desktop (`ARGUS-Setup-x64.exe`):

| Purpose | Path |
|---|---|
| Installed Application Binaries | `%LOCALAPPDATA%\ARGUS\` (default per-user NSIS install; no Admin UAC required) |
| Local SQLite Database | `%APPDATA%\org.argus.osint.desktop\data\argus.db` |
| Uploaded Media | `%APPDATA%\org.argus.osint.desktop\data\uploads\` |
| DPAPI-Encrypted Session Credentials | `%APPDATA%\org.argus.osint.desktop\credentials\*.dpapi` |
| Local Signing Secret (`SECRET_KEY`) | `%APPDATA%\org.argus.osint.desktop\config\jwt_secret.dpapi` |
| Local Backend Logs | `%APPDATA%\org.argus.osint.desktop\logs\backend.log` |
| Exports & Temporary Files | `%APPDATA%\org.argus.osint.desktop\exports\` & `tmp\` |

- **Upgrades & Uninstalls:** User data in `%APPDATA%\org.argus.osint.desktop\` is separate from installation binaries and is **preserved** during upgrades and uninstalls.
- **Backup & Recovery:** To back up local desktop workspaces, stop ARGUS Desktop completely and archive `%APPDATA%\org.argus.osint.desktop\data\` (both `argus.db` and `uploads/`). Restore by stopping ARGUS Desktop and restoring those files before launching.
- **Local Account Recovery:** Forgot local admin/user password on a CLI/server instance? Run `python argus_cli.py reset-password <email>` (prompts interactively for a new >= 12-char password) when local email delivery is unconfigured.

---

## 5. Reproducible Build & Verification Commands

> GitHub Actions are intentionally unused; all builds run locally via reproducible scripts.

### 5.1 Backend + Web Verification
```powershell
cd backend
.\.venv\Scripts\python.exe -m compileall -q app
.\.venv\Scripts\python.exe -m pytest -q

cd ..\frontend
npm test
npm run build
npm audit --omit=dev
```

### 5.2 Browser End-to-End Suite (Playwright — Desktop + Mobile 390x844)
```powershell
powershell -ExecutionPolicy Bypass -File scripts\run_e2e.ps1
```

### 5.3 Android APK Build (Capacitor 6 + Gradle, JDK 17)
```powershell
powershell -ExecutionPolicy Bypass -File scripts\build_android.ps1
# Output (debug-signed):
# mobile\android\app\build\outputs\apk\debug\app-debug.apk
```

### 5.4 Windows Desktop Installer Build (PyInstaller + Tauri 2 + NSIS)
```powershell
powershell -ExecutionPolicy Bypass -File scripts\build_windows.ps1
# Outputs (unsigned):
# desktop\dist\ARGUS-Setup-x64.exe
# desktop\src-tauri\target\release\bundle\nsis\ARGUS_0.2.0_x64-setup.exe
```

### 5.5 Icon Regeneration (from `frontend/public/icon-512.png`)
```powershell
.\backend\.venv\Scripts\python.exe scripts\generate_platform_icons.py
```

---

## 6. Known Boundaries & Honest Limitations

1. **Signing Status:**
   - Android APK (`app-debug.apk`) is **debug-signed** (`CN=Android Debug`). Production Google Play / public distribution requires a release keystore and `assembleRelease`.
   - Windows installer (`ARGUS-Setup-x64.exe`) is **unsigned**. Windows SmartScreen may display an "Unknown publisher" warning until signed with a real code-signing certificate.
2. **Email Delivery / Password Reset / MFA:** No SMTP mailer is bundled; password reset in local deployments is performed via `argus_cli.py reset-password <email>`. External MFA/SSO are not enabled.
3. **Android Offline / Local Mode:** The Android APK runs the ARGUS web UI natively in a Capacitor WebView and requires a reachable ARGUS backend (self-hosted HTTPS server or Termux local instance). Live OSINT collection cannot execute without backend connectivity; `sw.js` caches only app shell assets and shows an honest offline indicator (`offline.html`) when disconnected.
4. **Desktop Runtime Dependencies:** Tauri 2 uses Microsoft Edge WebView2 on Windows 10/11 (bundled NSIS bootstrapper checks/installs WebView2 if missing).
