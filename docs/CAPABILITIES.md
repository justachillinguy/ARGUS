# Platform capabilities

ARGUS separates installed support, configuration, engine readiness and provider health. Check **Settings** for the engine connection and **Data sources** for supported inputs and recorded collection attempts. A registration or configuration flag does not report upstream health.

| Task | Web/PWA with backend | Windows bundled engine | Android Connected | Android Standalone Preview | CLI / MCP |
| --- | --- | --- | --- | --- | --- |
| Guest/account and saved cases | Yes | Shared UI and local storage | On selected backend | Local app-private workspace | Local operator commands or tools |
| Public collectors | Server catalog | Server catalog | Depends on connected backend | Scoped steps only | Selected backend operations |
| On-device case review worker | — | — | — | SQLite queue and explicit public scope | — |
| Sources, evidence, graph and reports | Shared UI | Shared UI | Responsive shared UI | Shared UI, with embedded scope | Selected inspection/report operations |
| Portable case bundles | JSON with supported attachments | Same | Same | Same | Check the individual tool |
| Optional AI assistance | Configured backend | Configured backend | Configured backend | Remote endpoint unavailable | Local MCP prompt workflow and selected CLI commands |
| Install/runtime verification | Linux/Chromium | See Windows release notes and CI | APK and device checks tracked separately | Linux-host smoke, device checks separate | Linux source tests, workflow coverage varies |

The server registry contains **38** built-in entries at the audited baseline. The embedded worker declares **2 public lookup equivalents, 11 limited equivalents, 2 offline-only equivalents and 23 unavailable entries**. See [the per-collector audit](NEXT_GENERATION_AUDIT.md#collector-inventory).

The authenticated `GET /api/v1/runtime/capabilities` response uses schema version 1. It reports the active engine, platform support, dependencies, configuration and source health where applicable. `GET /api/health` identifies ARGUS and supplies the API contract version. A successful health response covers the engine connection. Source status and case-specific steps are separate.

A catalog incident is a third-party historical report about the exact service domain. Account exposure requires verified permission from the account owner. The automated email exposure adapter is unavailable pending that owner-verification flow. Historical evidence in existing cases remains accessible to their owners. Confidence labels describe heuristic support for a specific interpretation. Independent corroboration requires examining how the sources obtained their observations.
