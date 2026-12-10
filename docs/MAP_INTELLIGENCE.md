# ARGUS Map Intelligence

ARGUS Map Intelligence (`backend/app/services/map_intelligence.py`, `frontend/src/pages/MapPage.tsx`, `frontend/src/components/ArgusWorldMap.tsx`) unifies geospatial evidence across an investigation into an evidence-first operational map workspace without requiring paid API keys, commercial map subscriptions, or mandatory external AI services.

## Geographic Evidence Sources

Observations are extracted from existing immutable `Evidence`, `Entity`, `IntelligenceRecord` / `ExtractedAttribute`, and geolocation `Hypothesis` records:

| Category | Source modules / records | Precision & role | Notes & limitations |
|---|---|---|---|
| Direct sensor / media | `image.metadata` (EXIF GPS, DJI XMP GPS, XMP/IPTC city/country) | `exact_coordinates` / `city` (`observed_physical`) | Direct coordinates when present; stripped EXIF never invents coordinates. |
| Network / IP intelligence | `ip.geolocation`, `network.rdap` | `city`/`region` (`network_approx`) or `country` (`infrastructure_hosting`) | Capped precision weight; never treated as physical tracking of an individual. |
| Organization & TLS | `org.public_profile`, `domain.tls`, `domain.rdap` | `address`/`city`/`country` (`registered_organization`) | Validated business/certificate records carry higher reliability than approximate IP or social claims. |
| Social & public claims | `github.deep`, `username.platforms`, `social.deep_extract`, `intelligence.ingest` | `city`/`region`/`country` (`public_claim`) | Self-declared profile strings are treated as third-party/public claims. |
| Image2Location hypotheses | `Hypothesis` (`hypothesis_type="geolocation"`) | `city` / `exact_coordinates` (`inferred_hypothesis`) | Explicitly labeled inferred, weighted below directly observed records. |
| Telecommunications context | `phone.intel`, `numbering_region` entities | Separated (`telecom_context`) | **Never plotted as a map marker** and never counted toward physical presence corroboration. |

## Heuristic Geographic Evidence Support Score (0–100)

> **Important:** This is an analytical **heuristic evidence-support score**, not a statistically calibrated probability.

Each observation receives a weighted contribution:

```text
evidence_weight = source_reliability × precision_weight × verification_weight × entity_link_weight × temporal_weight
```

1. **Duplicate & same-provider collapse:** Observations are grouped by `source_independence_group` (e.g., distinct social platforms, registry authorities, EXIF hashes, or search/GeoIP providers) within the same entity scope and compatible timeframe. Within each independent group, only the strongest `evidence_weight` contributes—so 50 duplicated results from one provider produce the exact same support as 1 result.
2. **Diminishing-returns aggregation:** Independent group weights aggregate via bounded Noisy-OR saturation (`1 - ∏(1 - α · w_i)`), scaled to `0–100`.
3. **Contradiction penalty:** Conflicting observations for the **same entity** and **compatible timeframe** pointing elsewhere (> 100 km apart or different city/country) reduce the affected area's score via an explicit contradiction penalty while preserving the conflicting location on the map.
4. **Temporal separation:** Historical observations (> 365 days old or `stale`/`superseded`/`is_historical`) are tracked in `timeline.shifts`, remain distinguishable from recent signals, and do not falsely penalize current observations as contemporaneous contradictions.
5. **Entity isolation:** Unrelated entities are never merged into one inflated score.

Configurable thresholds (`GeoScoringConfig`):
- `0–29`: **Weak**
- `30–59`: **Moderate**
- `60–79`: **Strong**
- `80–100`: **Very strong**

## Map Provider, Boundaries, and Geocoding Limitations

- **Tiles:** Configurable via `MAP_TILE_URL`, `MAP_TILE_ATTRIBUTION`, and `MAP_TILE_MAX_ZOOM` (default: standard OpenStreetMap tiles `https://tile.openstreetmap.org/{z}/{x}/{y}.png` with `© OpenStreetMap contributors` attribution). Public OSM tiles are not bulk-downloaded and do not guarantee commercial-scale/offline availability.
- **Offline resilience:** Bundled simplified Natural Earth 110m GeoJSON country boundaries (`frontend/src/data/worldCountries.json`, Public Domain) render over ARGUS's dark canvas even when external tile servers are unreachable.
- **Geocoding:** Unresolved place names do **not** receive invented coordinates and remain listed under **Unmapped Findings**. Explicit analyst-triggered geocoding (`POST /api/v1/investigations/{id}/map/geocode`) uses a switchable provider (`GEOCODING_PROVIDER=nominatim`), enforces ≥ 1.05s rate-limiting, bounds lookups to ≤ 5–10 per request, and caches responses in `ProviderCache`.

## API Endpoints

All endpoints require Bearer JWT authentication and enforce `owned_investigation` ownership checks (returning `404` for non-owners):

- `GET /api/v1/investigations/{investigation_id}/map` — Returns summary metrics, ranked areas, precision/admin-aware country/region/city clusters, heatmap points, normalized observations, unmapped findings, separate telecom context, temporal timeline/shifts, deterministic `GEOGRAPHIC INTELLIGENCE SUMMARY`, and map config. Supports query filters: `min_score`, `confidence_level`, `source_module`, `entity_id`, `precision_level`, `verification`, `location_role`, `time_from`, `time_to`.
- `POST /api/v1/investigations/{investigation_id}/map/geocode` — Analyst-triggered, rate-limited, cached geocoding (`max_lookups` 1–10) for unmapped place names.
- `POST /api/v1/investigations/{investigation_id}/map/summary` — Optional AI-assisted briefing over deterministic map facts via the configured LLM provider (never alters deterministic scores or invents coordinates).
