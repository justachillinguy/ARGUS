"""Probabilistic multi-signal entity resolution engine.

Never silently merges entities solely because values look similar; instead produces
explainable, confidence-scored, reversible EntityResolution hypotheses with
supporting and conflicting signals.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from sqlalchemy.orm import Session

from app.models import Entity, EntityResolution, Evidence, Investigation
from app.services.probability import probability_assessment


SHARED_HOSTING_KEYWORDS = (
    "cloudflare", "akamai", "fastly", "cloudfront", "amazon", "aws",
    "google cloud", "azure", "digitalocean", "hetzner", "ovh", "linode",
)


def _safe_json(raw: str | None) -> dict:
    try:
        parsed = json.loads(raw or "{}")
        return parsed if isinstance(parsed, dict) else {}
    except json.JSONDecodeError:
        return {}


def _safe_list(raw: str | None) -> list:
    try:
        parsed = json.loads(raw or "[]")
        return parsed if isinstance(parsed, list) else []
    except json.JSONDecodeError:
        return []


def _hamming_hex(a: str, b: str) -> int | None:
    if not a or not b or len(a) != len(b):
        return None
    try:
        return (int(a, 16) ^ int(b, 16)).bit_count()
    except ValueError:
        return None


def _apex_domain(host: str) -> str:
    parts = [p for p in host.strip().lower().rstrip(".").split(".") if p]
    if len(parts) <= 2:
        return ".".join(parts)
    if len(parts[-1]) == 2 and parts[-2] in {"co", "com", "org", "net", "gov", "edu", "ac"} and len(parts) >= 3:
        return ".".join(parts[-3:])
    return ".".join(parts[-2:])


def _token_jaccard(a: str, b: str) -> float:
    ta = {t for t in re.split(r"[^a-z0-9]+", a.lower()) if len(t) > 1}
    tb = {t for t in re.split(r"[^a-z0-9]+", b.lower()) if len(t) > 1}
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta | tb)


def _classify_score(score: float, has_strong_conflict: bool) -> str:
    if has_strong_conflict and score < 0.72:
        return "contradicted_match"
    if score >= 0.88:
        return "confirmed_match"
    if score >= 0.72:
        return "strong_candidate"
    if score >= 0.50:
        return "possible_match"
    if score >= 0.30:
        return "weak_association"
    return "rejected_match"


def evaluate_entity_pair(src: Entity, dst: Entity, src_inv: Investigation, dst_inv: Investigation) -> dict | None:
    """Evaluate weighted independent signals between two entities."""
    if src.id == dst.id:
        return None
    s_data = _safe_json(src.data_json)
    d_data = _safe_json(dst.data_json)
    matching_signals: list[dict] = []
    conflicting_signals: list[dict] = []
    score = 0.0

    same_inv = src.investigation_id == dst.investigation_id

    # 1. Exact normalized match across investigations
    if not same_inv and src.entity_type == dst.entity_type and src.normalized_value == dst.normalized_value:
        matching_signals.append({"signal": "exact_normalized_match", "weight": 0.9, "detail": f"Identical {src.entity_type} '{src.normalized_value}'"})
        score += 0.90

    # 2. Domain <-> Subdomain structural hierarchy
    if {src.entity_type, dst.entity_type} <= {"domain", "subdomain"} and src.normalized_value != dst.normalized_value:
        if _apex_domain(src.normalized_value) == _apex_domain(dst.normalized_value):
            matching_signals.append({"signal": "shared_apex_domain", "weight": 0.62, "detail": f"Same apex domain '{_apex_domain(src.normalized_value)}'"})
            score += 0.62

    # 3. Email <-> Domain / Username
    if src.entity_type == "email" and dst.entity_type == "domain":
        dom = src.normalized_value.split("@", 1)[-1]
        if dom == dst.normalized_value:
            matching_signals.append({"signal": "email_domain_exact", "weight": 0.75, "detail": f"Email domain matches {dst.normalized_value}"})
            score += 0.75
    if src.entity_type == "email" and dst.entity_type == "username":
        local = src.normalized_value.split("@", 1)[0]
        if local == dst.normalized_value and len(local) >= 4:
            matching_signals.append({"signal": "email_localpart_handle", "weight": 0.56, "detail": f"Email local-part '{local}' matches username"})
            score += 0.56
            conflicting_signals.append({"signal": "common_localpart_caution", "weight": -0.05, "detail": "Identical local-parts across different providers do not guarantee common identity."})
            score -= 0.05

    # 4. Username <-> Social Profile handle match
    if {src.entity_type, dst.entity_type} == {"username", "social_profile"}:
        u_ent = src if src.entity_type == "username" else dst
        p_ent = dst if dst.entity_type == "social_profile" else src
        p_data = _safe_json(p_ent.data_json)
        handle = str(p_data.get("handle") or p_data.get("username") or "").strip().lower()
        if handle and handle == u_ent.normalized_value:
            matching_signals.append({"signal": "social_handle_match", "weight": 0.78, "detail": f"Profile handle '@{handle}' matches username"})
            score += 0.78
    elif not same_inv and src.entity_type == "social_profile" and dst.entity_type == "social_profile":
        sh = str(s_data.get("handle") or s_data.get("username") or "").strip().lower()
        dh = str(d_data.get("handle") or d_data.get("username") or "").strip().lower()
        if sh and sh == dh and src.normalized_value != dst.normalized_value:
            matching_signals.append({"signal": "cross_platform_handle", "weight": 0.68, "detail": f"Shared handle '@{sh}' across platforms"})
            score += 0.68

    # 5. Image cryptographic & perceptual hash comparison
    if src.entity_type == "image" and dst.entity_type == "image" and src.normalized_value != dst.normalized_value:
        sh = s_data.get("hashes") or {}
        dh = d_data.get("hashes") or {}
        if sh.get("sha256") and sh.get("sha256") == dh.get("sha256"):
            matching_signals.append({"signal": "image_sha256_exact", "weight": 0.96, "detail": "Exact cryptographic SHA-256 image match"})
            score += 0.96
        else:
            dist = _hamming_hex(str(sh.get("dhash") or ""), str(dh.get("dhash") or ""))
            if dist is not None and dist <= 8:
                w = round(max(0.55, 0.88 - dist * 0.04), 2)
                matching_signals.append({"signal": "image_dhash_similarity", "weight": w, "detail": f"Perceptual dHash Hamming distance={dist}"})
                score += w

    # 6. Organization / Person name variation matching (with anti-conflation)
    if src.entity_type == dst.entity_type and src.entity_type in {"organization", "person"} and src.normalized_value != dst.normalized_value:
        sim = _token_jaccard(src.normalized_value, dst.normalized_value)
        if sim >= 0.6:
            w = round(0.45 + 0.35 * sim, 2)
            matching_signals.append({"signal": "name_token_similarity", "weight": w, "detail": f"Token similarity={sim:.2f}"})
            score += w
            if len(src.normalized_value) < 6 or len(dst.normalized_value) < 6:
                conflicting_signals.append({"signal": "short_name_ambiguity", "weight": -0.18, "detail": "Short names carry higher homonym collision risk."})
                score -= 0.18

    # 7. Shared ASN / Hosting / Infrastructure (anti-conflation guardrail!)
    if src.entity_type == "asn" and dst.entity_type == "asn" and not same_inv and src.normalized_value == dst.normalized_value:
        low = src.normalized_value.lower() + " " + str(src.label or "").lower()
        if any(k in low for k in SHARED_HOSTING_KEYWORDS):
            conflicting_signals.append({"signal": "shared_cloud_cdn_asn", "weight": -0.35, "detail": "Shared CDN/cloud ASN does not imply shared ownership."})
            score -= 0.35

    if not matching_signals:
        return None

    # Temporal overlap bonus
    if src.first_seen and dst.last_seen:
        matching_signals.append({"signal": "temporal_coexistence", "weight": 0.05, "detail": "Observations coexist within workspace timeline"})
        score += 0.05

    final_score = round(max(0.0, min(0.99, score)), 3)
    if final_score < 0.30:
        return None

    has_strong_conflict = sum(abs(c["weight"]) for c in conflicting_signals) >= 0.30
    classification = _classify_score(final_score, has_strong_conflict)
    explanation_parts = [m["detail"] for m in matching_signals]
    if conflicting_signals:
        explanation_parts.append("Caveats: " + "; ".join(c["detail"] for c in conflicting_signals))

    return {
        "source_entity_id": src.id,
        "target_entity_id": dst.id,
        "target_investigation_id": dst.investigation_id,
        "classification": classification,
        "confidence": final_score,
        "matching_signals": matching_signals,
        "conflicting_signals": conflicting_signals,
        "evidence_count": max(1, (src.source_count or 1) + (dst.source_count or 1)),
        "source_reliability": round((src.confidence + dst.confidence) / 2.0, 3),
        "explanation": " | ".join(explanation_parts),
    }


def run_entity_resolution(db: Session, investigation: Investigation) -> list[EntityResolution]:
    """Compute and store explainable EntityResolution proposals within and across owner workspaces."""
    local_entities = db.query(Entity).filter_by(investigation_id=investigation.id).all()
    if not local_entities:
        return []

    if getattr(investigation, "is_hidden", False) or getattr(investigation, "exclude_from_correlation", False):
        owner_invs = [investigation]
    else:
        owner_invs = (
            db.query(Investigation)
            .filter(
                Investigation.owner_id == investigation.owner_id,
                ((Investigation.id == investigation.id) | (Investigation.is_hidden.is_(False) & Investigation.exclude_from_correlation.is_(False))),
            )
            .all()
        )
    inv_map = {inv.id: inv for inv in owner_invs}
    all_owner_entities = (
        db.query(Entity)
        .filter(Entity.investigation_id.in_(list(inv_map.keys())))
        .limit(400)
        .all()
    )

    existing = {
        (r.source_entity_id, r.target_entity_id): r
        for r in db.query(EntityResolution).filter_by(investigation_id=investigation.id).all()
    }

    created_or_updated: list[EntityResolution] = []
    seen_pairs: set[tuple[int, int]] = set()

    for src in local_entities:
        for dst in all_owner_entities:
            if src.id == dst.id:
                continue
            pair_key = (src.id, dst.id)
            rev_key = (dst.id, src.id)
            if pair_key in seen_pairs or (src.investigation_id == dst.investigation_id and rev_key in seen_pairs):
                continue
            seen_pairs.add(pair_key)

            proposal = evaluate_entity_pair(src, dst, investigation, inv_map[dst.investigation_id])
            if not proposal:
                continue

            row = existing.get(pair_key)
            if row:
                # Preserve analyst manual accept/reject decisions!
                if row.decision_state == "proposed":
                    row.classification = proposal["classification"]
                    row.confidence = proposal["confidence"]
                    row.matching_signals_json = json.dumps(proposal["matching_signals"], ensure_ascii=False)
                    row.conflicting_signals_json = json.dumps(proposal["conflicting_signals"], ensure_ascii=False)
                    row.evidence_count = proposal["evidence_count"]
                    row.source_reliability = proposal["source_reliability"]
                    row.explanation = proposal["explanation"]
                created_or_updated.append(row)
            else:
                row = EntityResolution(
                    owner_id=investigation.owner_id,
                    investigation_id=investigation.id,
                    source_entity_id=proposal["source_entity_id"],
                    target_entity_id=proposal["target_entity_id"],
                    target_investigation_id=proposal["target_investigation_id"],
                    classification=proposal["classification"],
                    confidence=proposal["confidence"],
                    matching_signals_json=json.dumps(proposal["matching_signals"], ensure_ascii=False),
                    conflicting_signals_json=json.dumps(proposal["conflicting_signals"], ensure_ascii=False),
                    evidence_count=proposal["evidence_count"],
                    source_reliability=proposal["source_reliability"],
                    explanation=proposal["explanation"],
                    decision_state="proposed",
                )
                db.add(row)
                db.flush()
                created_or_updated.append(row)

            if len(created_or_updated) >= 60:
                break
        if len(created_or_updated) >= 60:
            break

    db.commit()
    return created_or_updated


def serialize_resolution(row: EntityResolution, entity_by_id: dict[int, Entity], inv_by_id: dict[int, Investigation]) -> dict:
    src = entity_by_id.get(row.source_entity_id)
    dst = entity_by_id.get(row.target_entity_id)
    dst_inv = inv_by_id.get(row.target_investigation_id)
    prob = probability_assessment(row.confidence, source_count=row.evidence_count, verification_status="inferred")
    return {
        "id": row.id,
        "investigation_id": row.investigation_id,
        "source_entity": {"id": src.id, "type": src.entity_type, "value": src.value} if src else {"id": row.source_entity_id, "type": "unknown", "value": "?"},
        "target_entity": {"id": dst.id, "type": dst.entity_type, "value": dst.value} if dst else {"id": row.target_entity_id, "type": "unknown", "value": "?"},
        "target_investigation": {"id": dst_inv.id, "title": dst_inv.title} if dst_inv else {"id": row.target_investigation_id, "title": "Workspace"},
        "classification": row.classification,
        "confidence": row.confidence,
        **prob,
        "matching_signals": _safe_list(row.matching_signals_json),
        "conflicting_signals": _safe_list(row.conflicting_signals_json),
        "evidence_count": row.evidence_count,
        "source_reliability": row.source_reliability,
        "explanation": row.explanation,
        "decision_state": row.decision_state,
        "decided_at": row.decided_at.isoformat() if row.decided_at else None,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }
