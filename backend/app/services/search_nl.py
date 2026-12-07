"""Safe natural-language & multi-facet search across an owner's ARGUS intelligence."""
from __future__ import annotations

import json
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.models import Contradiction, Entity, Evidence, Hypothesis, Investigation, Relationship


def filtered_search(
    db: Session,
    owner_id: int,
    q: str = "",
    *,
    entity_type: str | None = None,
    source_module: str | None = None,
    min_confidence: float = 0.0,
    investigation_id: int | None = None,
    limit: int = 40,
) -> dict:
    owned_ids = [
        r.id for r in db.query(Investigation.id).filter(
            Investigation.owner_id == owner_id,
            Investigation.is_hidden.is_(False),
        ).all()
    ]
    if investigation_id is not None and investigation_id not in owned_ids:
        owned_explicit = db.query(Investigation.id).filter_by(id=investigation_id, owner_id=owner_id).first()
        if owned_explicit:
            owned_ids.append(investigation_id)
    if not owned_ids:
        return {"entities": [], "evidence": [], "relationships": [], "contradictions": []}
    if investigation_id is not None:
        if investigation_id not in owned_ids:
            return {"entities": [], "evidence": [], "relationships": [], "contradictions": []}
        scope_ids = [investigation_id]
    else:
        scope_ids = owned_ids

    ent_q = db.query(Entity).filter(Entity.investigation_id.in_(scope_ids), Entity.confidence >= min_confidence)
    ev_q = db.query(Evidence).filter(Evidence.investigation_id.in_(scope_ids), Evidence.confidence >= min_confidence)
    if entity_type:
        ent_q = ent_q.filter(Entity.entity_type == entity_type)
    if source_module:
        ev_q = ev_q.filter(Evidence.module_id == source_module)
        ent_q = ent_q.filter(Entity.data_json.ilike(f"%{source_module}%"))
    if q.strip():
        term = f"%{q.strip()}%"
        ent_q = ent_q.filter(or_(Entity.value.ilike(term), Entity.label.ilike(term), Entity.entity_type.ilike(term), Entity.data_json.ilike(term)))
        ev_q = ev_q.filter(or_(Evidence.source_name.ilike(term), Evidence.module_id.ilike(term), Evidence.normalized_json.ilike(term)))

    entities = ent_q.order_by(Entity.confidence.desc(), Entity.last_seen.desc()).limit(limit).all()
    evidence = ev_q.order_by(Evidence.collected_at.desc()).limit(limit).all()
    return {
        "entities": [
            {"id": e.id, "investigation_id": e.investigation_id, "type": e.entity_type, "value": e.value, "label": e.label, "confidence": e.confidence}
            for e in entities
        ],
        "evidence": [
            {"id": v.id, "investigation_id": v.investigation_id, "module_id": v.module_id, "source_name": v.source_name, "verification_status": v.verification_status, "confidence": v.confidence, "freshness_status": v.freshness_status}
            for v in evidence
        ],
    }


