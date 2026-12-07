# Changelog

All notable changes to ARGUS. Dates are ISO-8601.

## [Unreleased] — 2026-12-07

### Fixed — app-store attribution accuracy

* **Cross-store misattribution (critical).** `lookup_public_app` merged Google Play
  packages into Apple App Store records **by list position**, so e.g. *TikTok*
  received `com.instagram.airwave` and *Facebook* received `com.instagram.moonshot`.
  Cross-store identity is now only asserted when app name **and** developer
  corroborate (`_cross_store_score`), or when a curated human-verified mapping
  exists. Otherwise the Play package is left empty.
  (`backend/app/collectors/apps_osint.py`)
* **Unranked catalog search.** `search_play_catalog` returned arbitrary order and
  broke out of the scan early. It now ranks by match quality
  (`exact_package` → `exact_name` → `name_and_developer` → `name_prefix` →
  `developer_corroborated` → secondary/fuzzy) then by install count.
* **Irrelevant search noise.** Results are filtered with token-level relevance, so
  Apple's fuzzy hits such as *Canvas by Instructure* for `canva` are no longer
  reported. Third-party apps whose name merely contains the query are dropped below
  the reportable-confidence floor.
* **Unverified results presented as facts.** Records that could not be verified now
  carry `verified=False` and a reduced confidence (e.g. `0.35` for a live-search
  stub) with an explicit `confidence_basis`.

### Added — provenance and honest confidence

* Every app record now includes `store`, `match_type`, `verified`, `confidence`,
  `confidence_basis` and `provenance` (source URL + retrieval timestamp).
* `MIN_REPORTABLE_CONFIDENCE = 0.68` — lower-confidence matches are still browsable
  via the catalog endpoint but are not returned as investigation findings.
* `AppStoreCollector` derives entity/relationship confidence from the record instead
  of a fixed `0.80`, and warns when any result is unverified.
* App matrix rows (`build_app_matrix`) now expose `confidence`, `confidence_basis`
  and `verification`; the workspace renders *Unverified* / *Low confidence* badges.
* Live Play listings now also extract the public developer name from the listing
  JSON-LD, improving developer corroboration.

### Changed — endpoint resilience

* `/api/v1/apps/catalog`, `/api/v1/apps/important` and `/api/v1/apps/play-live` no
  longer raise on catalog/network failures. They return HTTP 200 with empty `items`
  and a `warnings` array, and `play-live` reports `unverified_count`.

### Added — documentation and tests

* `docs/ARCHITECTURE_AUDIT.md`, `docs/FEATURE_INVENTORY.md`,
  `docs/TECHNICAL_DEBT.md`, `docs/IMPLEMENTATION_ROADMAP.md`.
* `backend/tests/test_apps_attribution.py` — 9 regression tests covering attribution,
  corroboration, relevance filtering, ranking, confidence floors, endpoint 200s and
  app-matrix confidence propagation.

### Verification

* Backend: `pytest -q` → **66 passed**.
* Frontend: `npm test` → **12 passed**; `npm run build` → success.
