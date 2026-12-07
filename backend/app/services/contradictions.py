"""Contradiction detection engine: preserves historical observations and surfaces conflicts explicitly."""
from __future__ import annotations

import json
from sqlalchemy.orm import Session

from app.models import Contradiction, Entity, Evidence, Investigation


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


def _upsert_contradiction(
    db: Session,
    investigation_id: int,
    category: str,
    title: str,
    explanation: str,
    claim_a: dict,
    claim_b: dict,
    evidence_ids: list[int],
    severity: str = "medium",
    entity_id: int | None = None,
) -> Contradiction:
    existing = (
        db.query(Contradiction)
        .filter_by(investigation_id=investigation_id, category=category, title=title)
        .first()
    )
    if existing:
        existing.explanation = explanation
        existing.claim_a_json = json.dumps(claim_a, ensure_ascii=False)
        existing.claim_b_json = json.dumps(claim_b, ensure_ascii=False)
        existing.evidence_ids_json = json.dumps(sorted(set(evidence_ids)))
        return existing

    row = Contradiction(
        investigation_id=investigation_id,
        entity_id=entity_id,
        category=category,
        severity=severity,
        title=title,
        explanation=explanation,
        claim_a_json=json.dumps(claim_a, ensure_ascii=False),
        claim_b_json=json.dumps(claim_b, ensure_ascii=False),
        evidence_ids_json=json.dumps(sorted(set(evidence_ids))),
        status="unresolved",
    )
    db.add(row)
    db.flush()
    return row


