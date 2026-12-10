"""ARGUS Map Intelligence: unified geospatial evidence extraction, corroboration, and clustering.

Extracts geographic observations from existing ARGUS entities, evidence records,
intelligence attributes, and Image2Location hypotheses while keeping original evidence
immutable and preserving full source provenance.

Scoring uses a transparent, bounded, heuristic Geographic Evidence Support Score (0-100)
grouped by independent source families and compatible entity/timeframe scopes. It is
explicitly an analytical support heuristic, not a statistically calibrated probability.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
import hashlib
import json
import math
import re
import time
from typing import Any
from urllib.parse import quote, urlsplit
from sqlalchemy.orm import Session

from app.collectors.safe_http import SafeFetchError, safe_http_get
from app.core.config import settings
from app.models import (
    Contradiction, Entity, Evidence, ExtractedAttribute, Hypothesis,
    IntelligenceRecord, Investigation, ProviderCache, Relationship,
)
from app.services.analysis import _call_configured_llm

NOMINATIM_HEADERS = {"User-Agent": "ARGUS-OSINT-Research/2.0 (local-analyst)", "Accept": "application/json"}
_LAST_NOMINATIM_CALL_TS = 0.0
COORD_PAIR_RE = re.compile(r"^\s*([-+]?\d{1,2}(?:\.\d+)?)\s*,\s*([-+]?\d{1,3}(?:\.\d+)?)\s*$")
BAD_LOCATION_STRINGS = {
    "", "n/a", "na", "none", "null", "unknown", "worldwide", "earth", "global",
    "anywhere", "remote", "internet", "cyberspace", "localhost", "private", "unspecified",
}

PRECISION_WEIGHTS: dict[str, float] = {
    "exact_coordinates": 1.00,
    "address": 0.95,
    "neighborhood": 0.85,
    "city": 0.78,
    "region": 0.58,
    "country": 0.38,
    "unresolved": 0.25,
}

VERIFICATION_WEIGHTS: dict[str, float] = {
    "verified_record": 1.00,
    "directly_observed": 0.95,
    "third_party_reported": 0.75,
    "inferred": 0.50,
    "unverified": 0.40,
}

LOCATION_ROLE_LABELS: dict[str, str] = {
    "observed_physical": "Directly observed physical location",
    "registered_organization": "Registered organization / business address",
    "infrastructure_hosting": "Infrastructure / hosting / registry allocation",
    "public_claim": "Public profile / social claim",
    "network_approx": "Approximate network / IP geolocation",
    "inferred_hypothesis": "Inferred geospatial hypothesis",
}


@dataclass(frozen=True)
class GeoScoringConfig:
    """Configurable weights and confidence band thresholds for geographic corroboration."""

    weak_max: int = 29
    moderate_max: int = 59
    strong_max: int = 79
    noisy_or_alpha: float = 0.74
    network_approx_precision_cap: float = 0.42
    contradiction_distance_km: float = 100.0
    max_contradiction_penalty: float = 48.0
    temporal_compatibility_days: int = 365
    historical_age_days: int = 365
    precision_weights: dict[str, float] = field(default_factory=lambda: dict(PRECISION_WEIGHTS))
    verification_weights: dict[str, float] = field(default_factory=lambda: dict(VERIFICATION_WEIGHTS))

    def classify_score(self, score: int) -> tuple[str, str]:
        if score <= self.weak_max:
            return "weak", f"Weak ({score}/100)"
        if score <= self.moderate_max:
            return "moderate", f"Moderate ({score}/100)"
        if score <= self.strong_max:
            return "strong", f"Strong ({score}/100)"
        return "very_strong", f"Very strong ({score}/100)"


DEFAULT_GEO_SCORING_CONFIG = GeoScoringConfig()


def _safe_json(raw: str | None) -> dict[str, Any]:
    try:
        parsed = json.loads(raw or "{}")
        return parsed if isinstance(parsed, dict) else {}
    except json.JSONDecodeError:
        return {}


def _safe_list(raw: str | None) -> list[Any]:
    try:
        parsed = json.loads(raw or "[]")
        return parsed if isinstance(parsed, list) else []
    except json.JSONDecodeError:
        return []


def _parse_dt(raw: Any) -> datetime | None:
    if isinstance(raw, datetime):
        return raw if raw.tzinfo else raw.replace(tzinfo=timezone.utc)
    if not isinstance(raw, str) or not raw.strip():
        return None
    text = raw.strip().replace("Z", "+00:00")
    # Handle EXIF timestamp format "YYYY:MM:DD HH:MM:SS"
    if re.match(r"^\d{4}:\d{2}:\d{2}\s+\d{2}:\d{2}:\d{2}", text):
        text = text[:10].replace(":", "-") + "T" + text[11:]
    try:
        dt = datetime.fromisoformat(text)
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _valid_coords(lat: Any, lon: Any) -> tuple[float, float] | None:
    try:
        lat_f = float(lat)
        lon_f = float(lon)
    except (TypeError, ValueError):
        return None
    if not (math.isfinite(lat_f) and math.isfinite(lon_f)):
        return None
    if not (-90.0 <= lat_f <= 90.0 and -180.0 <= lon_f <= 180.0):
        return None
    # Reject null-island (0, 0) placeholder coordinates unless explicitly tagged.
    if abs(lat_f) < 1e-6 and abs(lon_f) < 1e-6:
        return None
    return round(lat_f, 6), round(lon_f, 6)


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(min(1.0, math.sqrt(a)))


def _norm_token(value: str | None) -> str:
    cleaned = re.sub(r"\s+", " ", (value or "").strip()).lower()
    cleaned = re.sub(r"^[,;.\-\s]+|[,;.\-\s]+$", "", cleaned)
    return cleaned


def _parse_place_components(
    raw_place: str,
    *,
    city: str = "",
    region: str = "",
    country: str = "",
) -> tuple[str, str, str]:
    c_city = city.strip()
    c_region = region.strip()
    c_country = country.strip()
    if raw_place and not (c_city or c_region or c_country):
        parts = [p.strip() for p in raw_place.split(",") if p.strip()]
        if len(parts) >= 3:
            c_city, c_region, c_country = parts[0], parts[1], parts[-1]
        elif len(parts) == 2:
            c_city, c_country = parts[0], parts[1]
        elif len(parts) == 1:
            c_city = parts[0]
    return c_city, c_region, c_country


def _url_host(url: str) -> str:
    try:
        return (urlsplit(url).hostname or "").lower().removeprefix("www.")
    except ValueError:
        return ""


def _cached_geocode_lookup(db: Session, place_query: str) -> dict[str, Any] | None:
    norm = _norm_token(place_query)
    if not norm or norm in BAD_LOCATION_STRINGS:
        return None
    cache_key = "geo:" + hashlib.sha256(norm.encode("utf-8")).hexdigest()
    now = datetime.now(timezone.utc)
    row = db.query(ProviderCache).filter_by(cache_key=cache_key).first()
    if not row:
        return None
    expires = _parse_dt(row.expires_at)
    if expires and expires < now:
        return None
    data = _safe_json(row.response_json)
    coords = _valid_coords(data.get("lat"), data.get("lon"))
    if not coords:
        return None
    return {**data, "lat": coords[0], "lon": coords[1]}


def geocode_place_with_cache(
    db: Session,
    place_query: str,
    *,
    provider: str | None = None,
) -> dict[str, Any] | None:
    """Rate-limited, cached geocoding via switchable provider (Nominatim default)."""
    global _LAST_NOMINATIM_CALL_TS
    cleaned = re.sub(r"\s+", " ", (place_query or "").strip())
    norm = _norm_token(cleaned)
    if len(norm) < 2 or norm in BAD_LOCATION_STRINGS or COORD_PAIR_RE.fullmatch(cleaned):
        return None

    cached = _cached_geocode_lookup(db, cleaned)
    if cached:
        return {**cached, "cache_hit": True}

    active_provider = (provider or settings.geocoding_provider or "nominatim").strip().lower()
    if active_provider != "nominatim":
        return None

    # Enforce strict >= 1.0s Nominatim rate limit
    elapsed = time.monotonic() - _LAST_NOMINATIM_CALL_TS
    if elapsed < 1.05:
        time.sleep(1.05 - elapsed)

    base = settings.nominatim_base_url.rstrip("/")
    url = f"{base}/search?format=jsonv2&q={quote(cleaned)}&addressdetails=1&limit=1"
    now = datetime.now(timezone.utc)
    payload_out: dict[str, Any] | None = None
    ttl_days = 1

    try:
        _LAST_NOMINATIM_CALL_TS = time.monotonic()
        status, _, body = safe_http_get(url, NOMINATIM_HEADERS, max_redirects=1)
        if status == 200:
            rows = json.loads(body.decode("utf-8", errors="replace"))
            if isinstance(rows, list) and rows:
                hit = rows[0]
                coords = _valid_coords(hit.get("lat"), hit.get("lon"))
                if coords:
                    addr = hit.get("address") or {}
                    payload_out = {
                        "lat": coords[0],
                        "lon": coords[1],
                        "display_name": str(hit.get("display_name") or cleaned)[:240],
                        "country": str(addr.get("country") or ""),
                        "country_code": str(addr.get("country_code") or "").upper(),
                        "region": str(addr.get("state") or addr.get("region") or addr.get("county") or ""),
                        "city": str(addr.get("city") or addr.get("town") or addr.get("village") or addr.get("municipality") or ""),
                        "provider": "nominatim",
                    }
                    ttl_days = 30
    except (SafeFetchError, json.JSONDecodeError, ValueError):
        payload_out = None

    cache_key = "geo:" + hashlib.sha256(norm.encode("utf-8")).hexdigest()
    existing = db.query(ProviderCache).filter_by(cache_key=cache_key).first()
    serialized = json.dumps(payload_out or {"not_found": True}, ensure_ascii=False)
    exp = now + timedelta(days=ttl_days)
    if existing:
        existing.response_json = serialized
        existing.fetched_at = now
        existing.expires_at = exp
    else:
        db.add(ProviderCache(
            cache_key=cache_key,
            module_id="geo.nominatim",
            target_value=cleaned[:500],
            response_json=serialized,
            fetched_at=now,
            expires_at=exp,
        ))
    db.commit()
    return {**payload_out, "cache_hit": False} if payload_out else None


def geocode_unresolved_investigation_locations(
    db: Session,
    investigation: Investigation,
    *,
    max_lookups: int = 5,
    provider: str | None = None,
) -> dict[str, Any]:
    """Explicit analyst-triggered bounded geocoding for unmapped place names."""
    bounded = max(1, min(int(max_lookups), 10))
    snapshot = build_investigation_map_intelligence(db, investigation)
    candidates: list[str] = []
    seen_q: set[str] = set()
    for item in snapshot["unmapped_findings"]:
        q = item.get("location_description") or ""
        norm = _norm_token(q)
        if norm and norm not in seen_q and norm not in BAD_LOCATION_STRINGS and not COORD_PAIR_RE.fullmatch(q):
            seen_q.add(norm)
            candidates.append(q)
        if len(candidates) >= bounded:
            break

    resolved: list[dict[str, Any]] = []
    unresolved: list[str] = []
    for place in candidates:
        hit = geocode_place_with_cache(db, place, provider=provider)
        if hit:
            resolved.append({"query": place, **hit})
        else:
            unresolved.append(place)

    return {
        "investigation_id": investigation.id,
        "provider": (provider or settings.geocoding_provider or "nominatim"),
        "attempted": len(candidates),
        "resolved_count": len(resolved),
        "resolved": resolved,
        "unresolved": unresolved,
        "map": build_investigation_map_intelligence(db, investigation),
    }


def _compute_observation_weight(
    obs: dict[str, Any],
    config: GeoScoringConfig,
) -> dict[str, Any]:
    reliability = max(0.1, min(1.0, float(obs.get("source_reliability") or 0.7)))
    precision_level = str(obs.get("precision_level") or "unresolved")
    precision_w = config.precision_weights.get(precision_level, 0.25)
    if obs.get("location_role") == "network_approx":
        precision_w = min(precision_w, config.network_approx_precision_cap)

    verification_status = str(obs.get("verification_status") or "unverified")
    verification_w = config.verification_weights.get(verification_status, 0.40)

    link_strength = str(obs.get("entity_link_strength") or "direct")
    entity_link_w = 1.0 if link_strength == "direct" else (0.82 if link_strength == "secondary" else 0.70)

    freshness = str(obs.get("freshness_status") or "fresh").lower()
    is_hist = bool(obs.get("is_historical"))
    if freshness == "expired":
        temporal_w = 0.50
    elif is_hist or freshness in {"stale", "superseded"}:
        temporal_w = 0.65
    elif freshness == "aging":
        temporal_w = 0.85
    else:
        temporal_w = 1.00

    weight = round(reliability * precision_w * verification_w * entity_link_w * temporal_w, 4)
    return {
        "source_reliability": round(reliability, 3),
        "precision_weight": round(precision_w, 3),
        "verification_weight": round(verification_w, 3),
        "entity_link_weight": round(entity_link_w, 3),
        "temporal_weight": round(temporal_w, 3),
        "evidence_weight": weight,
    }


def _is_historical_timestamp(obs_dt: datetime | None, reference_now: datetime, config: GeoScoringConfig) -> bool:
    if not obs_dt:
        return False
    return (reference_now - obs_dt) > timedelta(days=config.historical_age_days)


def _derive_independence_group(
    *,
    explicit_group: str | None,
    module_id: str,
    source_name: str,
    source_url: str,
    data: dict[str, Any],
) -> str:
    if explicit_group and str(explicit_group).strip():
        return str(explicit_group).strip().lower()
    for key in ("source_independence_group", "syndicated_from", "canonical_source", "origin_source"):
        val = data.get(key)
        if val and str(val).strip():
            return str(val).strip().lower()
    if data.get("provider"):
        return f"provider:{str(data['provider']).strip().lower()}"
    if module_id == "ip.geolocation":
        ip_val = str(data.get("query") or data.get("ip") or "").strip()
        return f"geoip:{ip_val or source_name.lower()}"
    if module_id in {"username.platforms", "social.deep_extract", "github.deep"}:
        plat = str(data.get("platform") or source_name or module_id).strip().lower()
        return f"social:{plat}"
    host = _url_host(source_url)
    if module_id in {"dorks.osint_search", "web.mentions", "search_fabric"}:
        return f"search_provider:{source_name.strip().lower() or module_id}"
    if host:
        return f"source:{module_id}:{host}"
    return f"source:{module_id}:{source_name.strip().lower()}"


def extract_geographic_intelligence(
    db: Session,
    investigation: Investigation,
    *,
    config: GeoScoringConfig = DEFAULT_GEO_SCORING_CONFIG,
    now: datetime | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Extract normalized geographic observations and separate phone telecom context.

    Original Evidence rows are never modified.
    """
    ref_now = now or datetime.now(timezone.utc)
    entities = db.query(Entity).filter_by(investigation_id=investigation.id).all()
    evidences = db.query(Evidence).filter_by(investigation_id=investigation.id).order_by(Evidence.collected_at.asc()).all()
    relationships = db.query(Relationship).filter_by(investigation_id=investigation.id).all()
    hypotheses = db.query(Hypothesis).filter_by(investigation_id=investigation.id).all()
    intel_records = db.query(IntelligenceRecord).filter_by(investigation_id=investigation.id).all()
    attributes = (
        db.query(ExtractedAttribute)
        .filter(ExtractedAttribute.record_id.in_([r.id for r in intel_records]))
        .all()
        if intel_records
        else []
    )

    ent_by_id = {e.id: e for e in entities}
    primary_entity = next((e for e in entities if e.is_primary_target), None) or (entities[0] if entities else None)
    primary_entity_id = primary_entity.id if primary_entity else None

    # Map entity_id -> connected evidence_ids via relationships
    ev_to_linked_entities: dict[int, set[int]] = {}
    for rel in relationships:
        for eid in _safe_list(rel.evidence_ids_json):
            if isinstance(eid, int):
                ev_to_linked_entities.setdefault(eid, set()).add(rel.source_entity_id)
                ev_to_linked_entities.setdefault(eid, set()).add(rel.target_entity_id)

    observations: list[dict[str, Any]] = []
    telecom_context: list[dict[str, Any]] = []
    covered_location_entity_keys: set[tuple[str, str]] = set()

    def add_observation(
        *,
        obs_id: str,
        entity_id: int | None,
        evidence_id: int | None,
        module_id: str,
        source_name: str,
        source_url: str,
        raw_place: str = "",
        country: str = "",
        country_code: str = "",
        region: str = "",
        city: str = "",
        lat: Any = None,
        lon: Any = None,
        precision_level: str = "unresolved",
        accuracy_radius_m: int | None = None,
        source_reliability: float = 0.75,
        verification_status: str = "third_party_reported",
        evidence_confidence: float = 0.75,
        is_direct: bool = False,
        location_role: str = "public_claim",
        source_independence_group: str = "",
        observation_timestamp: Any = None,
        collection_timestamp: Any = None,
        freshness_status: str = "fresh",
        historical_validity_period: dict[str, Any] | None = None,
        is_historical: bool | None = None,
        entity_link_strength: str = "direct",
        metadata: dict[str, Any] | None = None,
    ) -> None:
        c_city, c_region, c_country = _parse_place_components(raw_place, city=city, region=region, country=country)
        coords = _valid_coords(lat, lon)
        desc = ", ".join(p for p in (c_city, c_region, c_country) if p) or raw_place.strip()
        if not desc and coords:
            desc = f"{coords[0]}, {coords[1]}"
        if not desc or _norm_token(desc) in BAD_LOCATION_STRINGS:
            if not coords:
                return

        # Fill missing coordinates from ProviderCache ONLY if previously geocoded (never live bulk call!)
        cached_hit = None
        if not coords and desc and precision_level != "unresolved":
            cached_hit = _cached_geocode_lookup(db, desc)
            if cached_hit:
                coords = (cached_hit["lat"], cached_hit["lon"])
                if not c_country and cached_hit.get("country"):
                    c_country = cached_hit["country"]
                if not c_region and cached_hit.get("region"):
                    c_region = cached_hit["region"]
                if not c_city and cached_hit.get("city"):
                    c_city = cached_hit["city"]
                if not country_code and cached_hit.get("country_code"):
                    country_code = cached_hit["country_code"]

        obs_dt = _parse_dt(observation_timestamp) or _parse_dt(collection_timestamp)
        col_dt = _parse_dt(collection_timestamp)
        hist_flag = bool(is_historical) if is_historical is not None else (
            freshness_status in {"stale", "superseded", "expired"} or _is_historical_timestamp(obs_dt, ref_now, config)
        )
        if historical_validity_period and historical_validity_period.get("end"):
            end_dt = _parse_dt(historical_validity_period["end"])
            if end_dt and (ref_now - end_dt) > timedelta(days=config.historical_age_days):
                hist_flag = True

        resolved_entity_id = entity_id if entity_id is not None else primary_entity_id
        ent_obj = ent_by_id.get(resolved_entity_id) if resolved_entity_id else None
        entity_scope_key = f"entity:{resolved_entity_id}" if resolved_entity_id else f"investigation:{investigation.id}"

        obs = {
            "observation_id": obs_id,
            "investigation_id": investigation.id,
            "entity_id": resolved_entity_id,
            "entity_scope_key": entity_scope_key,
            "entity_label": (ent_obj.label or ent_obj.value) if ent_obj else investigation.target,
            "entity_type": ent_obj.entity_type if ent_obj else investigation.target_type,
            "evidence_id": evidence_id,
            "module_id": module_id,
            "source_name": source_name,
            "source_url": source_url,
            "lat": coords[0] if coords else None,
            "lon": coords[1] if coords else None,
            "geocoded_from_cache": bool(cached_hit),
            "country": c_country,
            "country_code": country_code.upper() if country_code else "",
            "region": c_region,
            "city": c_city,
            "location_description": desc,
            "precision_level": precision_level if (coords or precision_level != "unresolved") else "unresolved",
            "accuracy_radius_m": accuracy_radius_m,
            "source_reliability": round(max(0.1, min(1.0, float(source_reliability))), 3),
            "verification_status": verification_status,
            "evidence_confidence": round(max(0.0, min(1.0, float(evidence_confidence))), 3),
            "is_direct": bool(is_direct),
            "location_role": location_role,
            "location_role_label": LOCATION_ROLE_LABELS.get(location_role, location_role),
            "source_independence_group": source_independence_group or f"source:{module_id}:{source_name.lower()}",
            "observation_timestamp": obs_dt.isoformat() if obs_dt else None,
            "collection_timestamp": col_dt.isoformat() if col_dt else None,
            "freshness_status": freshness_status,
            "historical_validity_period": historical_validity_period,
            "is_historical": hist_flag,
            "entity_link_strength": entity_link_strength,
            "is_contradicted": False,
            "contradiction_reason": None,
            "metadata": metadata or {},
        }
        obs["weight_breakdown"] = _compute_observation_weight(obs, config)
        observations.append(obs)
        if desc:
            covered_location_entity_keys.add((_norm_token(desc), obs["source_independence_group"]))

    # 1. Extract from Evidence records (preserving provenance & timestamps)
    for ev in evidences:
        data = _safe_json(ev.normalized_json)
        mod = ev.module_id or ""
        rel_val = float(ev.source_reliability if ev.source_reliability is not None else ev.confidence or 0.75)
        conf_val = float(ev.confidence or 0.75)
        col_ts = ev.collected_at
        pub_ts = ev.publication_at or data.get("observation_timestamp") or data.get("timestamp")
        hist_period = data.get("historical_validity_period") if isinstance(data.get("historical_validity_period"), dict) else None
        explicit_hist = data.get("is_historical") if isinstance(data.get("is_historical"), bool) else None

        # Phone intelligence -> strictly telecom context, NEVER physical location marker
        if mod == "phone.intel":
            if data.get("numbering_region") or data.get("region_code") or data.get("country_code"):
                telecom_context.append({
                    "evidence_id": ev.id,
                    "entity_id": ev.entity_id,
                    "phone": data.get("e164") or data.get("international") or "",
                    "country_code": data.get("country_code"),
                    "region_code": data.get("region_code") or "",
                    "numbering_region": data.get("numbering_region") or "",
                    "timezones": data.get("timezones") or [],
                    "is_map_marker": False,
                    "limitation": (
                        "Calling-code and numbering-plan region metadata reflect telecommunication number allocation only. "
                        "They never establish a subscriber's residence, country of service, or current physical location."
                    ),
                })
            continue

        # Image EXIF / XMP forensics
        if mod == "image.metadata":
            exif = data.get("exif") or {}
            xmp = data.get("xmp") or {}
            gps = data.get("gps") or {}
            hashes = data.get("hashes") or {}
            img_sig = hashes.get("sha256") or str(ev.entity_id or ev.id)
            exif_ts = exif.get("DateTimeOriginal") or exif.get("DateTime") or gps.get("gps_date") or pub_ts
            if gps.get("lat") is not None and gps.get("lon") is not None:
                add_observation(
                    obs_id=f"geo-ev-{ev.id}-gps",
                    entity_id=ev.entity_id,
                    evidence_id=ev.id,
                    module_id=mod,
                    source_name=ev.source_name,
                    source_url=ev.source_url,
                    raw_place=f"{gps.get('lat')}, {gps.get('lon')}",
                    lat=gps.get("lat"),
                    lon=gps.get("lon"),
                    precision_level="exact_coordinates",
                    accuracy_radius_m=int(gps.get("accuracy_m") or 25),
                    source_reliability=max(rel_val, 0.92),
                    verification_status="directly_observed",
                    evidence_confidence=conf_val,
                    is_direct=True,
                    location_role="observed_physical",
                    source_independence_group=f"image_exif:{img_sig}",
                    observation_timestamp=exif_ts,
                    collection_timestamp=col_ts,
                    freshness_status=ev.freshness_status or "fresh",
                    is_historical=explicit_hist,
                    metadata={"bearing_deg": gps.get("bearing_deg"), "altitude_m": gps.get("altitude_m")},
                )
            xmp_place = ", ".join(str(xmp.get(k) or "").strip() for k in ("city", "state", "country") if str(xmp.get(k) or "").strip())
            if xmp_place:
                prec = "city" if xmp.get("city") else ("region" if xmp.get("state") else "country")
                add_observation(
                    obs_id=f"geo-ev-{ev.id}-xmp",
                    entity_id=ev.entity_id,
                    evidence_id=ev.id,
                    module_id=mod,
                    source_name=f"{ev.source_name} (XMP/IPTC)",
                    source_url=ev.source_url,
                    city=str(xmp.get("city") or ""),
                    region=str(xmp.get("state") or ""),
                    country=str(xmp.get("country") or ""),
                    precision_level=prec,
                    accuracy_radius_m=10000 if prec == "city" else 100000,
                    source_reliability=rel_val,
                    verification_status="directly_observed",
                    evidence_confidence=conf_val,
                    is_direct=True,
                    location_role="observed_physical",
                    source_independence_group=f"image_xmp:{img_sig}",
                    observation_timestamp=exif_ts,
                    collection_timestamp=col_ts,
                    freshness_status=ev.freshness_status or "fresh",
                    is_historical=explicit_hist,
                )
            continue

        # IP geolocation
        if mod == "ip.geolocation":
            prec = "city" if data.get("city") else ("region" if data.get("region") else "country")
            rad = 50000 if (data.get("hosting") or data.get("proxy")) else (25000 if prec == "city" else 150000)
            ind_grp = _derive_independence_group(
                explicit_group=data.get("source_independence_group"),
                module_id=mod,
                source_name=ev.source_name,
                source_url=ev.source_url,
                data=data,
            )
            add_observation(
                obs_id=f"geo-ev-{ev.id}-ip",
                entity_id=ev.entity_id,
                evidence_id=ev.id,
                module_id=mod,
                source_name=ev.source_name,
                source_url=ev.source_url,
                country=str(data.get("country") or ""),
                country_code=str(data.get("country_code") or ""),
                region=str(data.get("region") or ""),
                city=str(data.get("city") or ""),
                lat=data.get("lat"),
                lon=data.get("lon"),
                precision_level=prec,
                accuracy_radius_m=rad,
                source_reliability=min(rel_val, 0.70),
                verification_status="third_party_reported",
                evidence_confidence=min(conf_val, 0.72),
                is_direct=False,
                location_role="network_approx",
                source_independence_group=ind_grp,
                observation_timestamp=pub_ts or col_ts,
                collection_timestamp=col_ts,
                freshness_status=ev.freshness_status or "fresh",
                is_historical=explicit_hist,
                metadata={
                    "isp": data.get("isp"),
                    "org": data.get("org"),
                    "asn": data.get("asn"),
                    "hosting": bool(data.get("hosting")),
                    "proxy": bool(data.get("proxy")),
                    "limitation": "Approximate IP geolocation; does not represent physical tracking of an individual.",
                },
            )
            continue

        # Network RDAP country allocation
        if mod == "network.rdap" and data.get("country"):
            add_observation(
                obs_id=f"geo-ev-{ev.id}-rdap",
                entity_id=ev.entity_id,
                evidence_id=ev.id,
                module_id=mod,
                source_name=ev.source_name,
                source_url=ev.source_url,
                country=str(data.get("country") or ""),
                country_code=str(data.get("country") or "") if len(str(data.get("country") or "")) == 2 else "",
                precision_level="country",
                accuracy_radius_m=250000,
                source_reliability=rel_val,
                verification_status="third_party_reported",
                evidence_confidence=conf_val,
                is_direct=False,
                location_role="infrastructure_hosting",
                source_independence_group=f"registry:network_rdap:{_url_host(ev.source_url) or 'rdap'}",
                observation_timestamp=pub_ts or col_ts,
                collection_timestamp=col_ts,
                freshness_status=ev.freshness_status or "fresh",
                is_historical=explicit_hist,
                metadata={"network_name": data.get("name"), "handle": data.get("handle")},
            )
            continue

        # Domain TLS subject locality/country
        if mod == "domain.tls" and isinstance(data.get("subject"), list):
            subj_map: dict[str, str] = {}
            for grp in data["subject"]:
                if isinstance(grp, list):
                    for item in grp:
                        if isinstance(item, str) and "=" in item:
                            k, v = item.split("=", 1)
                            subj_map[k.strip()] = v.strip()
            if subj_map.get("localityName") or subj_map.get("stateOrProvinceName") or subj_map.get("countryName"):
                prec = "city" if subj_map.get("localityName") else ("region" if subj_map.get("stateOrProvinceName") else "country")
                add_observation(
                    obs_id=f"geo-ev-{ev.id}-tls",
                    entity_id=ev.entity_id,
                    evidence_id=ev.id,
                    module_id=mod,
                    source_name=ev.source_name,
                    source_url=ev.source_url,
                    city=subj_map.get("localityName", ""),
                    region=subj_map.get("stateOrProvinceName", ""),
                    country=subj_map.get("countryName", ""),
                    precision_level=prec,
                    source_reliability=rel_val,
                    verification_status="verified_record",
                    evidence_confidence=conf_val,
                    is_direct=True,
                    location_role="registered_organization",
                    source_independence_group=f"tls_cert:{_url_host(ev.source_url) or ev.id}",
                    observation_timestamp=pub_ts or col_ts,
                    collection_timestamp=col_ts,
                    freshness_status=ev.freshness_status or "fresh",
                )
            continue

        # GitHub Deep profile location
        if mod == "github.deep":
            prof = data.get("profile") or {}
            loc_str = str(prof.get("location") or "").strip()
            if loc_str:
                add_observation(
                    obs_id=f"geo-ev-{ev.id}-gh",
                    entity_id=ev.entity_id,
                    evidence_id=ev.id,
                    module_id=mod,
                    source_name="GitHub Profile",
                    source_url=ev.source_url,
                    raw_place=loc_str,
                    precision_level="city" if "," in loc_str else "region",
                    source_reliability=min(rel_val, 0.78),
                    verification_status="third_party_reported",
                    evidence_confidence=0.72,
                    is_direct=False,
                    location_role="public_claim",
                    source_independence_group="social:github",
                    observation_timestamp=pub_ts or col_ts,
                    collection_timestamp=col_ts,
                    freshness_status=ev.freshness_status or "fresh",
                    is_historical=explicit_hist,
                )
            continue

        # Multi-platform username / social extract locations
        if mod in {"username.platforms", "social.deep_extract"}:
            for idx, prof in enumerate(data.get("profiles") or []):
                if not isinstance(prof, dict):
                    continue
                if prof.get("status") not in {"found", "partial"}:
                    continue
                loc_str = str(prof.get("location") or prof.get("country") or "").strip()
                if not loc_str:
                    continue
                plat = str(prof.get("platform") or "Social").strip()
                add_observation(
                    obs_id=f"geo-ev-{ev.id}-soc-{idx}",
                    entity_id=ev.entity_id,
                    evidence_id=ev.id,
                    module_id=mod,
                    source_name=f"{plat} profile",
                    source_url=str(prof.get("url") or ev.source_url or ""),
                    raw_place=loc_str,
                    precision_level="city" if "," in loc_str else "region",
                    source_reliability=0.72,
                    verification_status="third_party_reported",
                    evidence_confidence=0.70,
                    is_direct=False,
                    location_role="public_claim",
                    source_independence_group=f"social:{plat.lower()}",
                    observation_timestamp=pub_ts or col_ts,
                    collection_timestamp=col_ts,
                    freshness_status=ev.freshness_status or "fresh",
                    is_historical=explicit_hist,
                )
            continue

        # Structured / generic geographic evidence (validated addresses, imported records, geo evidence fixtures)
        has_geo_fields = any(
            data.get(k) not in (None, "")
            for k in ("lat", "lon", "city", "country", "region", "location", "address", "registered_address")
        )
        if has_geo_fields:
            raw_place = str(data.get("registered_address") or data.get("address") or data.get("location") or "").strip()
            coords = _valid_coords(data.get("lat"), data.get("lon"))
            prec = str(data.get("precision_level") or "")
            if not prec:
                if data.get("registered_address") or data.get("address"):
                    prec = "address"
                elif coords:
                    prec = "exact_coordinates"
                elif data.get("city"):
                    prec = "city"
                elif data.get("region"):
                    prec = "region"
                elif data.get("country"):
                    prec = "country"
                else:
                    prec = "city" if "," in raw_place else "unresolved"

            role = str(data.get("location_role") or "")
            if not role:
                if data.get("registered_address") or data.get("address") or ev.verification_status == "verified_record":
                    role = "registered_organization"
                elif ev.verification_status == "directly_observed":
                    role = "observed_physical"
                else:
                    role = "public_claim"

            ind_group = _derive_independence_group(
                explicit_group=data.get("source_independence_group"),
                module_id=mod,
                source_name=ev.source_name,
                source_url=ev.source_url,
                data=data,
            )
            add_observation(
                obs_id=f"geo-ev-{ev.id}",
                entity_id=ev.entity_id,
                evidence_id=ev.id,
                module_id=mod,
                source_name=ev.source_name,
                source_url=ev.source_url,
                raw_place=raw_place,
                country=str(data.get("country") or ""),
                country_code=str(data.get("country_code") or ""),
                region=str(data.get("region") or ""),
                city=str(data.get("city") or ""),
                lat=coords[0] if coords else None,
                lon=coords[1] if coords else None,
                precision_level=prec,
                accuracy_radius_m=int(data["accuracy_radius_m"]) if data.get("accuracy_radius_m") else None,
                source_reliability=rel_val,
                verification_status=ev.verification_status or "third_party_reported",
                evidence_confidence=conf_val,
                is_direct=(ev.verification_status in {"directly_observed", "verified_record"}),
                location_role=role,
                source_independence_group=ind_group,
                observation_timestamp=pub_ts or col_ts,
                collection_timestamp=col_ts,
                freshness_status=ev.freshness_status or "fresh",
                historical_validity_period=hist_period,
                is_historical=explicit_hist,
            )

    # 2. Extract from IntelligenceRecord ExtractedAttributes (geo_reference)
    rec_by_id = {r.id: r for r in intel_records}
    for attr in attributes:
        if attr.semantic_type != "geo_reference" or attr.is_duplicate:
            continue
        rec = rec_by_id.get(attr.record_id)
        if not rec:
            continue
        coord_m = COORD_PAIR_RE.fullmatch(attr.normalized_value or "")
        lat_v, lon_v = (float(coord_m.group(1)), float(coord_m.group(2))) if coord_m else (None, None)
        prec = "exact_coordinates" if coord_m else ("country" if attr.normalized_field_name == "country" else "city")
        ind_group = _derive_independence_group(
            explicit_group=None,
            module_id="intelligence.ingest",
            source_name=attr.source_platform or rec.source_platform or "Intelligence Record",
            source_url=attr.source_url or rec.source_url or "",
            data={"provider": attr.source_platform or rec.source_platform},
        )
        add_observation(
            obs_id=f"geo-attr-{attr.id}",
            entity_id=primary_entity_id,
            evidence_id=attr.evidence_id or rec.evidence_id,
            module_id="intelligence.ingest",
            source_name=f"{attr.source_platform or rec.source_platform or 'Ingested Intel'} ({rec.title})",
            source_url=attr.source_url or rec.source_url or "",
            raw_place="" if coord_m else attr.original_value,
            country=attr.original_value if attr.normalized_field_name == "country" else "",
            city=attr.original_value if attr.normalized_field_name == "city" else "",
            lat=lat_v,
            lon=lon_v,
            precision_level=prec,
            source_reliability=rec.source_reliability or 0.7,
            verification_status="third_party_reported",
            evidence_confidence=attr.confidence or 0.75,
            is_direct=False,
            location_role="public_claim",
            source_independence_group=ind_group,
            observation_timestamp=attr.source_timestamp or rec.source_timestamp or rec.collection_timestamp,
            collection_timestamp=attr.collection_timestamp or rec.collection_timestamp,
            freshness_status="fresh",
        )

    # 3. Extract from standalone Entity rows (numbering_region -> telecom_context; location/org -> observations if not already covered)
    for ent in entities:
        edata = _safe_json(ent.data_json)
        if ent.entity_type == "numbering_region":
            # Prevent duplicate telecom entries if phone.intel evidence already emitted it
            if not any(tc.get("region_code") == edata.get("region_code") and tc.get("numbering_region") for tc in telecom_context):
                telecom_context.append({
                    "evidence_id": None,
                    "entity_id": ent.id,
                    "phone": "",
                    "country_code": None,
                    "region_code": edata.get("region_code") or "",
                    "numbering_region": ent.value,
                    "timezones": edata.get("timezones") or [],
                    "is_map_marker": False,
                    "limitation": (
                        "Numbering-plan region indicates telecommunication prefix allocation only; "
                        "it never represents a subscriber's current location."
                    ),
                })
            continue

        if ent.entity_type == "location":
            sources_list = edata.get("_sources") or ([edata["source"]] if edata.get("source") else ["entity"])
            src_tag = str(sources_list[0])
            # Skip if already extracted from the exact collector evidence unless entity holds extra coords
            norm_val = _norm_token(ent.value)
            ind_group = _derive_independence_group(
                explicit_group=edata.get("source_independence_group"),
                module_id=src_tag,
                source_name=str(edata.get("source") or src_tag),
                source_url=str(edata.get("source_url") or ""),
                data=edata,
            )
            # Check if an existing observation already covers this exact place+module/source
            already_covered = any(
                (_norm_token(o["location_description"]) == norm_val or _norm_token(f"{o['lat']}, {o['lon']}") == norm_val)
                and (o["module_id"] in sources_list or o["source_independence_group"] == ind_group)
                for o in observations
            )
            if already_covered:
                continue
            coords = _valid_coords(edata.get("lat"), edata.get("lon"))
            coord_m = COORD_PAIR_RE.fullmatch(ent.value or "")
            if not coords and coord_m:
                coords = _valid_coords(coord_m.group(1), coord_m.group(2))
            prec = str(edata.get("precision_level") or ("exact_coordinates" if coords else ("city" if "," in ent.value else "region")))
            role = str(edata.get("location_role") or ("network_approx" if src_tag == "ip.geolocation" else "public_claim"))
            add_observation(
                obs_id=f"geo-ent-{ent.id}",
                entity_id=ent.id,
                evidence_id=None,
                module_id=src_tag,
                source_name=str(edata.get("source_name") or ent.label or src_tag),
                source_url=str(edata.get("source_url") or edata.get("map_url") or edata.get("osm_url") or ""),
                raw_place="" if coord_m else ent.value,
                country=str(edata.get("country") or ""),
                country_code=str(edata.get("country_code") or ""),
                region=str(edata.get("region") or ""),
                city=str(edata.get("city") or ""),
                lat=coords[0] if coords else None,
                lon=coords[1] if coords else None,
                precision_level=prec,
                accuracy_radius_m=int(edata["accuracy_radius_m"]) if edata.get("accuracy_radius_m") else None,
                source_reliability=float(edata.get("source_reliability") or ent.confidence or 0.75),
                verification_status=str(edata.get("verification_status") or "third_party_reported"),
                evidence_confidence=float(ent.confidence or 0.75),
                is_direct=bool(edata.get("is_direct", False)),
                location_role=role,
                source_independence_group=ind_group,
                observation_timestamp=edata.get("observation_timestamp") or ent.last_seen,
                collection_timestamp=ent.first_seen,
                freshness_status="fresh",
                is_historical=edata.get("is_historical"),
            )

        elif ent.entity_type == "organization" and any(edata.get(k) for k in ("registered_address", "address", "headquarters", "city", "country")):
            raw_addr = str(edata.get("registered_address") or edata.get("address") or edata.get("headquarters") or "").strip()
            coords = _valid_coords(edata.get("lat"), edata.get("lon"))
            add_observation(
                obs_id=f"geo-org-{ent.id}",
                entity_id=ent.id,
                evidence_id=None,
                module_id="org.public_profile",
                source_name=f"Organization record ({ent.value})",
                source_url=str(edata.get("source_url") or ""),
                raw_place=raw_addr,
                country=str(edata.get("country") or ""),
                region=str(edata.get("region") or ""),
                city=str(edata.get("city") or ""),
                lat=coords[0] if coords else None,
                lon=coords[1] if coords else None,
                precision_level="address" if raw_addr else ("city" if edata.get("city") else "country"),
                source_reliability=float(edata.get("source_reliability") or 0.88),
                verification_status=str(edata.get("verification_status") or "verified_record"),
                evidence_confidence=float(ent.confidence or 0.85),
                is_direct=True,
                location_role="registered_organization",
                source_independence_group=f"org_registry:{_norm_token(ent.value)}",
                observation_timestamp=ent.last_seen,
                collection_timestamp=ent.first_seen,
            )

    # 4. Extract Image2Location geolocation hypotheses (explicitly marked INFERRED)
    for hyp in hypotheses:
        if hyp.hypothesis_type != "geolocation":
            continue
        m = re.search(r"Lat/Lon:\s*([-+]?\d+(?:\.\d+)?)\s*,\s*([-+]?\d+(?:\.\d+)?)", hyp.description or "")
        if not m:
            continue
        coords = _valid_coords(m.group(1), m.group(2))
        if not coords:
            continue
        rad_m = re.search(r"radius\s*~(\d+)m", hyp.description or "")
        sup_ids = _safe_list(hyp.supporting_evidence_ids_json)
        label_place = re.sub(r"^Image2Location Candidate #\d+:\s*", "", hyp.title or "").strip()
        add_observation(
            obs_id=f"geo-hyp-{hyp.id}",
            entity_id=primary_entity_id,
            evidence_id=sup_ids[0] if sup_ids and isinstance(sup_ids[0], int) else None,
            module_id="image2location",
            source_name=f"Image2Location Hypothesis ({hyp.generated_by})",
            source_url="",
            raw_place=label_place,
            lat=coords[0],
            lon=coords[1],
            precision_level="city" if (rad_m and int(rad_m.group(1)) >= 1000) else "exact_coordinates",
            accuracy_radius_m=int(rad_m.group(1)) if rad_m else 1500,
            source_reliability=0.60,
            verification_status="inferred",
            evidence_confidence=float(hyp.confidence or 0.5),
            is_direct=False,
            location_role="inferred_hypothesis",
            source_independence_group=f"image2loc_hyp:{hyp.id}",
            observation_timestamp=hyp.updated_at or hyp.created_at,
            collection_timestamp=hyp.created_at,
            metadata={"hypothesis_id": hyp.id, "hypothesis_status": hyp.status},
        )

    return observations, telecom_context


