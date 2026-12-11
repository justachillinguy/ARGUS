# ARGUS Android standalone workspace

Status: implementation in source. The host smoke test and frontend suite can verify the API and UI wiring, but are not an APK or a substitute for testing on Android. Do not list the downloadable v0.2.0 build as standalone. The default Connected APK builds without Chaquopy and requires a server. Select standalone explicitly; that build rejects missing dependencies rather than silently producing a connected APK.

## Runtime behavior

- Install the new APK on a compatible 64-bit Android 7.0+ device. **Local workspace** ships the Python runtime and FastAPI backend. On first launch the app starts the backend in its own process, waits for SQLite migrations and binds an allocated loopback-only port. No Termux, separate server, runtime download, shared storage, or Google account is required.
- Local accounts, guest conversion, manual cases, portable bundles and local data work without connectivity. Android stores them in private app files. The app can restart the backend after Android kills the process; it does not promise a permanently running background service.
- A per-process loopback capability is required even for unauthenticated auth endpoints, restricted to the exact API origin and never forwarded to redirects. Workspaces also use ordinary account/session authorization. The refresh credential in Android KeyStore is keyed by workspace rather than the ephemeral port.
- Local describes where the engine runs, not whether Android has internet access. Create a case and use **Create & run live** for cases with public lookups, or open **Investigation run** in an existing case. The lifecycle starts a persistent single worker automatically; a run is queued, processed, then completed, partially completed, failed or cancelled. A case with no run is **Created**, not pending.
- Every target type can run **On-device case review**. It records facts derived from the supplied target and counts saved evidence, entities, relationships and notes. Image cases can hash and inspect files uploaded to the signed-in local account. This is not a substitute for external collection.
- Choose **Run all supported steps** to include all available live steps for this target. **Review offline only** never makes public requests. Domain and URL cases query a fixed public DNS provider (A, AAAA, MX and TXT); only the hostname is sent. The Internet Archive is also checked for an existing public capture of that hostname’s homepage; ARGUS never opens or archives the target. Domain records can link public IPs on the graph. Public IP and ASN cases use RIPEstat routing data. Organization cases can query ROR for an exact registry name or GitHub Organizations for an explicit `github:org-slug` target. No hidden target changes or collector pivots are queued.
- One local run executes at a time (up to eight active/queued per device). Evidence and its checkpoint are committed together; if Android terminates the process, reopening the app resumes from the first unfinished step. The worker retries a temporary provider failure once. Cancelling never erases saved evidence; an in-flight lookup may finish, but no later stage starts. Android does not guarantee continuing after force-stop.
- The authenticated runtime endpoint `GET /api/v1/runtime/worker` reports worker/database readiness, supported live targets and counts scoped to the current account. A case's `GET/POST /api/v1/runtime/cases/{id}/job` reports or starts its run; `POST .../job/cancel` cancels it. These endpoints require both the local app key and an authenticated, owning workspace. The unrestricted server collector queue remains separate and is not exposed.
- Local accounts and cases remain available offline. Connected Server remains optional and does not migrate local data; use export/import. Previous Termux workspaces are not read automatically.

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

On Windows use the same tool versions and set `ARGUS_ANDROID_WHEELS` and `ARGUS_ANDROID_PYTHON` in PowerShell before running `scripts/build_android.ps1 -Standalone`. The build scripts stage distinct variant/ABI/signing names under `mobile/dist`. Both signing variants of the standalone package use `org.argus.osint.standalone`, separate from the Connected app. A same-key installation can upgrade its data in place; a differently signed APK cannot. Export data before changing signing keys. Sign release builds with the project's private release key; never put the keystore/password in the repo. GitHub Actions has separate source, Connected APK, ARM64 Standalone APK and Windows installer jobs. CI packages are previews unless production signing and native verification pass. None of the native builds depends on Vercel.

## Verification before release

1. Run `PYTHONPATH=backend python scripts/check_android_backend.py` in an isolated Linux/macOS host venv with backend dependencies installed; run `npm --prefix frontend test` and `npm --prefix frontend run build`.
2. Build and install on an Android device/emulator that has never run Termux or ARGUS. Disable Wi-Fi and mobile data, then cold-launch without entering a server URL. Confirm no startup or mixed-content error and that both guest and regular auth are available.
3. Create a synthetic case in Guest mode. Convert to an account, sign out, sign in, and confirm the case is present. Force-stop and cold-launch, and confirm session refresh and the same stored case. Test attached media and individual import/export. Check that disconnecting preserves the local session and cases. Public DNS and routing checks are unavailable offline. Verify that a local case review still saves evidence. On reconnect, use an authorized test domain, confirm scope and run the check; inspect the saved evidence, graph and export. Verify that repeating the same result does not duplicate evidence. General collection is not dispatched.
4. Test Connected Server separately against an isolated HTTPS backend. Switch back to Local Workspace and verify assets, session and case stayed local. Test APK upgrade using the same signing key.