def detect_contradictions(db: Session, investigation: Investigation) -> list[Contradiction]:
    """Detect conflicting infrastructure, registration, identity, and historical observations."""
    evidence_rows = (
        db.query(Evidence)
        .filter_by(investigation_id=investigation.id)
        .order_by(Evidence.collected_at.asc())
        .all()
    )
    entities = db.query(Entity).filter_by(investigation_id=investigation.id).all()
    detected: list[Contradiction] = []

    # 1. Historical drift / conflicting observations within the same module+source_url
    by_mod_url: dict[tuple[str, str], list[Evidence]] = {}
    for ev in evidence_rows:
        by_mod_url.setdefault((ev.module_id, ev.source_url), []).append(ev)

    for (mod_id, src_url), group in by_mod_url.items():
        if len(group) < 2:
            continue
        hashes = {g.evidence_hash for g in group}
        if len(hashes) > 1:
            oldest, newest = group[0], group[-1]
            detected.append(_upsert_contradiction(
                db,
                investigation.id,
                category="historical_drift",
                title=f"Observation changed over time in {mod_id}",
                explanation=f"Source '{oldest.source_name}' returned different normalized observations between {oldest.collected_at.isoformat() if oldest.collected_at else 'earlier'} and {newest.collected_at.isoformat() if newest.collected_at else 'latest'} without overwriting prior evidence.",
                claim_a={"evidence_id": oldest.id, "collected_at": oldest.collected_at.isoformat() if oldest.collected_at else None, "summary": _safe_json(oldest.normalized_json)},
                claim_b={"evidence_id": newest.id, "collected_at": newest.collected_at.isoformat() if newest.collected_at else None, "summary": _safe_json(newest.normalized_json)},
                evidence_ids=[oldest.id, newest.id],
                severity="medium",
            ))

    # 2. Cross-source DNS NS vs RDAP NS mismatch
    dns_evs = [e for e in evidence_rows if e.module_id == "domain.dns"]
    rdap_evs = [e for e in evidence_rows if e.module_id == "domain.rdap"]
    if dns_evs and rdap_evs:
        dns_ns = {ns.lower().rstrip(".") for ns in (_safe_json(dns_evs[-1].normalized_json).get("NS") or [])}
        rdap_ns = {ns.lower().rstrip(".") for ns in (_safe_json(rdap_evs[-1].normalized_json).get("nameservers") or [])}
        if dns_ns and rdap_ns and dns_ns != rdap_ns:
            detected.append(_upsert_contradiction(
                db,
                investigation.id,
                category="conflicting_infrastructure",
                title="Authoritative DNS NS differs from RDAP registry nameservers",
                explanation="Live DNS NS answers do not match the nameservers listed in RDAP registration metadata. This can indicate recent delegation changes or split DNS configuration.",
                claim_a={"source": "domain.dns", "nameservers": sorted(dns_ns)},
                claim_b={"source": "domain.rdap", "nameservers": sorted(rdap_ns)},
                evidence_ids=[dns_evs[-1].id, rdap_evs[-1].id],
                severity="medium",
            ))

    # 3. Conflicting organization names across RDAP, TLS certificate, and IP ASN
    orgs = [e for e in entities if e.entity_type == "organization"]
    if len(orgs) >= 2:
        org_names = sorted({o.value.strip() for o in orgs if o.value.strip()})
        # Check if completely disjoint (no shared meaningful token)
        tokens_list = [{t for t in name.lower().replace(",", "").split() if len(t) > 2} for name in org_names]
        if len(tokens_list) >= 2 and not (tokens_list[0] & tokens_list[1]):
            detected.append(_upsert_contradiction(
                db,
                investigation.id,
                category="inconsistent_organization",
                title="Multiple distinct organization names observed",
                explanation=f"Different sources associate disjoint organization names ({org_names[0]} vs {org_names[1]}). This may reflect third-party CDN/hosting vs registrant organization rather than an error.",
                claim_a={"organization": org_names[0], "sources": _safe_json(orgs[0].data_json).get("_sources", [])},
                claim_b={"organization": org_names[1], "sources": _safe_json(orgs[1].data_json).get("_sources", [])},
                evidence_ids=[e.id for e in evidence_rows[:4]],
                severity="low",
                entity_id=orgs[0].id,
            ))

    # 4. Conflicting identity attributes across person/location entities
    persons = [e for e in entities if e.entity_type == "person"]
    if len(persons) >= 3:
        names = [p.value for p in persons[:4]]
        detected.append(_upsert_contradiction(
            db,
            investigation.id,
            category="conflicting_identity_attributes",
            title="Multiple non-identical person name candidates observed",
            explanation=f"Observed multiple candidate names ({', '.join(names)}). Do not collapse these into one individual without independent corroboration.",
            claim_a={"names": names[:2]},
            claim_b={"names": names[2:]},
            evidence_ids=[e.id for e in evidence_rows[:5]],
            severity="low",
            entity_id=persons[0].id,
        ))

    # 5. Outdated / stale evidence notice when mixed with fresh records
    stale_evs = [e for e in evidence_rows if e.freshness_status in {"stale", "expired"}]
    fresh_evs = [e for e in evidence_rows if e.freshness_status == "fresh"]
    if stale_evs and fresh_evs:
        detected.append(_upsert_contradiction(
            db,
            investigation.id,
            category="outdated_observation",
            title="Investigation mixes stale/expired evidence with fresh observations",
            explanation=f"{len(stale_evs)} older evidence record(s) may no longer reflect current state compared to {len(fresh_evs)} fresh observation(s).",
            claim_a={"stale_evidence_ids": [e.id for e in stale_evs[:10]]},
            claim_b={"fresh_evidence_ids": [e.id for e in fresh_evs[:10]]},
            evidence_ids=[stale_evs[0].id, fresh_evs[0].id],
            severity="low",
        ))

    db.commit()
    return db.query(Contradiction).filter_by(investigation_id=investigation.id).order_by(Contradiction.detected_at.desc()).all()


def serialize_contradiction(row: Contradiction) -> dict:
    return {
        "id": row.id,
        "investigation_id": row.investigation_id,
        "entity_id": row.entity_id,
        "category": row.category,
        "severity": row.severity,
        "title": row.title,
        "explanation": row.explanation,
        "claim_a": _safe_json(row.claim_a_json),
        "claim_b": _safe_json(row.claim_b_json),
        "evidence_ids": _safe_list(row.evidence_ids_json),
        "status": row.status,
        "resolution_note": row.resolution_note,
        "detected_at": row.detected_at.isoformat() if row.detected_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }
