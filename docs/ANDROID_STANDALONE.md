# ARGUS Android standalone workspace

Status: implementation in source. The host smoke test and frontend suite can verify the API and UI wiring, but are not an APK or a substitute for testing on Android. Do not list the downloadable v0.2.0 build as standalone. The default Connected APK builds without Chaquopy and requires a server. Select standalone explicitly; that build rejects missing dependencies rather than silently producing a connected APK.

## Runtime behavior

- Install the new APK on a compatible 64-bit Android 7.0+ device. **Local workspace** ships the Python runtime and FastAPI backend. On first launch the app starts the backend in its own process, waits for SQLite migrations and binds an allocated loopback-only port. No Termux, separate server, runtime download, shared storage, or Google account is required.
- Local accounts, guest conversion, manual cases, portable bundles and local data work without connectivity. Android stores them in private app files. The app can restart the backend after Android kills the process; it does not promise a permanently running background service.
- A per-process loopback capability is required even for unauthenticated auth endpoints, restricted to the exact API origin and never forwarded to redirects. Workspaces also use ordinary account/session authorization. The refresh credential in Android KeyStore is keyed by workspace rather than the ephemeral port.
- Local describes where the engine runs, not whether Android has internet access. Every target type can run **On-device case review**. It records facts derived from the supplied target and counts saved evidence, entities, relationships and notes. Image cases can hash and inspect files uploaded to the signed-in local account. An offline review is saved as evidence but does not mark a live collection complete.
- Live standalone checks are opt-in. Domain and URL cases can query a fixed public DNS provider (A, AAAA, MX and TXT); only the hostname is sent, never the URL path or query. Domain checks can link observed public IP addresses on the graph. Public IP and ASN cases can query RIPEstat for a covering prefix and origin ASNs, or ASN holder and observed origin announcements. ARGUS does not connect to the target, scan hosts, run other external collectors or start agents.
- Repeating the same observation does not duplicate evidence. DNS partial responses are stored as partial; failed refreshes do not erase earlier findings. Local accounts and cases remain available offline. Connected Server remains optional and does not migrate local data; use export/import. Previous Termux workspaces are not read automatically.
- The authenticated registry at `GET /api/v1/runtime/capabilities` advertises `case_review`, `domain_case_run`, `url_case_dns` and `public_routing` separately. Cases invoke `POST /api/v1/runtime/cases/{id}/review`, `.../cases/{id}/routing`, or the existing `.../domain-cases/{id}/run` and `.../url-cases/{id}/run`. Provider actions require explicit confirmation. Both the local app key and session authorization are required for all actions. The general-purpose runner remains unavailable.
- The unchanged release v0.2.0 still needs an external backend. Back up or export existing work before installing a differently signed APK, since uninstalling an app deletes its own data.

## Packaging

Use JDK 17, Android SDK platform 34 with build-tools, Node 22, and a build-machine CPython 3.13. Chaquopy 17.2 targets Android API 24+; the build defaults to `arm64-v8a`. For an x86-64 emulator, build using `ARGUS_ANDROID_ABIS=x86_64` on Linux or `-PargusAndroidStandalone=true -PargusAndroidAbis=x86_64` with Gradle. Check a device with `adb shell getprop ro.product.cpu.abilist`.

**Native wheels are a build input, not a phone setup step.** The exact versions are listed in [requirements-embedded.txt](../mobile/android/requirements-embedded.txt). The included wheel builder cross-compiles Pydantic Core, cryptography, CFFI and Pillow for CPython 3.13 on Android ARM64, checking SHA-256 for each downloaded source archive and the Chaquopy target. Pillow in this wheelhouse enables JPEG/PNG, not optional WebP, TIFF, JPEG 2000, or AVIF codecs. The Android connected variant does not use this wheelhouse.

For a new ARM64 wheelhouse, run on Linux x86-64 (or WSL build host) with `uv`, a host C toolchain, Rust with `aarch64-linux-android` target installed, and the official NDK r27c:

```bash
export ANDROID_NDK_HOME=/absolute/path/to/android-ndk-r27c
bash scripts/build_android_wheels.sh android-wheelhouse
(cd android-wheelhouse && sha256sum -c SHA256SUMS.txt)
```

To target an x86-64 Android emulator, supply a separately built wheelhouse for that ABI. The ARM64 wheels cannot be retagged or substituted with Linux or Termux wheels.

On Linux/macOS, from the repository root:

```bash
export ANDROID_HOME=/absolute/path/to/android-sdk
export ARGUS_ANDROID_WHEELS=/absolute/path/to/trusted-wheelhouse
# Optional: export ARGUS_ANDROID_PYTHON=/absolute/path/to/python3.13
bash scripts/build_android.sh debug standalone
```

On Windows use the same tool versions and set `ARGUS_ANDROID_WHEELS` and `ARGUS_ANDROID_PYTHON` in PowerShell before running `scripts/build_android.ps1 -Standalone`. The build scripts stage distinct variant/ABI/signing names under `mobile/dist`. Both signing variants of the standalone package use `org.argus.osint.standalone`, separate from the Connected app. A same-key installation can upgrade its data in place; a differently signed APK cannot. Export data before changing signing keys. Sign release builds with the project's private release key; never put the keystore/password in the repo. GitHub Actions verifies source and the Connected build. Packaging and validating the ARM64 standalone release remains a separate native build gate, independent of Vercel.

## Verification before release

1. Run `PYTHONPATH=backend python scripts/check_android_backend.py` in an isolated Linux/macOS host venv with backend dependencies installed; run `npm --prefix frontend test` and `npm --prefix frontend run build`.
2. Build and install on an Android device/emulator that has never run Termux or ARGUS. Disable Wi-Fi and mobile data, then cold-launch without entering a server URL. Confirm no startup or mixed-content error and that both guest and regular auth are available.
3. Create a synthetic case in Guest mode. Convert to an account, sign out, sign in, and confirm the case is present. Force-stop and cold-launch, and confirm session refresh and the same stored case. Test attached media and individual import/export. Check that disconnecting preserves the local session and cases. Public DNS and routing checks are unavailable offline. Verify that a local case review still saves evidence. On reconnect, use an authorized test domain, confirm scope and run the check; inspect the saved evidence, graph and export. Verify that repeating the same result does not duplicate evidence. General collection is not dispatched.
4. Test Connected Server separately against an isolated HTTPS backend. Switch back to Local Workspace and verify assets, session and case stayed local. Test APK upgrade using the same signing key.