def _canonical_area_key(obs: dict[str, Any], known_city_to_country: dict[str, str]) -> tuple[str, str, str]:
    country = _norm_token(obs.get("country"))
    region = _norm_token(obs.get("region"))
    city = _norm_token(obs.get("city"))
    desc = _norm_token(obs.get("location_description"))

    if city and not country and city in known_city_to_country:
        country = known_city_to_country[city]
    if city:
        return ("city", country, city)
    if region:
        return ("region", country, region)
    if country:
        return ("country", country, "")
    if obs.get("lat") is not None and obs.get("lon") is not None:
        return ("coords", f"{round(float(obs['lat']), 3)}", f"{round(float(obs['lon']), 3)}")
    return ("unresolved", desc, "")


def _areas_conflict(area_a: dict[str, Any], area_b: dict[str, Any], config: GeoScoringConfig) -> bool:
    if area_a["area_id"] == area_b["area_id"]:
        return False
    lat1, lon1 = area_a.get("lat"), area_a.get("lon")
    lat2, lon2 = area_b.get("lat"), area_b.get("lon")
    if lat1 is not None and lon1 is not None and lat2 is not None and lon2 is not None:
        return _haversine_km(lat1, lon1, lat2, lon2) >= config.contradiction_distance_km
    c1, c2 = _norm_token(area_a.get("country")), _norm_token(area_b.get("country"))
    city1, city2 = _norm_token(area_a.get("city")), _norm_token(area_b.get("city"))
    if c1 and c2 and c1 != c2:
        return True
    if city1 and city2 and city1 != city2:
        return True
    return False


