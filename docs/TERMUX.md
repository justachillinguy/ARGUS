# Install ARGUS in Termux

## Connected Android app

The guided Connected APK opens this setup before the sign-in screen. After you start the server in the standard Termux shell, choose **Check connection and open ARGUS**. It tests and saves the local URL automatically; no LAN HTTP or root access is needed. The guide uses the pinned backend revision bundled as text in the app, not an automatic script download. If Android stops Termux, run `argus start` again; case data belongs to the backend rather than the APK. The guided APK has a separate app ID so it can be installed without uninstalling the original build.

If Termux is missing, **Install Termux from Google Play** opens the official listing in the Play Store (or opens the listing in a browser). Use **Official install options** for F-Droid or GitHub if the Play edition is unavailable. If the running backend disappears, the app shows a warning with **Open Termux** and **Check again**. Run `argus start` in Termux and return to ARGUS; no command is run by the APK.

### Updating an existing guided installation

The APK update alone does not update the Termux server. Export important cases first. In the source checkout used for your original install (usually `~/argus-connected`), fetch the release and use the explicit version from the GitHub release notes:

```bash
cd ~/argus-connected && git fetch origin tag v0.2.10-rc.1 && git checkout --detach refs/tags/v0.2.10-rc.1 && argus stop && bash install.sh && argus start
```

This updates the runtime without uninstalling the app or deleting the Termux data directory. On Android the saved server connection remains in place. If you use a remote server, ask its operator to update the backend instead.

## Before running

1. Open Termux (use a current Termux build from a trusted F-Droid/GitHub release) and install required system packages — **using Termux's native `python-cryptography` package** so pip never has to compile Rust/C cryptography extensions from source:

```bash
pkg install -y python python-cryptography nodejs-lts git unzip
```

*(You do **not** need `pkg upgrade` or `rust`/`clang` just to install `cryptography` on Termux; `install.sh` automatically checks for `python-cryptography` and installs it via `pkg install -y python-cryptography` if missing.)*

2. Clone the repository (or extract the ZIP to `~/argus-source`):

```bash
git clone https://github.com/justachillinguy/ARGUS.git
cd ARGUS
bash install.sh
argus
```

## What `install.sh` does on Termux

1. `[ARGUS] Detecting Termux...` — detects Android Termux via `TERMUX_VERSION` / `$PREFIX`.
2. `[ARGUS] Checking native dependencies...` — ensures `python`, `node`, `npm`, and native `python-cryptography` (`>=50.0.0,<52.0`, matching Termux's `51.0.1` package) are installed.
3. `[ARGUS] Validating cryptography...` — builds or safely repairs `~/.argus/backend/.venv` with `--system-site-packages` (so the virtualenv uses Termux's native `python-cryptography`), verifies `cryptography.fernet.Fernet` inside `.venv`, and reconciles Python dependencies without compiling `cryptography` from source.
4. `[ARGUS] Checking environment configuration...` — creates a fresh local configuration (`ENVIRONMENT=development`, `TRUSTED_HOSTS=127.0.0.1,localhost`, loopback `CORS_ORIGINS`, `ARGUS_BOOTSTRAP_DEFAULT_ADMIN=true`) or **safely migrates legacy Termux `.env` files** (creating a timestamped `.env.bak.*` backup while preserving `SECRET_KEY`, `DATABASE_URL`, provider credentials, and user data). Genuine remote/custom production deployments are never downgraded.
5. `[ARGUS] Building frontend...` — installs frontend packages, runs `termux-fix-shebang` on `node_modules/.bin/*`, and builds `frontend/dist`.
6. `[ARGUS] Installation verified successfully.` — validates `Settings`, `app.main`, `Fernet`, and SQLite schema readiness.

## Permanent fix for `Production requires an explicit trusted_hosts allowlist`

Older ARGUS Termux installations wrote `ENVIRONMENT=production` with loopback `CORS_ORIGINS` and no `TRUSTED_HOSTS`, causing upgrades to fail at startup with `ValidationError: Production requires an explicit trusted_hosts allowlist`.

- Fresh Termux installs now configure `ENVIRONMENT=development` and `TRUSTED_HOSTS=127.0.0.1,localhost`.
- Existing Termux installs are automatically migrated with a backup of `.env` by `bash install.sh`, `argus repair`, or `argus start` preflight checks whenever the `.env` matches a local SQLite/loopback Termux profile.
- Genuine remote production deployments (non-loopback hosts, HTTPS origins, or PostgreSQL) remain strictly validated and are never silently weakened.

## Opening ARGUS

On a new empty database the installer enables a **local-only captive bootstrap account**: sign in as `argus@localhost` (or username `argus`) with initial password `argus`, then immediately set a new password when prompted. Do not expose this local setup to other devices or the public Internet.

Open in Android Chrome or another browser on your device:

```text
http://127.0.0.1:8000
```

## Commands

```bash
argus          # start ARGUS on 127.0.0.1:8000 (default command)
argus status   # check whether the API is responding
argus stop     # stop the local service
argus restart  # restart the service
argus logs     # follow the application log
argus doctor   # diagnose Python, venv, cryptography, .env, DB, frontend, and port
argus repair   # safely migrate legacy local Termux .env (creates timestamped backup)
argus help     # show commands
```

## Upgrading an existing installation

Run `bash install.sh` from the updated repository directory. Your SQLite database (`~/.argus/backend/data/argus.db`), uploaded media (`~/.argus/backend/data/uploads/`), `SECRET_KEY`, provider credentials, and logs are preserved; legacy `.env` files are backed up and migrated automatically, and any older Termux `.venv` created without `--system-site-packages` is safely rebuilt without touching your database or `.env`.

## Data and configuration locations

- Application source: `~/.argus/`
- SQLite database: `~/.argus/backend/data/argus.db`
- Backend environment: `~/.argus/backend/.env` (backups: `~/.argus/backend/.env.bak.*`)
- Service log: `~/.argus/logs/argus.log`
- PID file: `~/.argus/run/argus.pid`

Back up the database file and `.env` separately. Keep `.env` private because it contains the signing secret and any provider API keys.

## Termux notes

- Keep Termux running while using ARGUS; Android may suspend or terminate background processes under battery optimization.
- The service binds to `127.0.0.1` by default and is not reachable by other devices on your network.
- Run `argus doctor` if ARGUS ever fails to start; it prints concise `[OK]`/`[WARN]`/`[FAIL]` diagnostics and exact fix commands instead of raw tracebacks. Do not run ARGUS as root.
