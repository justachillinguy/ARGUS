# ARGUS 0.2.2 release audit

## Baseline and root cause

The baseline is `main` at `d897a6b`, also the `v0.2.1` tag.

| GitHub artifact | What actually ships |
| --- | --- |
| `v0.2.0` Android APK | Connected client; a backend is required. |
| `v0.2.0` Windows installer | Unsigned Windows x64 desktop and packaged Python backend. |
| `v0.2.1` standalone APK | Debug-signed ARM64 package with an embedded backend; authentication and manual workspaces run locally. |
| `v0.2.1` Windows installer | Reused, explicitly named v0.2.0 installer; same SHA-256 as the earlier release, not a v0.2.1 build. |

PR [#18](https://github.com/justachillinguy/ARGUS/pull/18) addressed connected Android transport and trusted LAN HTTP. PR [#19](https://github.com/justachillinguy/ARGUS/pull/19) changed Tauri window controls and redirect handling. PR [#20](https://github.com/justachillinguy/ARGUS/pull/20) introduced the Android embedded backend and the Vercel Preview test. Its frontend used the presence of that backend plus the local workspace setting to infer that a device was offline. The embedded API separately disallowed live execution regardless of connectivity. Changing the label by itself cannot make the general execution API available.

## Implemented scope

Workspace location, backend health, connectivity and capability are separate. On Android the engine stays on an automatically assigned loopback port with app and user authorization; the same app-private database and signing secret are used after an update signed by the same key. An exclusive file lock prevents a second embedded backend from opening the same workspace.

The native Android network state uses OS validation. The authenticated Android capabilities endpoint advertises the manual public DNS tool separately from general execution. The lookup sends only the chosen public domain and DNS record types to a fixed Cloudflare DNS-over-HTTPS endpoint. It never follows redirects, accepts a proxy from environment settings, uses arbitrary destinations, or sends evidence or credentials. Calls have concurrency and per-account rate limits and do not enqueue or auto-resume jobs. Lookup results are not silently saved.

The embedded backend continues to reject general collectors, run/resume endpoints, active probes, agent execution and administrative calls. Android is not presented as equivalent to Windows or a hosted deployment. Native package support and remote-provider reachability are not inferred from a green build or an online device.

## Verification gates

- Validate the exact candidate APK/EXE on Android ARM64 and on clean Windows x64, respectively.
- Exercise guest and account sessions, app restart and same-key upgrade, import/export, and recovery after network changes.
- Use only controlled fixtures for automated network tests; a running fixture isn't evidence that a production provider or a packaged app was tested.
- Verify artifact hashes, package version, mode and signing against the candidate commit. An APK signed with the debug key isn't a production release.
- Keep the existing public releases unchanged. Do not promote this candidate without the missing platform and signing checks.