def _timeframes_compatible(obs_a: dict[str, Any], obs_b: dict[str, Any], config: GeoScoringConfig) -> bool:
    # Historical observations from a different era do not contradict recent observations.
    if bool(obs_a.get("is_historical")) != bool(obs_b.get("is_historical")):
        return False
    dt_a = _parse_dt(obs_a.get("observation_timestamp") or obs_a.get("collection_timestamp"))
    dt_b = _parse_dt(obs_b.get("observation_timestamp") or obs_b.get("collection_timestamp"))
    if dt_a and dt_b:
        return abs((dt_a - dt_b).days) <= config.temporal_compatibility_days
    return True


def _score_and_cluster_areas(
    observations: list[dict[str, Any]],
    contradictions: list[Contradiction],
    config: GeoScoringConfig,
) -> list[dict[str, Any]]:
    # Build city -> country lookup only when unambiguous inside this investigation
    city_countries: dict[str, set[str]] = {}
    for obs in observations:
        c_norm = _norm_token(obs.get("city"))
        ct_norm = _norm_token(obs.get("country"))
        if c_norm and ct_norm:
            city_countries.setdefault(c_norm, set()).add(ct_norm)
    unambiguous_city_country = {c: next(iter(cts)) for c, cts in city_countries.items() if len(cts) == 1}

    grouped: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
    for obs in observations:
        key = _canonical_area_key(obs, unambiguous_city_country)
        grouped.setdefault(key, []).append(obs)

    areas: list[dict[str, Any]] = []
    prec_rank = {"exact_coordinates": 6, "address": 5, "neighborhood": 4, "city": 3, "region": 2, "country": 1, "unresolved": 0}

    for area_key, group_obs in grouped.items():
        area_seed = "|".join(area_key)
        area_id = "area-" + hashlib.sha256(area_seed.encode("utf-8")).hexdigest()[:12]

        # Best coordinates from highest-precision supporting observation (never invent coords)
        with_coords = [o for o in group_obs if o["lat"] is not None and o["lon"] is not None]
        with_coords.sort(
            key=lambda o: (
                prec_rank.get(o["precision_level"], 0),
                o["weight_breakdown"]["evidence_weight"],
            ),
            reverse=True,
        )
        best_coord_obs = with_coords[0] if with_coords else None
        best_meta_obs = sorted(
            group_obs,
            key=lambda o: (prec_rank.get(o["precision_level"], 0), o["weight_breakdown"]["evidence_weight"]),
            reverse=True,
        )[0]

        country = next((o["country"] for o in group_obs if o["country"]), "")
        country_code = next((o["country_code"] for o in group_obs if o["country_code"]), "")
        region = next((o["region"] for o in group_obs if o["region"]), "")
        city = next((o["city"] for o in group_obs if o["city"]), "")
        label = ", ".join(p for p in (city, region, country) if p) or best_meta_obs["location_description"]

        ts_list = [
            o["observation_timestamp"] or o["collection_timestamp"]
            for o in group_obs
            if (o["observation_timestamp"] or o["collection_timestamp"])
        ]
        areas.append({
            "area_id": area_id,
            "area_key": area_seed,
            "label": label,
            "country": country,
            "country_code": country_code,
            "region": region,
            "city": city,
            "lat": best_coord_obs["lat"] if best_coord_obs else None,
            "lon": best_coord_obs["lon"] if best_coord_obs else None,
            "precision_level": best_meta_obs["precision_level"],
            "accuracy_radius_m": best_coord_obs["accuracy_radius_m"] if best_coord_obs else best_meta_obs["accuracy_radius_m"],
            "observations": group_obs,
            "is_historical_only": all(bool(o["is_historical"]) for o in group_obs),
            "location_roles": sorted({o["location_role"] for o in group_obs}),
            "entities": [
                {"entity_id": eid, "label": elabel, "type": etype}
                for eid, elabel, etype in sorted(
                    {(o["entity_id"], o["entity_label"], o["entity_type"]) for o in group_obs if o["entity_id"] is not None},
                    key=lambda t: str(t[0]),
                )
            ],
            "first_seen": min(ts_list) if ts_list else None,
            "last_seen": max(ts_list) if ts_list else None,
        })

    # Score each area per entity_scope + compatible timeframe, keeping unrelated entities separate
    for area in areas:
        obs_list: list[dict[str, Any]] = area["observations"]

        # Partition observations by (entity_scope_key, is_historical)
        buckets: dict[tuple[str, bool], list[dict[str, Any]]] = {}
        for o in obs_list:
            buckets.setdefault((o["entity_scope_key"], bool(o["is_historical"])), []).append(o)

        bucket_results: list[dict[str, Any]] = []
        for (entity_scope, is_hist_bucket), b_obs in buckets.items():
            # Collapse duplicates by source_independence_group using max(evidence_weight)
            by_ind_group: dict[str, dict[str, Any]] = {}
            for o in b_obs:
                grp = o["source_independence_group"]
                prev = by_ind_group.get(grp)
                if prev is None or o["weight_breakdown"]["evidence_weight"] > prev["weight_breakdown"]["evidence_weight"]:
                    by_ind_group[grp] = o

            supporting_weights = sorted(
                (o["weight_breakdown"]["evidence_weight"] for o in by_ind_group.values()),
                reverse=True,
            )
            independent_count = len(supporting_weights)
            collapsed_dups = max(0, len(b_obs) - independent_count)

            # Bounded Noisy-OR diminishing-returns aggregation
            miss_prob = 1.0
            for w in supporting_weights:
                miss_prob *= max(0.05, 1.0 - config.noisy_or_alpha * w)
            raw_support = (1.0 - miss_prob) * 100.0

            # Find contradictory observations for the SAME entity_scope and COMPATIBLE timeframe
            opposing_by_group: dict[str, dict[str, Any]] = {}
            for other_area in areas:
                if not _areas_conflict(area, other_area, config):
                    continue
                for other_o in other_area["observations"]:
                    if other_o["entity_scope_key"] != entity_scope:
                        continue
                    if not any(_timeframes_compatible(src_o, other_o, config) for src_o in b_obs):
                        continue
                    o_grp = f"{other_area['area_id']}:{other_o['source_independence_group']}"
                    prev = opposing_by_group.get(o_grp)
                    if prev is None or other_o["weight_breakdown"]["evidence_weight"] > prev["weight_breakdown"]["evidence_weight"]:
                        opposing_by_group[o_grp] = other_o

            opposing_weights = [o["weight_breakdown"]["evidence_weight"] for o in opposing_by_group.values()]
            sum_sup = sum(supporting_weights)
            sum_opp = sum(opposing_weights)
            penalty = 0.0
            if opposing_weights and sum_sup > 0:
                ratio = sum_opp / (sum_sup + sum_opp)
                penalty = min(config.max_contradiction_penalty, round(sum_opp * 20.0 + ratio * 26.0, 2))

            # Explicit database contradiction notice (e.g. EXIF timezone mismatch)
            db_geo_contras = [
                c for c in contradictions
                if c.status == "unresolved" and ("geo" in (c.category or "") or "location" in (c.title or "").lower())
            ]
            if db_geo_contras and not opposing_weights:
                penalty = min(config.max_contradiction_penalty, penalty + 8.0 * len(db_geo_contras))

            final_score = int(round(max(0.0, min(100.0, raw_support - penalty))))
            if opposing_by_group:
                for o in b_obs:
                    o["is_contradicted"] = True
                    o["contradiction_reason"] = (
                        f"Conflicts with {len(opposing_by_group)} independent observation(s) in compatible timeframe pointing elsewhere."
                    )

            bucket_results.append({
                "entity_scope": entity_scope,
                "is_historical": is_hist_bucket,
                "score": final_score,
                "raw_support": round(raw_support, 2),
                "contradiction_penalty": round(penalty, 2),
                "independent_source_count": independent_count,
                "total_observations": len(b_obs),
                "collapsed_duplicates": collapsed_dups,
                "supporting_groups": sorted(by_ind_group.keys()),
                "contradicting_observations": [
                    {
                        "observation_id": co["observation_id"],
                        "location_description": co["location_description"],
                        "source_name": co["source_name"],
                        "evidence_id": co["evidence_id"],
                        "evidence_weight": co["weight_breakdown"]["evidence_weight"],
                    }
                    for co in opposing_by_group.values()
                ],
                "top_weight": supporting_weights[0] if supporting_weights else 0.0,
            })

        # Select primary (non-historical preferred if tied/available) entity-scope score without merging unrelated entities
        bucket_results.sort(
            key=lambda b: (not b["is_historical"], b["score"], b["independent_source_count"], b["top_weight"]),
            reverse=True,
        )
        primary = bucket_results[0]
        score = primary["score"]
        level, conf_label = config.classify_score(score)

        total_collapsed = sum(b["collapsed_duplicates"] for b in bucket_results)
        explanation_parts = [
            f"{primary['independent_source_count']} independent source family(ies) support {area['label']} (raw support {primary['raw_support']}/100).",
        ]
        if total_collapsed > 0:
            explanation_parts.append(f"Collapsed {total_collapsed} duplicate/same-provider observation(s) to prevent inflation.")
        if primary["contradiction_penalty"] > 0:
            explanation_parts.append(
                f"Applied -{primary['contradiction_penalty']} contradiction penalty from {len(primary['contradicting_observations'])} conflicting signal(s)."
            )
        if area["is_historical_only"]:
            explanation_parts.append("All observations are historical and do not establish current physical presence.")
        if len(bucket_results) > 1:
            explanation_parts.append(f"Evaluated across {len(bucket_results)} separate entity/timeframe bucket(s) without merging unrelated entities.")

        area["support_score"] = score
        area["confidence_level"] = level
        area["confidence_label"] = conf_label
        area["independent_source_count"] = primary["independent_source_count"]
        area["total_observation_count"] = len(obs_list)
        area["collapsed_duplicate_count"] = total_collapsed
        area["contradicting_observations"] = primary["contradicting_observations"]
        area["contradiction_count"] = len(primary["contradicting_observations"])
        area["has_contradiction"] = len(primary["contradicting_observations"]) > 0
        area["supporting_source_groups"] = primary["supporting_groups"]
        area["score_explanation"] = " ".join(explanation_parts)
        area["score_breakdown"] = {
            "raw_support": primary["raw_support"],
            "contradiction_penalty": primary["contradiction_penalty"],
            "final_score": score,
            "independent_source_count": primary["independent_source_count"],
            "collapsed_duplicates": total_collapsed,
            "entity_timeframe_buckets": [
                {
                    "entity_scope": b["entity_scope"],
                    "is_historical": b["is_historical"],
                    "score": b["score"],
                    "independent_sources": b["independent_source_count"],
                }
                for b in bucket_results
            ],
        }

    areas.sort(key=lambda a: (a["support_score"], a["independent_source_count"], a["total_observation_count"]), reverse=True)
    return areas


