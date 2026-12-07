"""Evidence-First Image2Location & Multi-Signal Geo-Fusion Engine.

Combines deterministic EXIF/XMP/IPTC telemetry, timezone meridian constraints, solar/shadow
chronolocation math, OpenStreetMap Nominatim/Overpass & Wikipedia GeoSearch, linked OSINT entities
(social locations, phone dial codes, domains), contradiction checks, and calibrated confidence scoring.
"""
from __future__ import annotations

from datetime import datetime
import json
import math
import re
from typing import Any
from urllib.parse import quote
from sqlalchemy.orm import Session

from app.collectors.safe_http import SafeFetchError, safe_http_get
from app.models import Contradiction, Entity, Evidence, Hypothesis, Investigation
from app.services.probability import probability_assessment

NOMINATIM_UA = {"User-Agent": "ARGUS-OSINT-Research/2.0", "Accept": "application/json"}
TZ_RE = re.compile(r"^([+-])(\d{2}):?(\d{2})$")

PHONE_COUNTRY_HINTS: tuple[tuple[str, str, str], ...] = (
    ("+1", "US/CA", "North America"),
    ("+44", "GB", "United Kingdom"),
    ("+33", "FR", "France"),
    ("+49", "DE", "Germany"),
    ("+34", "ES", "Spain"),
    ("+39", "IT", "Italy"),
    ("+81", "JP", "Japan"),
    ("+82", "KR", "South Korea"),
    ("+61", "AU", "Australia"),
    ("+55", "BR", "Brazil"),
    ("+91", "IN", "India"),
)


def _safe_json(raw: str | None) -> dict[str, Any]:
    try:
        v = json.loads(raw or "{}")
        return v if isinstance(v, dict) else {}
    except json.JSONDecodeError:
        return {}


def timezone_to_longitude_band(offset_str: str) -> dict[str, Any] | None:
    """Convert EXIF OffsetTime ('+09:00', '-05:00') into an approximate solar meridian band."""
    m = TZ_RE.match((offset_str or "").strip())
    if not m:
        return None
    sign = 1 if m.group(1) == "+" else -1
    hours = sign * (int(m.group(2)) + int(m.group(3)) / 60.0)
    central_lon = round(hours * 15.0, 2)
    return {
        "offset": offset_str.strip(),
        "offset_hours": round(hours, 2),
        "central_longitude": central_lon,
        "band_min_lon": max(-180.0, round(central_lon - 22.5, 2)),
        "band_max_lon": min(180.0, round(central_lon + 22.5, 2)),
        "explanation": f"EXIF timezone offset {offset_str.strip()} aligns within ±22.5° around longitude {central_lon}°.",
    }


def estimate_solar_chronolocation(
    timestamp_iso: str = "",
    shadow_azimuth_deg: float | None = None,
    shadow_ratio: float | None = None,
) -> dict[str, Any] | None:
    """Compute astronomical solar elevation, declination, and hemisphere/latitude constraints."""
    if not timestamp_iso and shadow_azimuth_deg is None and shadow_ratio is None:
        return None
    out: dict[str, Any] = {}
    declination_deg = 0.0
    if timestamp_iso:
        try:
            dt = datetime.fromisoformat(timestamp_iso.replace("Z", "+00:00").replace(":", "-", 2) if "T" not in timestamp_iso and timestamp_iso.count(":") >= 4 else timestamp_iso.replace("Z", "+00:00"))
            doy = dt.timetuple().tm_yday
            declination_deg = round(23.44 * math.sin(math.radians((360.0 / 365.0) * (doy - 81))), 2)
            out["day_of_year"] = doy
            out["solar_declination_deg"] = declination_deg
            out["utc_or_local_hour"] = round(dt.hour + dt.minute / 60.0, 2)
        except ValueError:
            pass

    if shadow_ratio is not None and shadow_ratio > 0:
        elev_deg = round(math.degrees(math.atan(1.0 / shadow_ratio)), 2)
        out["solar_elevation_deg"] = elev_deg
        # Noon approximation |lat - declination| ~= 90 - elev -> upper/lower geometric envelope
        zenith_deg = 90.0 - elev_deg
        band_a = round(max(-89.0, min(89.0, declination_deg + zenith_deg)), 2)
        band_b = round(max(-89.0, min(89.0, declination_deg - zenith_deg)), 2)
        out["noon_latitude_envelope"] = [min(band_a, band_b), max(band_a, band_b)]

    if shadow_azimuth_deg is not None:
        sun_az = (shadow_azimuth_deg + 180.0) % 360.0
        out["estimated_sun_azimuth_deg"] = round(sun_az, 1)
        if 105.0 <= sun_az <= 255.0:
            out["likely_hemisphere"] = "Northern Hemisphere / north of solar sub-point"
        elif sun_az <= 75.0 or sun_az >= 285.0:
            out["likely_hemisphere"] = "Southern Hemisphere / south of solar sub-point"
        else:
            out["likely_hemisphere"] = "East-West solar arc (requires exact UTC time to separate hemisphere)"

    return out or None


