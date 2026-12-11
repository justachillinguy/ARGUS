# ARGUS on Windows

Download the Windows x64 setup from [the Windows v0.2.0 release](https://github.com/justachillinguy/ARGUS/releases/tag/v0.2.0) if you want the existing published installer. The v0.2.10-rc.1 release carries that same installer. The current source's refreshed interface and in-app **X** require a new build.

1. Download the installer and the SHA-256 manifest from the same release.
2. Compare `Get-FileHash -Algorithm SHA256 <installer>` to the artifact's line in the manifest.
3. Install and open **ARGUS**. The packaged app starts the bundled backend on a private loopback port. You can continue as a guest or use a local account.

The older installer is unsigned. An Authenticode status and checksum establish different properties. Review [release verification](RELEASE.md) for how the build records each.

## Build and diagnose

Use the Windows workflow's Python 3.11, Node 22, Rust and MSVC toolchain and the locked requirements. Run `scripts/build_windows.ps1` from the repository. CI's `scripts/test_windows_installer.ps1` checks installation, a loopback-only limited API and backend cleanup on a Windows runner.

Use the native close button, **Alt+F4**, or the **X** in the current workspace toolbar to close ARGUS. The app closes its managed engine on exit. Local files and logs are under `%APPDATA%\org.argus.osint.desktop`. Back up that data alongside your investigation export before changing builds. Preserve the directory if you intend to reinstall.