def _build_admin_clusters(areas: list[dict[str, Any]], config: GeoScoringConfig) -> dict[str, list[dict[str, Any]]]:
    """Build country, region, and city clusters without collapsing distinct admin regions or precisions."""
    country_buckets: dict[str, list[dict[str, Any]]] = {}
    region_buckets: dict[tuple[str, str], list[dict[str, Any]]] = {}
    city_buckets: dict[tuple[str, str, str], list[dict[str, Any]]] = {}

    for area in areas:
        if area["lat"] is None or area["lon"] is None:
            continue
        ct = area["country"] or "Unknown"
        rg = area["region"] or ""
        ci = area["city"] or ""
        country_buckets.setdefault(ct, []).append(area)
        if rg or ct:
            region_buckets.setdefault((ct, rg or area["label"]), []).append(area)
        city_buckets.setdefault((ct, rg, ci or area["label"]), []).append(area)

    def summarize_bucket(key_label: str, items: list[dict[str, Any]], level_name: str) -> dict[str, Any]:
        # Weighted centroid by support score (only across items in the same administrative bucket)
        total_w = sum(max(1, it["support_score"]) for it in items)
        lat = round(sum(it["lat"] * max(1, it["support_score"]) for it in items) / total_w, 6)
        lon = round(sum(it["lon"] * max(1, it["support_score"]) for it in items) / total_w, 6)
        distinct_groups = sorted({g for it in items for g in it.get("supporting_source_groups", [])})
        top_score = max(it["support_score"] for it in items)
        level, conf_label = config.classify_score(top_score)
        return {
            "cluster_id": f"{level_name}-{hashlib.sha256(key_label.encode('utf-8')).hexdigest()[:10]}",
            "level": level_name,
            "label": key_label,
            "lat": lat,
            "lon": lon,
            "area_count": len(items),
            "area_ids": [it["area_id"] for it in items],
            "independent_source_count": len(distinct_groups),
            "support_score": top_score,
            "confidence_level": level,
            "confidence_label": conf_label,
            "has_contradiction": any(it["has_contradiction"] for it in items),
        }

    countries = [summarize_bucket(ct, items, "country") for ct, items in country_buckets.items()]
    regions = [summarize_bucket(f"{rg}, {ct}" if rg and ct != "Unknown" else (rg or ct), items, "region") for (ct, rg), items in region_buckets.items()]
    cities = [summarize_bucket(", ".join(p for p in (ci, rg, ct) if p and p != "Unknown") or ci, items, "city") for (ct, rg, ci), items in city_buckets.items()]

    for coll in (countries, regions, cities):
        coll.sort(key=lambda c: (c["support_score"], c["independent_source_count"]), reverse=True)

    return {"countries": countries, "regions": regions, "cities": cities}