def reverse_geocode_nominatim(lat: float, lon: float) -> dict[str, Any] | None:
    try:
        st, _, body = safe_http_get(
            f"https://nominatim.openstreetmap.org/reverse?format=jsonv2&lat={lat}&lon={lon}&addressdetails=1",
            NOMINATIM_UA,
        )
        if st == 200:
            return json.loads(body.decode("utf-8", errors="replace"))
    except (SafeFetchError, json.JSONDecodeError):
        pass
    return None


def search_nominatim_candidates(query: str, limit: int = 4) -> list[dict[str, Any]]:
    q = query.strip()
    if len(q) < 2:
        return []
    try:
        st, _, body = safe_http_get(
            f"https://nominatim.openstreetmap.org/search?format=jsonv2&q={quote(q)}&addressdetails=1&limit={limit}",
            NOMINATIM_UA,
        )
        if st == 200:
            rows = json.loads(body.decode("utf-8", errors="replace"))
            return rows if isinstance(rows, list) else []
    except (SafeFetchError, json.JSONDecodeError):
        pass
    return []


def wikipedia_geosearch_nearby(lat: float | None = None, lon: float | None = None, query: str = "") -> list[dict[str, Any]]:
    try:
        if lat is not None and lon is not None:
            url = f"https://en.wikipedia.org/w/api.php?action=query&list=geosearch&gscoord={lat}|{lon}&gsradius=1500&gslimit=5&format=json"
        elif query.strip():
            url = f"https://en.wikipedia.org/w/api.php?action=query&list=search&srsearch={quote(query.strip())}&srlimit=3&format=json"
        else:
            return []
        st, _, body = safe_http_get(url, {"Accept": "application/json", "User-Agent": "ARGUS-OSINT/2.0"})
        if st == 200:
            data = json.loads(body.decode("utf-8", errors="replace")).get("query") or {}
            return data.get("geosearch") or data.get("search") or []
    except (SafeFetchError, json.JSONDecodeError):
        pass
    return []


def _geo_verification_links(lat: float | None, lon: float | None, label: str = "") -> dict[str, str]:
    links: dict[str, str] = {}
    if lat is not None and lon is not None:
        links["osm"] = f"https://www.openstreetmap.org/?mlat={lat}&mlon={lon}#map=17/{lat}/{lon}"
        links["google_street_view"] = f"https://www.google.com/maps/@?api=1&map_action=pano&viewpoint={lat},{lon}"
        links["mapillary"] = f"https://www.mapillary.com/app/?lat={lat}&lng={lon}&z=17"
        links["suncalc"] = f"https://suncalc.org/#/{lat},{lon},17/null/null/1"
        links["overpass_turbo"] = f"https://overpass-turbo.eu/?Q={quote(f'[out:json];nwr(around:120,{lat},{lon});out center;')}"
    if label:
        links["google_dork"] = f"https://www.google.com/search?q={quote(label)}"
    return links


