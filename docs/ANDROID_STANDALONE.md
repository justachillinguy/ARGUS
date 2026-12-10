# ARGUS Android standalone workspace

Status: implementation in source. The host smoke test and frontend suite can verify the API and UI wiring, but are not an APK or a substitute for testing on Android. Do not list the downloadable v0.2.0 build as standalone.

## Runtime behavior

- Install the new APK on a compatible 64-bit Android 7.0+ device. **Local workspace** ships the Python runtime and FastAPI backend. On first launch the app starts the backend in its own process, waits for SQLite migrations and binds an allocated loopback-only port. No Termux, separate server, runtime download, shared storage, or Google account is required.
- Local accounts, guest conversion, manual cases, portable bundles and local data work without connectivity. Android stores them in private app files. The app can restart the backend after Android kills the process; it does not promise a permanently running background service.
- A per-process loopback capability is required even for unauthenticated auth endpoints, restricted to the exact API origin and never forwarded to redirects. Workspaces also use ordinary account/session authorization. The refresh credential in Android KeyStore is keyed by workspace rather than the ephemeral port.
- The standalone API allowlist excludes live collection, external search, remote integrations and execution. Map tiles and other online resources are not available offline. Connected Server remains optional and does not migrate local data; use export/import. Previous Termux workspaces are not read, modified or imported automatically.
- The unchanged release v0.2.0 still needs an external backend. Back up or export existing work before installing a differently signed APK, since uninstalling an app deletes its own data.

## Packaging

Use JDK 17, Android SDK platform 34 with build-tools, Node 22, and a build-machine CPython 3.13. Chaquopy 17.2 targets Android API 24+; the build defaults to `arm64-v8a`. For an x86-64 emulator, build using `ARGUS_ANDROID_ABIS=x86_64` on Linux or `-PargusAndroidAbis=x86_64` with Gradle. Check a device with `adb shell getprop ro.product.cpu.abilist`.

**Native wheels are a build input, not a phone setup step.** The exact versions are listed in [requirements-embedded.txt](../mobile/android/requirements-embedded.txt). Source/build or obtain reviewed Android wheels for native packages not available from Chaquopy/PyPI, in particular `pydantic-core`, `cryptography`, `cffi`, and `Pillow`; check the resolver for additional native dependencies. Match CPython 3.13 and the selected Android ABI, with minimum platform no newer than API 24. A Linux/manylinux or Termux-native package is not a substitute. Keep provenance and wheel hashes for release builds. The [Chaquopy wheel-building guide](https://github.com/chaquo/chaquopy/blob/master/server/pypi/README.md) documents compatible wheel builds; upstream Rust/OpenSSL and image-library build prerequisites still apply. The build rejects source downloads for app dependencies and does not silently use older versions.

On Linux/macOS, from the repository root:

```bash
export ANDROID_HOME=/absolute/path/to/android-sdk
export ARGUS_ANDROID_WHEELS=/absolute/path/to/trusted-wheelhouse
# Optional: export ARGUS_ANDROID_PYTHON=/absolute/path/to/python3.13
bash scripts/build_android.sh debug
```

On Windows use the same tool versions and set `ARGUS_ANDROID_WHEELS` and `ARGUS_ANDROID_PYTHON` in PowerShell before running `scripts/build_android.ps1`. The output of a successful debug build is `mobile/android/app/build/outputs/apk/debug/app-debug.apk`. Sign release builds with the project's private release key; never put the keystore/password in the repo. No GitHub Actions or Vercel is involved in packaging Android.

## Verification before release

1. Run `PYTHONPATH=backend python scripts/check_android_backend.py` in an isolated host venv with backend dependencies installed; run `npm --prefix frontend test` and `npm --prefix frontend run build`.
2. Build and install on an Android device/emulator that has never run Termux or ARGUS. Disable Wi-Fi and mobile data, then cold-launch without entering a server URL. Confirm no startup or mixed-content error and that both guest and regular auth are available.
3. Create a synthetic case in Guest mode. Convert to an account, sign out, sign in, and confirm the case is present. Force-stop and cold-launch, and confirm session refresh and the same stored case. Test attached media and individual import/export. Check that offline mode does not dispatch live collection.
4. Test Connected Server separately against an isolated HTTPS backend. Switch back to Local Workspace and verify assets, session and case stayed local. Test APK upgrade using the same signing key.