def _build_temporal_intelligence(observations: list[dict[str, Any]], areas: list[dict[str, Any]]) -> dict[str, Any]:
    events: list[dict[str, Any]] = []
    for obs in observations:
        ts = obs.get("observation_timestamp") or obs.get("collection_timestamp")
        if not ts:
            continue
        events.append({
            "observation_id": obs["observation_id"],
            "timestamp": ts,
            "location_description": obs["location_description"],
            "country": obs["country"],
            "city": obs["city"],
            "lat": obs["lat"],
            "lon": obs["lon"],
            "source_name": obs["source_name"],
            "location_role": obs["location_role"],
            "precision_level": obs["precision_level"],
            "is_historical": obs["is_historical"],
            "is_contradicted": obs["is_contradicted"],
            "evidence_id": obs["evidence_id"],
            "entity_id": obs["entity_id"],
        })
    events.sort(key=lambda e: e["timestamp"])

    # Identify geographic shifts over time for the same entity
    shifts: list[dict[str, Any]] = []
    last_by_entity: dict[Any, dict[str, Any]] = {}
    for ev in events:
        ekey = ev["entity_id"]
        prev = last_by_entity.get(ekey)
        if prev and _norm_token(prev["location_description"]) != _norm_token(ev["location_description"]):
            shifts.append({
                "entity_id": ekey,
                "from_location": prev["location_description"],
                "from_timestamp": prev["timestamp"],
                "to_location": ev["location_description"],
                "to_timestamp": ev["timestamp"],
                "historical_to_recent": bool(prev["is_historical"] and not ev["is_historical"]),
                "note": (
                    "Historical location differs from more recent observation; historical records do not establish present location."
                    if prev["is_historical"]
                    else "Geographic signal changed between observations."
                ),
            })
        last_by_entity[ekey] = ev

    return {
        "events": events,
        "shifts": shifts,
        "historical_count": sum(1 for o in observations if o["is_historical"]),
        "recent_count": sum(1 for o in observations if not o["is_historical"]),
    }