def analyze_image2location(
    db: Session,
    inv: Investigation,
    *,
    image_entity_id: int | None = None,
    clues: dict[str, Any] | None = None,
    run_external_lookups: bool = True,
    save_hypotheses: bool = False,
) -> dict[str, Any]:
    """Run Palantir-grade multi-signal Image2Location analysis anchored in investigation evidence."""
    clues = clues or {}
    entities = db.query(Entity).filter_by(investigation_id=inv.id).all()
    evidences = db.query(Evidence).filter_by(investigation_id=inv.id).all()
    contradictions = db.query(Contradiction).filter_by(investigation_id=inv.id).all()

    image_entities = [e for e in entities if e.entity_type == "image"]
    target_image = None
    if image_entity_id is not None:
        target_image = next((e for e in image_entities if e.id == image_entity_id), None)
    if target_image is None and image_entities:
        target_image = image_entities[0]

    location_entities = [e for e in entities if e.entity_type == "location"]
    phone_entities = [e for e in entities if e.entity_type == "phone"]

    # Collect matching evidence IDs & raw image telemetry
    ev_by_ent: dict[int, list[Evidence]] = {}
    for ev in evidences:
        if ev.entity_id:
            ev_by_ent.setdefault(ev.entity_id, []).append(ev)

    img_data = _safe_json(target_image.data_json) if target_image else {}
    exif = img_data.get("exif") or {}
    xmp = img_data.get("xmp") or {}
    gps = img_data.get("gps") or {}
    img_ev_ids = [ev.id for ev in ev_by_ent.get(target_image.id, [])] if target_image else []
    if not img_ev_ids:
        img_ev_ids = [ev.id for ev in evidences if ev.module_id == "image.metadata"][:4]

    offset_str = str(exif.get("OffsetTimeOriginal") or exif.get("OffsetTime") or "").strip()
    captured_ts = str(clues.get("captured_at_iso") or exif.get("DateTimeOriginal") or exif.get("DateTime") or "").strip()
    tz_band = timezone_to_longitude_band(offset_str)
    solar_info = estimate_solar_chronolocation(
        captured_ts,
        shadow_azimuth_deg=float(clues["shadow_azimuth_deg"]) if clues.get("shadow_azimuth_deg") not in (None, "") else None,
        shadow_ratio=float(clues["shadow_ratio"]) if clues.get("shadow_ratio") not in (None, "") else None,
    )

    phone_priors: list[str] = []
    for pe in phone_entities:
        for prefix, iso, cname in PHONE_COUNTRY_HINTS:
            if pe.value.startswith(prefix):
                phone_priors.append(f"{cname} ({iso} via {pe.value})")

    candidates: list[dict[str, Any]] = []
    seen_coords: list[tuple[float, float]] = []

    def add_candidate(
        *,
        label: str,
        lat: float | None,
        lon: float | None,
        radius_m: int,
        base_score: float,
        source_kind: str,
        verification_status: str,
        signals: list[str],
        supporting_ev_ids: list[int],
        country: str = "",
        nearby_landmarks: list[str] | None = None,
    ) -> None:
        score = base_score
        contras: list[str] = []
        if lat is not None and lon is not None and tz_band is not None:
            # Check timezone longitudinal alignment (allow wide geopolitical tolerance +/- 35 deg)
            diff = abs(lon - tz_band["central_longitude"])
            diff = min(diff, 360.0 - diff)
            if diff <= 30.0:
                score = min(0.99, score + 0.05)
                signals.append(f"Matches EXIF timezone {tz_band['offset']} meridian ({tz_band['central_longitude']}°)")
            elif diff >= 50.0 and source_kind != "exif_gps":
                score = max(0.08, score - 0.28)
                contras.append(f"Candidate longitude {round(lon, 1)}° conflicts with image EXIF timezone {tz_band['offset']} (~{tz_band['central_longitude']}°).")

        # Cross-source corroboration against existing location entities
        loc_matches = [le for le in location_entities if label.lower()[:12] in le.value.lower() or (country and country.lower() in le.value.lower())]
        if loc_matches:
            score = min(0.99, score + 0.07)
            signals.append(f"Corroborated by {len(loc_matches)} investigation location entity record(s)")

        prob = probability_assessment(
            score,
            source_count=max(1, len(signals)),
            verification_status=verification_status,
            contradictions_count=len(contras),
            extra_factors=signals,
        )
        candidates.append({
            "label": label,
            "lat": round(lat, 6) if lat is not None else None,
            "lon": round(lon, 6) if lon is not None else None,
            "radius_m": radius_m,
            "country": country,
            "source_kind": source_kind,
            "confidence": prob["probability"],
            **prob,
            "signals": signals,
            "contradicting_signals": contras,
            "supporting_evidence_ids": sorted(set(supporting_ev_ids)),
            "nearby_landmarks": nearby_landmarks or [],
            "verification_links": _geo_verification_links(lat, lon, label),
        })
        if lat is not None and lon is not None:
            seen_coords.append((lat, lon))

    # 1. Exact EXIF / XMP Drone GPS coordinates
    if gps.get("lat") is not None and gps.get("lon") is not None:
        lat_f, lon_f = float(gps["lat"]), float(gps["lon"])
        rev = reverse_geocode_nominatim(lat_f, lon_f) if run_external_lookups else None
        nearby = wikipedia_geosearch_nearby(lat_f, lon_f) if run_external_lookups else []
        disp = (rev or {}).get("display_name") or f"GPS ({lat_f}, {lon_f})"
        country = (((rev or {}).get("address") or {}).get("country") or "")
        sigs = ["Embedded EXIF/XMP GPS coordinates directly observed in image binary"]
        if gps.get("bearing_deg") is not None:
            sigs.append(f"Camera compass bearing GPSImgDirection={gps['bearing_deg']}°")
        if gps.get("accuracy_m") is not None:
            sigs.append(f"Reported horizontal error ±{gps['accuracy_m']}m")
        if nearby:
            sigs.append(f"Wikipedia GeoSearch matched {len(nearby)} landmark(s) within 1.5km")
        add_candidate(
            label=disp,
            lat=lat_f,
            lon=lon_f,
            radius_m=int(gps.get("accuracy_m") or 25),
            base_score=0.96,
            source_kind="exif_gps",
            verification_status="directly_observed",
            signals=sigs,
            supporting_ev_ids=img_ev_ids,
            country=country,
            nearby_landmarks=[str(n.get("title") or "") for n in nearby if n.get("title")],
        )

    # 2. Embedded XMP/IPTC city/country tags
    xmp_place = ", ".join(x for x in (xmp.get("sublocation"), xmp.get("city"), xmp.get("state"), xmp.get("country")) if x)
    if xmp_place:
        hits = search_nominatim_candidates(xmp_place, limit=2) if run_external_lookups else []
        lat_v = float(hits[0]["lat"]) if hits else None
        lon_v = float(hits[0]["lon"]) if hits else None
        add_candidate(
            label=xmp_place,
            lat=lat_v,
            lon=lon_v,
            radius_m=5000,
            base_score=0.84,
            source_kind="xmp_iptc_tag",
            verification_status="directly_observed",
            signals=[f"Embedded XMP/IPTC location tags ({xmp_place})"],
            supporting_ev_ids=img_ev_ids,
            country=xmp.get("country", ""),
        )

    # 3. User visual / OSINT clues (sign text, landmark, city/country hint)
    clue_parts = [str(clues.get(k) or "").strip() for k in ("landmark", "sign_text", "city_hint", "country_hint") if str(clues.get(k) or "").strip()]
    if clue_parts and run_external_lookups:
        clue_query = ", ".join(clue_parts[:3])
        hits = search_nominatim_candidates(clue_query, limit=3)
        for idx, hit in enumerate(hits):
            lat_v, lon_v = float(hit["lat"]), float(hit["lon"])
            if any(abs(lat_v - sx) < 0.002 and abs(lon_v - sy) < 0.002 for sx, sy in seen_coords):
                continue
            addr = hit.get("address") or {}
            add_candidate(
                label=str(hit.get("display_name") or clue_query),
                lat=lat_v,
                lon=lon_v,
                radius_m=1500 if idx == 0 else 4000,
                base_score=max(0.45, 0.72 - idx * 0.12),
                source_kind="visual_clue_nominatim",
                verification_status="inferred",
                signals=[f"OpenStreetMap Nominatim matched visual/OSINT clue '{clue_query}' (rank #{idx + 1})"],
                supporting_ev_ids=img_ev_ids,
                country=str(addr.get("country") or ""),
            )

    # 4. Existing non-coordinate location entities from social/WHOIS/GitHub OSINT
    for le in location_entities[:5]:
        ldata = _safe_json(le.data_json)
        if ldata.get("lat") is not None and ldata.get("lon") is not None:
            lat_v, lon_v = float(ldata["lat"]), float(ldata["lon"])
            if any(abs(lat_v - sx) < 0.002 and abs(lon_v - sy) < 0.002 for sx, sy in seen_coords):
                continue
            add_candidate(
                label=le.label or le.value,
                lat=lat_v,
                lon=lon_v,
                radius_m=500,
                base_score=min(0.92, float(le.confidence or 0.75)),
                source_kind="osint_location_entity",
                verification_status="third_party_reported",
                signals=[f"Investigation location entity '{le.value}'"],
                supporting_ev_ids=[ev.id for ev in ev_by_ent.get(le.id, [])] or img_ev_ids,
            )
        elif run_external_lookups and len(le.value.strip()) >= 3 and not any(c["label"].lower() == le.value.lower() for c in candidates):
            hits = search_nominatim_candidates(le.value, limit=1)
            if hits:
                addr = hits[0].get("address") or {}
                add_candidate(
                    label=str(hits[0].get("display_name") or le.value),
                    lat=float(hits[0]["lat"]),
                    lon=float(hits[0]["lon"]),
                    radius_m=15000,
                    base_score=0.58,
                    source_kind="social_geo_corroboration",
                    verification_status="third_party_reported",
                    signals=[f"Geocoded linked profile/WHOIS location '{le.value}'"],
                    supporting_ev_ids=[ev.id for ev in ev_by_ent.get(le.id, [])],
                    country=str(addr.get("country") or ""),
                )

    candidates.sort(key=lambda c: c["confidence"], reverse=True)
    for idx, c in enumerate(candidates, 1):
        c["rank"] = idx

    # Build AI-assisted next-step suggestions (explicitly advisory, never asserted as fact)
    ai_suggestions: list[str] = []
    if not gps:
        ai_suggestions.append("EXIF GPS was stripped (typical for social/messaging uploads). Check reverse-image engines (Yandex/Google Lens/Bing) and inspect any background shop signs, road markings, or utility poles.")
    if exif.get("Model") or exif.get("LensModel"):
        ai_suggestions.append(f"Use camera signature ({exif.get('Make', '')} {exif.get('Model', '')}) + focal length ({exif.get('FocalLengthIn35mmFilm', 'n/a')}) to verify perspective depth when comparing candidate Street View angles.")
    if tz_band and not gps:
        ai_suggestions.append(f"Image EXIF OffsetTime {tz_band['offset']} restricts likely capture longitude to ~{tz_band['band_min_lon']}° .. {tz_band['band_max_lon']}° — prioritize cities inside that UTC band.")
    if solar_info and solar_info.get("estimated_sun_azimuth_deg") is not None:
        ai_suggestions.append(f"Cross-check shadow geometry (Sun azimuth ~{solar_info['estimated_sun_azimuth_deg']}°) in SunCalc at your top candidate coordinates.")
    if phone_priors:
        ai_suggestions.append(f"Corroborate regional country priors derived from investigation phone prefixes: {', '.join(phone_priors)}.")

    saved_hypothesis_ids: list[int] = []
    if save_hypotheses and candidates:
        for cand in candidates[:3]:
            title = f"Image2Location Candidate #{cand['rank']}: {cand['label'][:120]}"
            existing = db.query(Hypothesis).filter_by(investigation_id=inv.id, title=title).first()
            if not existing:
                row = Hypothesis(
                    investigation_id=inv.id,
                    title=title,
                    description=(
                        f"Lat/Lon: {cand['lat']}, {cand['lon']} (radius ~{cand['radius_m']}m). "
                        f"Signals: {'; '.join(cand['signals'])}. "
                        f"{'Contradictions: ' + '; '.join(cand['contradicting_signals']) if cand['contradicting_signals'] else ''}"
                    ).strip(),
                    hypothesis_type="geolocation",
                    confidence=cand["confidence"],
                    supporting_evidence_ids_json=json.dumps(cand["supporting_evidence_ids"]),
                    contradictory_evidence_ids_json=json.dumps([c.id for c in contradictions[:5]]),
                    assumptions_json=json.dumps(["Geolocation candidates combine public OSINT/telemetry clues and require Street View / satellite visual confirmation."]),
                    missing_evidence_json=json.dumps(ai_suggestions[:3]),
                    recommended_steps_json=json.dumps([cand["verification_links"]]),
                    status="active",
                    generated_by="image2location_engine",
                )
                db.add(row)
                db.flush()
                saved_hypothesis_ids.append(row.id)
        db.commit()

    return {
        "investigation_id": inv.id,
        "image_entity": {
            "id": target_image.id,
            "label": target_image.label,
            "value": target_image.value,
            "camera": f"{exif.get('Make', '')} {exif.get('Model', '')}".strip(),
            "software": exif.get("Software") or xmp.get("creator_tool") or "",
            "captured_at": captured_ts,
            "reverse_search": img_data.get("reverse_search") or {},
        } if target_image else None,
        "forensics": {
            "has_exif_gps": bool(gps),
            "timezone_meridian_band": tz_band,
            "solar_chronolocation": solar_info,
            "xmp_iptc_tags": xmp,
            "phone_country_priors": phone_priors,
        },
        "candidates": candidates,
        "ai_suggestions": ai_suggestions,
        "saved_hypothesis_ids": saved_hypothesis_ids,
    }