## Public service breach history

Domain and URL runs include XposedOrNot's public catalog, sending only the hostname. The returned domain must match exactly; mismatched records and conflicts are marked partial. This is a historical service-level observation, not an email, mailbox or individual account exposure check. Provider errors are not negative matches. See https://xposedornot.com/api_doc.

## Standalone compatibility matrix

| Target type | Offline work | Optional live source |
| --- | --- | --- |
| Domain | Input structure and case review | Cloudflare DNS and observed public IP graph; Wayback homepage capture availability; public RDAP for registered .com/.net/.org domains |
| URL | Hostname, scheme and query/fragment presence; no navigation | Cloudflare DNS and Wayback homepage capture availability for hostname only; public RDAP for the registered .com/.net/.org domain |
| IP | IP family and routing scope classification | RIPEstat covering prefix and origin ASNs; public IP registry allocation metadata |
| ASN | Numeric range classification | RIPEstat registry holder and RIS observation |
| Organization | Provided target and case review | ROR unique exact name, or explicit GitHub organization or public repository via github:owner/repo |
| Image | Owned upload dimensions, format, size and SHA-256 | None; no image upload to external providers |
| File hash | Format and length checks | CIRCL known-file lookup for MD5 and SHA-1; no file upload or safety verdict |
| Certificate fingerprint | Format and length checks | None; no fingerprint transparency lookup in this build |
| Email | Supplied identifier format and case review | MX, SPF and DMARC for the domain; no mailbox or account check |
| Phone | Offline numbering-plan metadata | None; no subscriber or location lookup |
| GAIA-shaped ID | Supplied identifier format and case review | None; no account or identity lookup |
| Username, name | Supplied text and existing case material | None; no profile enumeration or identity correlation |
| Cryptocurrency | Supplied address shape and case review | Confirmed public totals for an explicit Bitcoin mainnet address only |

Standalone device verification requires an ARM64 Android device/API 24 or higher. Compare clean install and same-signing-key upgrade; test both guest and regular account, offline review, public lookups, restart during a run, cancellation, graph evidence and export/import. The connected APK does not contain the worker. Windows installation and startup are gated by the separate Windows workflow; running the Python backend source on Linux does not validate the Windows installer.

**Data sources** lists all entries in the server catalog (38 at this revision) and labels their actual Android status: Live, Limited scope, Offline, or Unavailable. An unavailable catalog entry is not added to the queue. A limited adapter is not equivalent to the full server implementation. Known-file data is attributed to [CIRCL hashlookup](https://www.circl.lu/services/hashlookup/). The Bitcoin lookup uses the [Esplora address API](https://github.com/Blockstream/esplora/blob/master/API.md#get-addressaddress); it never fetches individual transactions or follows counterparties.

Public domain RDAP lookup is limited to the registered .com, .net or .org domain and does not send paths or subdomain labels to the registry. Public IP RDAP uses [IANA's RDAP bootstrap directory](https://www.iana.org/assignments/rdap-ipv4/rdap-ipv4.xhtml), then calls a pinned RIR HTTPS endpoint. It never follows RDAP referral URLs and never saves contact cards. GitHub repository lookup reads a specific public repository's metadata through the official API, without reading code, commits or contributors.

The desktop **Intelligence Engine** and **Extraction & Decoding** case tab are also available on-device. Pasted and uploaded text can be previewed, extracted, stored and correlated in an owned case. Embedded ingestion is limited to 256 KiB per record; the app never fetches discovered URLs or sends cases to a model for this workflow. The generic desktop collector/agent runner is not exposed by the mobile runtime.

Two more public desktop collector equivalents ship inside Android:
- A live **Domain** or **URL** case also checks published Android App Links through Google's Digital Asset Links API. Only the HTTPS origin is sent, and only the declared Android package names are saved. ARGUS does not visit the target URL, use credential-sharing statements, or save fingerprints.
- For an exact public Apple listing, select **Organization**, enter `appstore:284910350` (replace the digits with the listing ID), then choose **Create & run live**. Only the numeric ID goes to Apple; the results are for the US storefront. This does not look up accounts or reverse-search publishers.