def _build_deterministic_geo_summary(
    investigation: Investigation,
    areas: list[dict[str, Any]],
    observations: list[dict[str, Any]],
    unmapped: list[dict[str, Any]],
    telecom_context: list[dict[str, Any]],
    temporal: dict[str, Any],
) -> dict[str, Any]:
    mapped_areas = [a for a in areas if a["lat"] is not None and a["lon"] is not None]
    strongest = areas[0] if areas else None
    approx_obs = [o for o in observations if o["location_role"] in {"network_approx", "inferred_hypothesis"} or o["precision_level"] in {"region", "country"}]
    contradicted_areas = [a for a in areas if a["has_contradiction"]]

    if not areas:
        narrative = (
            f"No geographic observations have been extracted for investigation '{investigation.title}' yet. "
            "Run IP geolocation, image EXIF metadata, domain RDAP/TLS, GitHub/social profile modules, or ingest structured intelligence."
        )
    else:
        top_names = ", ".join(f"{a['label']} ({a['confidence_label']})" for a in areas[:3])
        narrative = (
            f"Geographic hypothesis analysis across {len(observations)} observation(s) in {len(areas)} unique area(s) "
            f"identifies strongest evidence concentration in: {top_names}. "
            + (
                f"Primary hypothesis '{strongest['label']}' is supported by {strongest['independent_source_count']} independent source family(ies). "
                if strongest else ""
            )
            + (
                f"{len(contradicted_areas)} area(s) exhibit conflicting geographic signals in compatible timeframes. "
                if contradicted_areas else "No contradictory non-historical locations were detected. "
            )
            + (
                f"{len(approx_obs)} observation(s) are approximate (IP/network or broad regional claims) and weighted accordingly."
                if approx_obs else ""
            )
        ).strip()

    verification_steps: list[str] = []
    if strongest and strongest["confidence_level"] in {"weak", "moderate"}:
        verification_steps.append(f"Seek independent primary-source corroboration (registry, corporate filing, or verified EXIF/imagery) for '{strongest['label']}'.")
    if approx_obs:
        verification_steps.append("Treat IP geolocation and public social location claims as unverified hypotheses until confirmed by independent records.")
    if contradicted_areas:
        verification_steps.append("Inspect contradictory observations to determine whether they reflect multi-site presence, VPN/hosting infrastructure, or stale records.")
    if unmapped:
        verification_steps.append(f"Use explicit geocoding or review {len(unmapped)} unmapped geographic reference(s) that currently lack verified coordinates.")
    if telecom_context:
        verification_steps.append("Phone numbering-plan context is kept separate and must not be conflated with current physical location.")
    if not verification_steps:
        verification_steps.append("Cross-verify top coordinates using Street View / Mapillary / SunCalc or official registry records.")

    return {
        "title": "GEOGRAPHIC INTELLIGENCE SUMMARY",
        "hypothesis_notice": "Heuristic geographic evidence-support analysis — all location conclusions are analytical hypotheses, not proof of physical presence.",
        "narrative": narrative,
        "strongest_regions": [
            {
                "area_id": a["area_id"],
                "label": a["label"],
                "support_score": a["support_score"],
                "confidence_label": a["confidence_label"],
                "independent_sources": a["independent_source_count"],
                "supporting_source_groups": a["supporting_source_groups"],
                "relevance": a["score_explanation"],
                "mapped": a["lat"] is not None and a["lon"] is not None,
            }
            for a in areas[:5]
        ],
        "approximate_observations_count": len(approx_obs),
        "approximate_observations": [
            {
                "observation_id": o["observation_id"],
                "location_description": o["location_description"],
                "location_role": o["location_role"],
                "precision_level": o["precision_level"],
                "source_name": o["source_name"],
            }
            for o in approx_obs[:10]
        ],
        "contradictions_count": len(contradicted_areas),
        "contradictions": [
            {
                "area_label": a["label"],
                "support_score": a["support_score"],
                "conflicting_observations": a["contradicting_observations"],
            }
            for a in contradicted_areas
        ],
        "temporal_shifts_count": len(temporal["shifts"]),
        "temporal_shifts": temporal["shifts"][:10],
        "mapped_areas_count": len(mapped_areas),
        "unmapped_findings_count": len(unmapped),
        "next_verification_steps": verification_steps,
    }


