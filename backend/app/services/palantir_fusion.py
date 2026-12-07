"""Palantir-Style Multi-INT OSINT Fusion Dossier (GEOINT + SOCMINT + CYBINT + Chronolocation)."""
from __future__ import annotations

import json
from typing import Any
from sqlalchemy.orm import Session

from app.models import Contradiction, Entity, Evidence, Hypothesis, Investigation, Relationship
from app.services.image_geolocation import analyze_image2location, timezone_to_longitude_band
from app.services.probability import probability_assessment


def _safe_json(raw: str | None) -> dict[str, Any]:
    try:
        v = json.loads(raw or "{}")
        return v if isinstance(v, dict) else {}
    except json.JSONDecodeError:
        return {}


def _safe_list(raw: str | None) -> list[Any]:
    try:
        v = json.loads(raw or "[]")
        return v if isinstance(v, list) else []
    except json.JSONDecodeError:
        return []


def build_palantir_fusion_dossier(db: Session, inv: Investigation) -> dict[str, Any]:
    """Synthesize multi-source evidence into Palantir-style Multi-INT links, geo-anomalies & next pivots."""
    entities = db.query(Entity).filter_by(investigation_id=inv.id).all()
    relationships = db.query(Relationship).filter_by(investigation_id=inv.id).all()
    evidences = db.query(Evidence).filter_by(investigation_id=inv.id).all()
    contradictions = db.query(Contradiction).filter_by(investigation_id=inv.id).all()
    hypotheses = db.query(Hypothesis).filter_by(investigation_id=inv.id).all()

    ent_by_id = {e.id: e for e in entities}

    geoint_entities = [e for e in entities if e.entity_type in ("image", "location", "device")]
    socmint_entities = [e for e in entities if e.entity_type in ("person", "username", "social_profile", "email", "phone")]
    cybint_entities = [e for e in entities if e.entity_type in ("domain", "subdomain", "ip", "asn", "app", "url", "hash", "cert", "breach", "vulnerability")]

    # Multi-source corroborated links ranked by source_count + confidence
    ranked_links: list[dict[str, Any]] = []
    for r in relationships:
        s_ent = ent_by_id.get(r.source_entity_id)
        t_ent = ent_by_id.get(r.target_entity_id)
        if not s_ent or not t_ent:
            continue
        ev_ids = _safe_list(r.evidence_ids_json)
        prob = probability_assessment(r.confidence, source_count=max(1, len(ev_ids)), verification_status=r.verification_status)
        ranked_links.append({
            "id": r.id,
            "source": s_ent.value,
            "source_type": s_ent.entity_type,
            "relationship": r.relationship_type,
            "target": t_ent.value,
            "target_type": t_ent.entity_type,
            "confidence": prob["probability"],
            "probability_label": prob["probability_label"],
            "probability_level": prob["probability_level"],
            "evidence_ids": [f"E{eid}" for eid in ev_ids],
            "explanation": r.explanation,
        })
    ranked_links.sort(key=lambda item: (item["confidence"], len(item["evidence_ids"])), reverse=True)

    # Geo-temporal anomaly & impossible timezone check
    anomalies: list[dict[str, Any]] = []
    tz_offsets: list[tuple[str, dict[str, Any], int | None]] = []
    coords: list[tuple[str, float, float]] = []
    for e in entities:
        d = _safe_json(e.data_json)
        if e.entity_type == "image":
            off = str((d.get("exif") or {}).get("OffsetTimeOriginal") or "")
            band = timezone_to_longitude_band(off)
            if band:
                tz_offsets.append((e.label, band, e.id))
            gps = d.get("gps") or {}
            if gps.get("lat") is not None and gps.get("lon") is not None:
                coords.append((e.label, float(gps["lat"]), float(gps["lon"])))
        elif e.entity_type == "location" and d.get("lat") is not None and d.get("lon") is not None:
            coords.append((e.value, float(d["lat"]), float(d["lon"])))

    for label, band, _eid in tz_offsets:
        for c_label, _lat, lon in coords:
            diff = abs(lon - band["central_longitude"])
            diff = min(diff, 360.0 - diff)
            if diff >= 50.0:
                anomalies.append({
                    "kind": "timezone_geo_mismatch",
                    "severity": "medium",
                    "summary": f"Image '{label}' EXIF timezone {band['offset']} ({band['central_longitude']}°) diverges by {round(diff, 1)}° from location '{c_label}' ({round(lon, 2)}°).",
                })

    for c in contradictions:
        anomalies.append({
            "kind": f"contradiction:{c.category}",
            "severity": c.severity,
            "summary": f"{c.title} — {c.explanation}",
        })

    # Lightweight cached Image2Location summary (external lookups disabled here for fast dashboard load)
    img2loc = analyze_image2location(db, inv, run_external_lookups=False, save_hypotheses=False)

    # Deep social engagement totals across collected evidence
    social_stats = {"platforms_extracted": 0, "posts": 0, "comments": 0, "reposts": 0}
    for ev in evidences:
        if ev.module_id == "social.deep_extract":
            nd = _safe_json(ev.normalized_json)
            social_stats["platforms_extracted"] += int(nd.get("platforms_extracted") or 0)
            social_stats["posts"] += int(nd.get("total_posts_extracted") or 0)
            social_stats["comments"] += int(nd.get("total_comments_extracted") or 0)
            social_stats["reposts"] += int(nd.get("total_reposts_extracted") or 0)

    next_best_actions: list[dict[str, str]] = []
    if geoint_entities and not img2loc["forensics"]["has_exif_gps"]:
        next_best_actions.append({
            "priority": "high",
            "title": "Run interactive Image2Location clue fusion",
            "detail": "Image EXIF GPS is absent; open Pictures & Geo -> Image2Location Workbench to supply sign text, landmark, language, or shadow azimuth clues.",
        })
    if socmint_entities and social_stats["platforms_extracted"] == 0:
        next_best_actions.append({
            "priority": "high",
            "title": "Run social.deep_extract on discovered usernames",
            "detail": "Extract public posts, likes/reactions, comments, shares, reposts, hashtags, and external bio links across TikTok, Instagram, Bluesky, Reddit, Mastodon, and Dev.to.",
        })
    if cybint_entities:
        next_best_actions.append({
            "priority": "medium",
            "title": "Correlate domain/app links via SpiderDAL & GHDB Dorks",
            "detail": "Cross-check google.assetlinks and dorks.osint_search to discover linked Play Store APK certs and public Drive/Docs mentions.",
        })

    return {
        "investigation": {"id": inv.id, "title": inv.title, "target": inv.target, "target_type": inv.target_type},
        "disciplines": {
            "geoint_imint_count": len(geoint_entities),
            "socmint_humint_count": len(socmint_entities),
            "cybint_techint_count": len(cybint_entities),
            "evidence_count": len(evidences),
            "hypotheses_count": len(hypotheses),
            "social_engagement": social_stats,
        },
        "ranked_links": ranked_links[:30],
        "anomalies": anomalies,
        "image2location_preview": img2loc,
        "next_best_actions": next_best_actions,
    }
