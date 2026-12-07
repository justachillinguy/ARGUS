# ARGUS Technical Debt

Concrete, file-level debt observed during the 2026-12-07 audit. Ordered by impact.
Items marked **fixed** were addressed in the app-store accuracy change.

## High impact

1. **App-matrix probability is a heuristic, not evidence-weighted** — `services/analysis.py`
   `build_app_matrix` assigns `0.94 / 0.92 / 0.88 / 0.72` from boolean flags
   (registered/breached) and then calls `probability_assessment`. This is a coarse
   prior, not a per-evidence calculation. It should aggregate the actual evidence
   count, source reliability and contradictions already stored per row.
   *Mitigation already present:* the row now also exposes `confidence`,
   `confidence_basis` and `verification`, and the UI labels unverified/low-confidence rows.

2. **Service-name aliasing can collide distinct apps** — `analysis._service_key`
   falls back to `if k in low: return canonical`, so `"notion" in "notion calendar"`
   maps *Notion Calendar* onto *Notion*. Substring aliasing should be token-boundary
   aware (the same fix applied to app search in `apps_osint._boundary_prefix`).

3. **`lookup_public_app` is uncached and fan-out heavy** — each call performs an
   iTunes search, a Play search, and up to four live listing fetches.
   `services/enrichment.py` can invoke it for up to 15 services per run
   (~90 outbound requests). Needs an in-process TTL cache keyed by
   `(term, limit)` and a shared per-host rate limiter.

4. **Request-path scraping** — `/api/v1/apps/play-live` performs live network
   fetches synchronously (up to ~7 listings). On slow networks this can approach
   gateway timeouts. Move live enrichment to the task queue and stream results.

## Medium impact

5. **Broad `except Exception` in apps endpoints** — added for 200-guarantees, but
   failures are currently silent. They should be logged with `logger.exception`
   and counted in a metric so outages are visible.

6. **No structured logging configuration** — `main.py` has no logger setup; audit
   trails live in the DB but runtime errors are not centrally captured.

7. **Direct `requests.post` bypasses the egress policy** — `collectors/crypto_osint.py`,
   `collectors/indicators_osint.py`, `collectors/threat_intel.py`,
   `collectors/social.py`, `services/analysis.py` call `requests.post` directly
   against fixed hosts. Hosts are constant today, but these calls skip the
   centralized timeout/size/redirect controls in `safe_http.py`. Add a guarded
   `safe_http_post`.

8. **Play listing parsing is regex-based** — `apps_osint.fetch_live_play_app`
   extracts `og:title`, `og:image`, `og:description`, `author` and `mailto:` from
   raw HTML. Google can change markup at any time. Add a recorded-fixture test
   against a real page snapshot and a graceful "unparsed" flag.

9. **`search_play_catalog` is O(n) per query** — a full 25k scan per call. Fine at
   current scale, but a precomputed token index would remove the linear cost.

10. **Frontend test coverage is thin** — two Vitest files (`Button`, `Evolution`).
    No tests for the workspace app-matrix rendering or the new confidence badges.

## Low impact

11. **Duplicate app registries** — curated `apps_catalog.IMPORTANT_APPS` and the
    25k `play_packages_catalog.json.gz` overlap partially (e.g. `com.spotify.music`
    exists only in the curated registry). Consider merging the curated overlay into
    the catalog at build time.
12. **Mixed language/comment density** — some services carry long inline comments
    while adjacent modules are terse; standardize.
13. **`docs/` drift** — `ARCHITECTURE.md` predates several 2.0 services; the new
    `ARCHITECTURE_AUDIT.md` should become the canonical current-state document.

## Fixed in this change

* **Cross-store package misattribution** (`apps_osint.lookup_public_app`): Apple
  results received Play packages by list index. Replaced with corroborated matching.
* **Unranked catalog search**: `search_play_catalog` broke early and returned
  arbitrary order. Replaced with match-quality + installs ranking.
* **No provenance/confidence on app results**: every record now carries
  `store`, `match_type`, `verified`, `confidence`, `confidence_basis`, `provenance`.
* **Silent unverified results**: unverified records are now `verified=False` with a
  reduced confidence and are excluded from findings below the 0.68 floor.
* **Apps endpoints could 500** on catalog/network failure: now return 200 with
  `warnings` and empty lists.