def _apply_filters(
    observations: list[dict[str, Any]],
    *,
    source_module: str | None = None,
    entity_id: int | None = None,
    precision_level: str | None = None,
    verification: str | None = None,
    location_role: str | None = None,
    time_from: str | None = None,
    time_to: str | None = None,
) -> list[dict[str, Any]]:
    dt_from = _parse_dt(time_from)
    dt_to = _parse_dt(time_to)
    filtered: list[dict[str, Any]] = []
    for obs in observations:
        if source_module and obs["module_id"] != source_module and source_module.lower() not in obs["source_name"].lower():
            continue
        if entity_id is not None and obs["entity_id"] != entity_id:
            continue
        if precision_level and obs["precision_level"] != precision_level:
            continue
        if verification == "verified_direct" and not obs["is_direct"]:
            continue
        if verification == "inferred" and obs["is_direct"]:
            continue
        if location_role and obs["location_role"] != location_role:
            continue
        if dt_from or dt_to:
            obs_dt = _parse_dt(obs.get("observation_timestamp") or obs.get("collection_timestamp"))
            if obs_dt:
                if dt_from and obs_dt < dt_from:
                    continue
                if dt_to and obs_dt > dt_to:
                    continue
        filtered.append(obs)
    return filtered


def build_investigation_map_intelligence(
    db: Session,
    investigation: Investigation,
    *,
    min_score: int = 0,
    confidence_level: str | None = None,
    source_module: str | None = None,
    entity_id: int | None = None,
    precision_level: str | None = None,
    verification: str | None = None,
    location_role: str | None = None,
    time_from: str | None = None,
    time_to: str | None = None,
    config: GeoScoringConfig = DEFAULT_GEO_SCORING_CONFIG,
) -> dict[str, Any]:
    """Compute complete Map Intelligence payload for an investigation."""
    all_observations, telecom_context = extract_geographic_intelligence(db, investigation, config=config)
    contradictions = db.query(Contradiction).filter_by(investigation_id=investigation.id).all()

    filtered_obs = _apply_filters(
        all_observations,
        source_module=source_module,
        entity_id=entity_id,
        precision_level=precision_level,
        verification=verification,
        location_role=location_role,
        time_from=time_from,
        time_to=time_to,
    )

    areas = _score_and_cluster_areas(filtered_obs, contradictions, config)
    if min_score > 0:
        areas = [a for a in areas if a["support_score"] >= min_score]
    if confidence_level:
        areas = [a for a in areas if a["confidence_level"] == confidence_level]

    visible_obs = [o for a in areas for o in a["observations"]]
    mapped_areas = [a for a in areas if a["lat"] is not None and a["lon"] is not None]
    unmapped_findings = [o for o in visible_obs if o["lat"] is None or o["lon"] is None]
    clusters = _build_admin_clusters(mapped_areas, config)
    temporal = _build_temporal_intelligence(visible_obs, areas)
    summary_obj = _build_deterministic_geo_summary(
        investigation, areas, visible_obs, unmapped_findings, telecom_context, temporal,
    )

    # Heatmap points weighted by distinct independent support (never duplicate counts!)
    heatmap_points = [
        {
            "area_id": a["area_id"],
            "label": a["label"],
            "lat": a["lat"],
            "lon": a["lon"],
            "intensity": round(max(0.15, min(1.0, a["support_score"] / 100.0)), 3),
            "independent_sources": a["independent_source_count"],
            "support_score": a["support_score"],
        }
        for a in mapped_areas
    ]

    distinct_independent = sorted({g for a in areas for g in a.get("supporting_source_groups", [])})
    avg_score = round(sum(a["support_score"] for a in areas) / len(areas), 1) if areas else 0.0
    strongest = areas[0] if areas else None
    contradictory_count = sum(1 for o in visible_obs if o.get("is_contradicted"))
    collapsed_dups_total = sum(a["collapsed_duplicate_count"] for a in areas)

    return {
        "investigation": {
            "id": investigation.id,
            "public_id": investigation.public_id,
            "title": investigation.title,
            "target": investigation.target,
            "target_type": investigation.target_type,
        },
        "score_methodology_note": "Heuristic Geographic Evidence Support Score (0-100), not a statistically calibrated probability.",
        "summary_metrics": {
            "total_observations": len(visible_obs),
            "mapped_observations": sum(1 for o in visible_obs if o["lat"] is not None and o["lon"] is not None),
            "unique_areas": len(areas),
            "mapped_areas": len(mapped_areas),
            "independent_sources": len(distinct_independent),
            "strongest_location": {
                "area_id": strongest["area_id"],
                "label": strongest["label"],
                "support_score": strongest["support_score"],
                "confidence_level": strongest["confidence_level"],
                "confidence_label": strongest["confidence_label"],
                "lat": strongest["lat"],
                "lon": strongest["lon"],
            } if strongest else None,
            "average_support_score": avg_score,
            "contradictory_observations": contradictory_count,
            "unmapped_findings_count": len(unmapped_findings),
            "telecom_context_count": len(telecom_context),
            "collapsed_duplicates_count": collapsed_dups_total,
        },
        "areas": areas,
        "clusters": clusters,
        "heatmap_points": heatmap_points,
        "observations": visible_obs,
        "unmapped_findings": unmapped_findings,
        "telecom_context": telecom_context,
        "timeline": temporal,
        "intelligence_summary": summary_obj,
        "available_filters": {
            "sources": sorted({o["module_id"] for o in all_observations}),
            "entities": [
                {"id": eid, "label": elabel, "type": etype}
                for eid, elabel, etype in sorted(
                    {(o["entity_id"], o["entity_label"], o["entity_type"]) for o in all_observations if o["entity_id"] is not None},
                    key=lambda t: str(t[0]),
                )
            ],
            "precision_levels": sorted({o["precision_level"] for o in all_observations}),
            "location_roles": sorted({o["location_role"] for o in all_observations}),
        },
        "map_config": {
            "tile_url": settings.map_tile_url,
            "tile_attribution": settings.map_tile_attribution,
            "tile_max_zoom": settings.map_tile_max_zoom,
            "geocoding_provider": settings.geocoding_provider,
            "requires_paid_api_key": False,
        },
    }


