# Troubleshooting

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

## App connection

Connected Android uses `http://127.0.0.1:8000` for Termux by default. In Termux run `argus status` and `argus doctor`, then use **Check again** in ARGUS. A healthy local engine can still serve saved cases if internet access or a public provider is unavailable. Use [the Termux guide](TERMUX.md) for install and repair commands.

On Windows, try **Settings → Diagnostics**. The local process uses a private loopback port and an application-specific key. Restart it through **Settings → Connection**. See [Windows](WINDOWS.md) for paths and version details.
