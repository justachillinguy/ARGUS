# ARGUS next-generation audit

## Baseline and branch reconciliation

The development baseline is [fef234d8ed8fc3aa04338058779982895ef990c6](https://github.com/justachillinguy/ARGUS/commit/fef234d8ed8fc3aa04338058779982895ef990c6), the **v0.2.10-rc.1** tag. The GitHub default branch `main` was at `244662c630d4269e16a1ea4a22697fd026174229`. The current stable release is v0.2.0. The newest pre-release contains a debug-signed Connected APK and the carried-forward v0.2.0 Windows installer. v0.2.9-rc.1 points to `b4bb943f248a6f49d6545f68b6f594adedcbc441`. Its Standalone APK was withdrawn. Both releases remain historical reference points.

| Ref | Reconciliation |
| --- | --- |
| [#22](https://github.com/justachillinguy/ARGUS/pull/22), `fix/v022-packaged-runtime-verification` | Open with six branch-only commits. The candidate already has Windows installer CI and standalone case collection. Review the guarded Windows IPC change and hosted-web handling independently of the overlapping Android DNS/UI work. |
| [#23](https://github.com/justachillinguy/ARGUS/pull/23), `codex/standalone-case-runs` | Open against main. Its persistent worker and scoped collection are included in the selected tag. |
| [#24](https://github.com/justachillinguy/ARGUS/pull/24), [#25](https://github.com/justachillinguy/ARGUS/pull/25) | Merged into the standalone development lineage. Their heads are ancestors of the selected tag and absent from main. |
| `release/android-connected-guide`, `release/v0.2.10-rc.1` | Both point to the selected source. They add the Termux guide, native Termux detection, and the recent mobile and evidence fixes. |
| `release/windows-v0.2.9` | One branch-only workflow commit to enable Windows CI on that release branch. The candidate already carries the Windows workflow. |
| `codex/android-standalone-vercel-preview`, `codex/argus-v022-standalone`, `feat/multiplatform-guest-auth` | Packaging, desktop lifecycle, guest/session and earlier runtime work reached the selected lineage through main. |

## Baseline checks

| Check | Result and boundary |
| --- | --- |
| Backend | 248 pytest cases passed on Python 3.12 with local sockets enabled. |
| Frontend | 44 Vitest tests passed. TypeScript validation and the production Vite build passed. Local Node 24 was used. The declared CI version is Node 22. |
| Browser | Both existing Playwright journeys passed on desktop Chromium, including a 390 px emulated viewport. The full journey used an uploaded synthetic image and an isolated local database. |
| Standalone entry point | Fixture-backed loopback smoke passed on Linux, covering guest auth, evidence collection, graph and intel intake, restart, isolation, export and import. |
| Installer and release tooling | Six packaging tests, version consistency and shell syntax checks passed. |
| Native packaging | This Linux workspace has no Android SDK, adb target or Windows runner available locally. Historical CI and release notes are evidence about the historical artifacts. |

## Product areas

**Verified** means a relevant check ran against the baseline. **Partial** means a meaningful subset exists. **Provider-dependent** means configuration or public service behavior can affect collection. **Broken** identifies a reproducible or source-confirmed defect. **Unavailable** means the runtime lacks support. **Untested** identifies missing verification.

| Area and purpose | Implementation, dependencies and scope | Status, defects and test evidence | Acceptance |
| --- | --- | --- | --- |
| Home, sign-in and navigation | React/Vite shell, React Router and user-scoped dashboard endpoints. Shared web/native frontend. | Verified for guest, account conversion and login in browser. Dense navigation, dashboard scores read like probabilities and quick launch implicitly sets authorization. | Primary routes fit mobile, distinguish loading from empty data and require deliberate authorization for collection. |
| Case management | FastAPI/SQLAlchemy create, update, detection, additional targets, annotations, search, collections and portability. | Partial. Guest-to-account case preservation and case export verified. Dedicated duplication, archive and first-class templates are absent. | Keep old cases readable and owner-scoped. Make creation and recovery explicit, and independently exercise both export and import. |
| Server collection | Collector registry → planner → leased SQL tasks → runner → evidence. Desktop service, Termux, self-hosted web. | Partial. Queue and lease tests exist. Scheduler is tied to API background work and provider errors can be represented as warnings. | Keep queue state durable, distinguish scopes and source outcomes, and recover interrupted work without silently rerunning a completed collection. |
| Standalone case collection | One embedded worker, SQLite and allowlisted lookups. Chaquopy and native wheels needed for the APK. | Host-verified. 15 of 38 collector entries have some equivalent. Physical installation untested. | Retain checkpoints, isolation and opt-in network scope. Validate signer, upgrades and recovery on ARM64. |
| Evidence, interpretation and reports | Normalized evidence with source, timestamp, hash and status, linked to entities/edges. Resolution, contradiction, timeline and report services. | Partial. Correlation, graph, exposure and portability suites exist. Store labels advertise stale providers. Heuristic scores can be misread. Original provider payload, versioning and freshness are uneven. | Preserve source identity and dates, do not imply ownership, keep historical breach history distinct, label heuristic support and keep analyst decisions reversible. |
| Graph and map | React Flow; list view, filters, selected node detail, paths, cluster/layout options. Leaflet map with explicit geocoding. | Partial. Graph list browser flow and graph/map service tests exist. Persistent layout, large-data performance and touch interactions require further verification. No 3D research graph. | Show evidence on an edge, preserve relevant node position and provide a keyboard/touch-friendly alternative to the canvas. |
| Search and discovery | Local search and saved queries, Search Fabric execution history and configured providers, provider recommendations. | Partial and provider-dependent. External search consent is API-tested. Full-text evidence indexing and unified task navigation are incomplete. | Label external destinations, preserve citations, keep missing providers honest and avoid silent replacements. |
| AI and MCP | Optional backend-configured providers, structured prompt/approval routes, MCP stdio tools, CLI and browser. | Partial and provider-dependent. AI fixture tests exist. No native parity, remote consent policy or full end-to-end MCP verification. | Optional at runtime, scoped to owned evidence with explicit external transmission controls and clearly labeled hypotheses. |
| Connected Android onboarding | Capacitor client, native network bridge and Termux package detection. Branch guide uses health and auth readiness on loopback. | Partial. Existing guide is one page; it lacks a sequenced tutorial and a distinct API compatibility outcome. Browser component coverage and historical debug signing exist. | Accessible first-run guide, rediscoverable from Settings, release-pinned installer instructions and bounded connection/recovery states. |
| Windows lifecycle | Tauri, NSIS, PyInstaller engine, process key, loopback and shutdown handler. | Untested locally. Older stable installer in the latest tag is a different build. OS title includes a subtitle. In-app controls lack a Close button and local IPC can fall back without a process key. | Use ARGUS consistently as the window title, show a working X and validate startup, shutdown and data-preserving update on clean Windows. |
| PWA, CLI and installers | Vite service worker/web manifest, Python CLI, POSIX and PowerShell installers. | Partial. Packaging fixtures and Termux migration tests exist. Cross-platform upgrade, macOS and offline PWA journeys require dedicated verification. | Publish only platform claims supported by verification, bind local engines to loopback and keep databases on upgrades. |
| Security and privacy | Bearer auth, owned-case checks, scoped OAuth, media validation, safe HTTP and opt-in plugins. | Partial. Security, HTTP and guest isolation suites exist. Subprocess plug-ins are trusted code. Legacy personal research adapters and active testing require careful scope controls. | Keep default installation local, protect authentication and sensitive writes, disable unsupported execution and distinguish optional sources from local availability. |

## Collector inventory

The baseline registry exports exactly **38** collector IDs. Standalone reports **2 live, 11 limited, 2 offline-only and 23 unavailable**. The first column identifies the server entry. Web, PWA, Windows, CLI and Connected Android availability also depends on the backend, user scope and configuration. Registration alone establishes static support. The middle column records source families and relevant fixture coverage. Transport and upstream health remain provider-dependent unless explicitly exercised.

| Collector | Purpose, source/dependency and baseline evidence | Standalone |
| --- | --- | --- |
| `domain.dns` | Resolve public DNS records. DNS fixtures and Android job coverage. | Live, A/AAAA/MX/TXT |
| `domain.rdap` | Public registration status via RDAP. Android registry fixtures. | Limited, .com/.net/.org |
| `domain.ct` | Certificate Transparency names from crt.sh. Live status untested. | Unavailable |
| `domain.tls` | Peer certificate metadata via TLS. Safe HTTP transport coverage. | Unavailable |
| `web.metadata` | Page metadata via guarded HTTP. Transport fixtures. | Unavailable |
| `web.social` | Links published on public pages. Link is a candidate. Live status untested. | Unavailable |
| `web.footprint` | Public site footprint via guarded page fetch. Live status untested. | Unavailable |
| `web.url` | URL and historical metadata. Standalone archive fixtures. | Limited, host and archived homepage |
| `network.rdap` | IP registration and allocation; registry fixtures. | Limited, allocation metadata |
| `ip.geolocation` | Provider-reported network region. Map tests; approximation only. | Unavailable |
| `ip.internetdb` | Shodan InternetDB observations of public infrastructure. Source-dependent. | Unavailable |
| `ip.ports` | Active TCP probe. Separate server opt-in; disabled by default. | Unavailable |
| `network.asn` | RIPEstat routing and ASN metadata. Android fixtures. | Limited, holder and visibility |
| `threat.intel` | Public IOC/provider labels; some provider features use keys. Live status untested. | Unavailable |
| `threat.hash` | Hash metadata from public or configured known-file catalogs. Android fixtures. | Limited, CIRCL MD5/SHA-1 |
| `cert.ct` | Certificate fingerprint lookup. Public transparency feed, live status untested. | Unavailable |
| `threat.vuln_intel` | Published CISA/NVD advisories; optional NVD quota key. | Unavailable |
| `email.dns` | DNS authentication data for domain. Scoped Android job fixtures. | Live, domain only |
| `email.breaches` | Account-level exposure integration. Source-dependent and subject to owner authorization. Separate from service history. | Unavailable |
| `email.platforms` | Public signals from configured sources. Attribution unsupported without evidence. | Unavailable |
| `breach.universal` | Exact service-domain history via XposedOrNot. Positive, empty, conflicting and partial-response parser fixtures. Stale source metadata names Hudson Rock. | Limited, exact domain |
| `username.platforms` | Public handle candidate discovery; reusable handles require separate corroboration. | Unavailable |
| `username.connections` | Candidate links from public records; live status untested. | Unavailable |
| `social.deep_extract` | Permitted public content parsing, covered by extractor fixtures. Provider access varies. | Unavailable |
| `github.deep` | Public GitHub metadata. Provider limits apply. | Limited, explicit organization/repository |
| `apps.google_ecosystem` | Public Google listing signals. Public response behavior varies. | Unavailable |
| `google.gaia` | Owner-scope guidance. No verified arbitrary identifier mapping. | Unavailable |
| `google.assetlinks` | Published HTTPS Android App Links. Android listing fixtures. | Limited, published App Links |
| `google.drive` | Public resource metadata. Access requirements apply. | Unavailable |
| `dorks.osint_search` | Existing query discovery UI and bounded templates. Template/API fixtures. | Unavailable |
| `web.mentions` | Public web index references. Provider behavior varies. | Unavailable |
| `social.search` | Public index candidates. Provider behavior varies. | Unavailable |
| `name.identity` | Name candidates requiring explicit corroboration. Source-dependent and unverified in live use. | Unavailable |
| `org.public_profile` | Public registry and explicit GitHub organization data. Exact-name tests. | Limited, exact ROR or explicit GitHub |
| `phone.intel` | Numbering-plan metadata from phonenumbers. Scope fixture coverage. | Offline |
| `crypto.blockchain` | Public chain observations. Android provider fixtures. | Limited, confirmed Bitcoin totals |
| `apps.store` | Public listing metadata through official store surfaces. Attribution and exact-listing fixtures. | Limited, exact US App Store ID |
| `image.metadata` | Owned image properties and cryptographic hashing via Pillow. Verified by browser and backend fixtures. | Offline |

Collector acceptance requires declared destinations and dependencies, a known and bounded result parser, provenance on saved observations, explicit no-result and error outcomes, and regression fixtures that reject unsupported associations. Provider health needs a real probe or timestamped observation. Native parity requires exercising the packaged runtime.