def generate_ai_geo_summary(db: Session, investigation: Investigation) -> dict[str, Any]:
    """Optionally enrich GEOGRAPHIC INTELLIGENCE SUMMARY using configured LLM without altering deterministic metrics."""
    payload = build_investigation_map_intelligence(db, investigation)
    summary_data = payload["intelligence_summary"]
    prompt_payload = {
        "investigation": payload["investigation"],
        "summary_metrics": payload["summary_metrics"],
        "strongest_regions": summary_data["strongest_regions"],
        "approximate_observations": summary_data["approximate_observations"][:6],
        "contradictions": summary_data["contradictions"][:5],
        "temporal_shifts": summary_data["temporal_shifts"][:5],
        "unmapped_findings_count": summary_data["unmapped_findings_count"],
        "telecom_context_count": summary_data["telecom_context_count"],
    }
    prompt = (
        "Write a concise GEOGRAPHIC INTELLIGENCE SUMMARY (4-6 bullet points) strictly from the deterministic JSON below. "
        "Rules: (1) Never invent coordinates, scores, or new sources; (2) Label all conclusions as hypotheses; "
        "(3) Explicitly distinguish verified/direct evidence from approximate IP/network locations and historical records; "
        "(4) Note contradictions and next verification steps.\n\n"
        f"{json.dumps(prompt_payload, ensure_ascii=False)}"
    )
    llm_res = _call_configured_llm(prompt)
    if llm_res:
        text, provider = llm_res
        return {
            "investigation_id": investigation.id,
            "provider": provider,
            "ai_narrative": text,
            "deterministic_summary": summary_data,
        }
    return {
        "investigation_id": investigation.id,
        "provider": "deterministic-geo-engine",
        "ai_narrative": summary_data["narrative"],
        "deterministic_summary": summary_data,
    }
