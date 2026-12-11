# ARGUS on Android

Both APKs show **ARGUS** in the launcher. GitHub release assets use edition names so you can select the right package.

| Edition | Where the engine runs | Research scope |
| --- | --- | --- |
| ARGUS for Android — Connected | Termux on the same phone, or your ARGUS HTTPS server | Uses the capabilities and providers exposed by the connected backend. |
| ARGUS for Android — Standalone Preview | Inside the app, in a separate process and app-private workspace | On-device review and a smaller set of public lookups. ARM64 is the default build target. |

## Connected setup

1. Install Termux from its [official installation page](https://github.com/termux/termux-app#installation).
2. Open ARGUS and follow the first-run guide. It detects Termux where Android exposes package information and offers the official sources. The installer command pins the known release commit and verifies the installer digest.
3. Paste the command in Termux and wait for it to finish. Run `argus start`, then switch to ARGUS and let it check the loopback engine.
4. Continue as guest or use your backend account. When Termux is stopped, reopen it, run `argus start` and tap **Check again**.

**Settings → Open Termux setup guide** lets you review the steps again. If you already use an ARGUS server, enter its HTTPS URL instead. Public providers may require internet connectivity even when case data is local.

Connected APKs built with the release script pin the Termux installer to the same source commit as the app and verify its SHA-256 digest. The engine is installed separately from the APK. See [Termux installation and troubleshooting](TERMUX.md) for requirements, backup paths, and recovery commands. Android can suspend Termux or stop it due to battery settings and process limits. Verify case progress after reopening the app.

## Standalone Preview

See [build prerequisites, scoped operations and testing](ANDROID_STANDALONE.md). The historic v0.2.9-rc.1 standalone download was withdrawn. The public catalog comparison and Linux-host check are documented in [Capabilities](CAPABILITIES.md) and the [audit](NEXT_GENERATION_AUDIT.md). A debug signature or a passing host smoke test does not establish a successful ARM64 device install.