def natural_language_search(db: Session, owner_id: int, query_text: str) -> dict:
    """Translate natural-language analytical queries into validated SQLAlchemy queries (never raw SQL)."""
    owned_invs = (
        db.query(Investigation)
        .filter(
            Investigation.owner_id == owner_id,
            Investigation.is_hidden.is_(False),
            Investigation.exclude_from_correlation.is_(False),
        )
        .all()
    )
    owned_ids = [inv.id for inv in owned_invs]
    inv_map = {inv.id: inv for inv in owned_invs}
    q = query_text.strip().lower()
    if not owned_ids:
        return {"intent": "empty", "explanation": "No investigations in workspace yet.", "results": []}

    # 1. Cross-investigation repeated entities
    if any(k in q for k in ("more than one investigation", "multiple investigation", "cross-investigation", "cross investigation", "overlap")):
        rows = (
            db.query(Entity.entity_type, Entity.normalized_value, func.count(func.distinct(Entity.investigation_id)).label("cnt"))
            .filter(Entity.investigation_id.in_(owned_ids))
            .group_by(Entity.entity_type, Entity.normalized_value)
            .having(func.count(func.distinct(Entity.investigation_id)) > 1)
            .limit(40)
            .all()
        )
        results = []
        for etype, norm, cnt in rows:
            matches = db.query(Entity).filter(Entity.investigation_id.in_(owned_ids), Entity.entity_type == etype, Entity.normalized_value == norm).all()
            results.append({
                "kind": "cross_investigation_entity",
                "entity_type": etype,
                "value": matches[0].value if matches else norm,
                "investigation_count": cnt,
                "investigations": [{"id": m.investigation_id, "title": inv_map[m.investigation_id].title} for m in matches if m.investigation_id in inv_map],
            })
        return {"intent": "cross_investigation_overlap", "explanation": "Entities appearing across more than one investigation you own.", "results": results}

    # 2. Contradictions / conflicting evidence
    if any(k in q for k in ("conflict", "contradict", "inconsistent")):
        rows = db.query(Contradiction).filter(Contradiction.investigation_id.in_(owned_ids)).order_by(Contradiction.detected_at.desc()).limit(40).all()
        return {
            "intent": "contradictions",
            "explanation": "Contradictions and historical drift detected across investigations.",
            "results": [
                {"kind": "contradiction", "id": c.id, "investigation_id": c.investigation_id, "severity": c.severity, "status": c.status, "title": c.title, "explanation": c.explanation}
                for c in rows
            ],
        }

    # 3. Certificate transparency discoveries
    if any(k in q for k in ("certificate transparency", "crt.sh", "cert")):
        evs = db.query(Evidence).filter(Evidence.investigation_id.in_(owned_ids), Evidence.module_id.in_(["domain.ct", "cert.ct"])).limit(30).all()
        ents = db.query(Entity).filter(Entity.investigation_id.in_(owned_ids), Entity.data_json.ilike("%certificate_transparency%")).limit(50).all()
        return {
            "intent": "certificate_transparency",
            "explanation": "Entities and observations discovered via Certificate Transparency logs.",
            "results": [
                {"kind": "entity", "id": e.id, "investigation_id": e.investigation_id, "entity_type": e.entity_type, "value": e.value, "confidence": e.confidence}
                for e in ents
            ] + [
                {"kind": "evidence", "id": ev.id, "investigation_id": ev.investigation_id, "source_name": ev.source_name, "module_id": ev.module_id}
                for ev in evs
            ],
        }

    # 4. Uninvestigated newly discovered indicators
    if any(k in q for k in ("not been investigated", "uninvestigated", "pending pivot", "newly discovered")):
        existing_targets = {(inv.target_type, inv.target.strip().lower().rstrip(".")) for inv in owned_invs}
        pivotable = {"domain", "subdomain", "ip", "email", "username", "phone", "crypto", "asn", "cert"}
        ents = db.query(Entity).filter(Entity.investigation_id.in_(owned_ids), Entity.entity_type.in_(list(pivotable))).order_by(Entity.confidence.desc()).limit(100).all()
        results = []
        seen: set[tuple[str, str]] = set()
        for e in ents:
            ttype = "domain" if e.entity_type == "subdomain" else e.entity_type
            key = (ttype, e.normalized_value)
            if key not in existing_targets and key not in seen:
                seen.add(key)
                results.append({"kind": "uninvestigated_indicator", "target_type": ttype, "value": e.value, "investigation_id": e.investigation_id, "confidence": e.confidence})
        return {"intent": "uninvestigated_indicators", "explanation": "Discovered pivotable indicators that do not yet have their own investigation.", "results": results[:35]}

    # 5. Verified / high-confidence relationships
    if any(k in q for k in ("verified relationship", "verified", "connected to", "domains connected")):
        rels = db.query(Relationship).filter(Relationship.investigation_id.in_(owned_ids), Relationship.confidence >= 0.8).limit(50).all()
        ent_map = {e.id: e for e in db.query(Entity).filter(Entity.investigation_id.in_(owned_ids)).all()}
        return {
            "intent": "verified_relationships",
            "explanation": "High-confidence (>=0.80) observed relationships across your workspace.",
            "results": [
                {
                    "kind": "relationship",
                    "id": r.id,
                    "investigation_id": r.investigation_id,
                    "source": ent_map[r.source_entity_id].value if r.source_entity_id in ent_map else "?",
                    "target": ent_map[r.target_entity_id].value if r.target_entity_id in ent_map else "?",
                    "type": r.relationship_type,
                    "confidence": r.confidence,
                    "verification_status": r.verification_status,
                }
                for r in rels
            ],
        }

    # 6. Fallback parameterized text search
    found = filtered_search(db, owner_id, q=query_text)
    combined = [{"kind": "entity", **e} for e in found["entities"]] + [{"kind": "evidence", **v} for v in found["evidence"]]
    return {"intent": "keyword_search", "explanation": f"Matched entities and evidence for '{query_text}'.", "results": combined}
