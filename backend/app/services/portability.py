"""Portable JSON export & import of complete ARGUS investigation bundles with ID remapping."""
from __future__ import annotations

from datetime import datetime, timezone
import json
from typing import Any
import uuid
from sqlalchemy.orm import Session

from app.models import (
    AITaskPrompt, AnalystAnnotation, Contradiction, Entity, Evidence,
    Hypothesis, Investigation, InvestigationTarget, Relationship,
)


def _safe_list(raw: str | None) -> list[Any]:
    try:
        v = json.loads(raw or "[]")
        return v if isinstance(v, list) else []
    except json.JSONDecodeError:
        return []


def export_investigations_bundle(db: Session, owner_id: int, include_hidden: bool = True) -> dict[str, Any]:
    """Serialize all owner-scoped investigations with entities, evidence, relationships, hypotheses, contradictions & AI prompts."""
    q = db.query(Investigation).filter(Investigation.owner_id == owner_id)
    if not include_hidden:
        q = q.filter(Investigation.is_hidden.is_(False))
    invs = q.order_by(Investigation.id.asc()).all()

    exported: list[dict[str, Any]] = []
    for inv in invs:
        targets = db.query(InvestigationTarget).filter_by(investigation_id=inv.id).all()
        entities = db.query(Entity).filter_by(investigation_id=inv.id).all()
        evidences = db.query(Evidence).filter_by(investigation_id=inv.id).all()
        relationships = db.query(Relationship).filter_by(investigation_id=inv.id).all()
        hypotheses = db.query(Hypothesis).filter_by(investigation_id=inv.id).all()
        contradictions = db.query(Contradiction).filter_by(investigation_id=inv.id).all()
        ai_prompts = db.query(AITaskPrompt).filter_by(investigation_id=inv.id).all()
        annotations = db.query(AnalystAnnotation).filter_by(investigation_id=inv.id).all()

        exported.append({
            "legacy_id": inv.id,
            "public_id": inv.public_id,
            "title": inv.title,
            "description": inv.description,
            "target_type": inv.target_type,
            "target": inv.target,
            "status": inv.status,
            "mode": inv.mode,
            "ai_mode": getattr(inv, "ai_mode", "hybrid"),
            "max_hops": inv.max_hops,
            "max_tasks": inv.max_tasks,
            "scope_json": inv.scope_json,
            "is_hidden": bool(inv.is_hidden),
            "exclude_from_correlation": bool(inv.exclude_from_correlation),
            "created_at": inv.created_at.isoformat() if inv.created_at else None,
            "updated_at": inv.updated_at.isoformat() if inv.updated_at else None,
            "targets": [
                {
                    "target_type": t.target_type,
                    "target": t.target,
                    "normalized_target": t.normalized_target,
                    "is_primary": bool(t.is_primary),
                    "status": t.status,
                }
                for t in targets
            ],
            "entities": [
                {
                    "legacy_id": e.id,
                    "entity_type": e.entity_type,
                    "value": e.value,
                    "normalized_value": e.normalized_value,
                    "label": e.label,
                    "data_json": e.data_json,
                    "confidence": e.confidence,
                    "is_primary_target": bool(e.is_primary_target),
                    "source_count": e.source_count,
                }
                for e in entities
            ],
            "evidence": [
                {
                    "legacy_id": ev.id,
                    "legacy_entity_id": ev.entity_id,
                    "module_id": ev.module_id,
                    "source_id": ev.source_id,
                    "source_name": ev.source_name,
                    "source_url": ev.source_url,
                    "raw_reference": ev.raw_reference,
                    "normalized_json": ev.normalized_json,
                    "evidence_hash": ev.evidence_hash,
                    "confidence": ev.confidence,
                    "source_reliability": ev.source_reliability,
                    "verification_status": ev.verification_status,
                    "observation_tier": ev.observation_tier,
                    "freshness_status": ev.freshness_status,
                    "version": ev.version,
                }
                for ev in evidences
            ],
            "relationships": [
                {
                    "legacy_source_entity_id": r.source_entity_id,
                    "legacy_target_entity_id": r.target_entity_id,
                    "relationship_type": r.relationship_type,
                    "explanation": r.explanation,
                    "confidence": r.confidence,
                    "legacy_evidence_ids": _safe_list(r.evidence_ids_json),
                    "collection_source": r.collection_source,
                    "verification_status": r.verification_status,
                    "is_inferred": bool(r.is_inferred),
                    "observation_count": r.observation_count,
                }
                for r in relationships
            ],
            "hypotheses": [
                {
                    "title": h.title,
                    "description": h.description,
                    "hypothesis_type": h.hypothesis_type,
                    "confidence": h.confidence,
                    "legacy_supporting_evidence_ids": _safe_list(h.supporting_evidence_ids_json),
                    "legacy_contradictory_evidence_ids": _safe_list(h.contradictory_evidence_ids_json),
                    "assumptions_json": h.assumptions_json,
                    "missing_evidence_json": h.missing_evidence_json,
                    "recommended_steps_json": h.recommended_steps_json,
                    "status": h.status,
                    "generated_by": h.generated_by,
                }
                for h in hypotheses
            ],
            "contradictions": [
                {
                    "legacy_entity_id": c.entity_id,
                    "category": c.category,
                    "severity": c.severity,
                    "title": c.title,
                    "explanation": c.explanation,
                    "claim_a_json": c.claim_a_json,
                    "claim_b_json": c.claim_b_json,
                    "legacy_evidence_ids": _safe_list(c.evidence_ids_json),
                    "status": c.status,
                    "resolution_note": c.resolution_note,
                }
                for c in contradictions
            ],
            "ai_task_prompts": [
                {
                    "task_key": p.task_key,
                    "title": p.title,
                    "category": p.category,
                    "target_app": p.target_app,
                    "execution_mode": p.execution_mode,
                    "prompt_text": p.prompt_text,
                    "context_json": p.context_json,
                    "status": p.status,
                    "response_text": p.response_text,
                    "proposed_actions_json": p.proposed_actions_json,
                    "executed_by": p.executed_by,
                }
                for p in ai_prompts
            ],
            "annotations": [
                {
                    "target_kind": a.target_kind,
                    "target_id": a.target_id,
                    "note": a.note,
                }
                for a in annotations
            ],
        })

    return {
        "schema": "argus.investigations.bundle.v1",
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "total_investigations": len(exported),
        "investigations": exported,
    }


def import_investigations_bundle(db: Session, owner_id: int, raw_bundle: dict[str, Any] | list[Any]) -> dict[str, Any]:
    """Import an exported ARGUS bundle cleanly under owner_id with remapped IDs."""
    if isinstance(raw_bundle, list):
        items = raw_bundle
    elif isinstance(raw_bundle, dict) and isinstance(raw_bundle.get("investigations"), list):
        items = raw_bundle["investigations"]
    elif isinstance(raw_bundle, dict) and raw_bundle.get("title") and raw_bundle.get("target"):
        items = [raw_bundle]
    else:
        raise ValueError("Invalid ARGUS bundle: expected an object with 'investigations' list.")

    imported_summary: list[dict[str, Any]] = []
    for item in items[:200]:
        if not isinstance(item, dict):
            continue
        title = str(item.get("title") or "").strip()[:180]
        target = str(item.get("target") or "").strip()[:500]
        target_type = str(item.get("target_type") or "domain").strip()[:32]
        if not title or not target:
            continue

        inv = Investigation(
            public_id=str(uuid.uuid4()),
            owner_id=owner_id,
            title=title,
            description=str(item.get("description") or ""),
            target_type=target_type,
            target=target,
            status="completed" if item.get("status") == "running" else str(item.get("status") or "completed")[:32],
            mode=str(item.get("mode") or "standard")[:32],
            ai_mode=str(item.get("ai_mode") or "hybrid")[:24],
            max_hops=int(item.get("max_hops") if item.get("max_hops") is not None else 2),
            max_tasks=int(item.get("max_tasks") if item.get("max_tasks") is not None else 40),
            scope_json=str(item.get("scope_json") or "{}"),
            is_hidden=bool(item.get("is_hidden", False)),
            exclude_from_correlation=bool(item.get("exclude_from_correlation", False)),
        )
        db.add(inv)
        db.flush()

        for t in item.get("targets") or []:
            if not isinstance(t, dict) or not t.get("target"):
                continue
            db.add(InvestigationTarget(
                investigation_id=inv.id,
                target_type=str(t.get("target_type") or target_type)[:32],
                target=str(t.get("target"))[:500],
                normalized_target=str(t.get("normalized_target") or t.get("target"))[:500],
                is_primary=bool(t.get("is_primary", False)),
                status=str(t.get("status") or "active")[:32],
            ))
        db.flush()

        ent_map: dict[Any, int] = {}
        seen_ent_keys: set[tuple[str, str]] = set()
        for e in item.get("entities") or []:
            if not isinstance(e, dict) or not e.get("value"):
                continue
            etype = str(e.get("entity_type") or "domain")[:40]
            norm_v = str(e.get("normalized_value") or e.get("value"))[:500]
            if (etype, norm_v) in seen_ent_keys:
                continue
            seen_ent_keys.add((etype, norm_v))
            row = Entity(
                investigation_id=inv.id,
                entity_type=etype,
                value=str(e.get("value"))[:500],
                normalized_value=norm_v,
                label=str(e.get("label") or e.get("value"))[:180],
                data_json=str(e.get("data_json") or "{}"),
                confidence=float(e.get("confidence") if e.get("confidence") is not None else 1.0),
                is_primary_target=bool(e.get("is_primary_target", False)),
                source_count=int(e.get("source_count") or 1),
            )
            db.add(row)
            db.flush()
            if e.get("legacy_id") is not None:
                ent_map[e["legacy_id"]] = row.id

        ev_map: dict[Any, int] = {}
        for ev in item.get("evidence") or []:
            if not isinstance(ev, dict):
                continue
            row = Evidence(
                investigation_id=inv.id,
                entity_id=ent_map.get(ev.get("legacy_entity_id")),
                module_id=str(ev.get("module_id") or "imported")[:80],
                source_id=str(ev.get("source_id") or ev.get("module_id") or "imported")[:80],
                source_name=str(ev.get("source_name") or "Imported Evidence")[:180],
                source_url=str(ev.get("source_url") or ""),
                raw_reference=str(ev.get("raw_reference") or "")[:128],
                normalized_json=str(ev.get("normalized_json") or "{}"),
                evidence_hash=str(ev.get("evidence_hash") or uuid.uuid4().hex)[:64],
                confidence=float(ev.get("confidence") if ev.get("confidence") is not None else 0.8),
                source_reliability=float(ev.get("source_reliability") if ev.get("source_reliability") is not None else 0.8),
                verification_status=str(ev.get("verification_status") or "directly_observed")[:32],
                observation_tier=str(ev.get("observation_tier") or "normalized_fact")[:32],
                freshness_status=str(ev.get("freshness_status") or "fresh")[:32],
                version=int(ev.get("version") or 1),
            )
            db.add(row)
            db.flush()
            if ev.get("legacy_id") is not None:
                ev_map[ev["legacy_id"]] = row.id

        seen_rel_keys: set[tuple[int, int, str]] = set()
        for r in item.get("relationships") or []:
            if not isinstance(r, dict):
                continue
            src_id = ent_map.get(r.get("legacy_source_entity_id"))
            dst_id = ent_map.get(r.get("legacy_target_entity_id"))
            rtype = str(r.get("relationship_type") or "related_to")[:64]
            if not src_id or not dst_id or (src_id, dst_id, rtype) in seen_rel_keys:
                continue
            seen_rel_keys.add((src_id, dst_id, rtype))
            mapped_ev_ids = [ev_map[eid] for eid in (r.get("legacy_evidence_ids") or []) if eid in ev_map]
            db.add(Relationship(
                investigation_id=inv.id,
                source_entity_id=src_id,
                target_entity_id=dst_id,
                relationship_type=rtype,
                explanation=str(r.get("explanation") or ""),
                confidence=float(r.get("confidence") if r.get("confidence") is not None else 0.7),
                evidence_ids_json=json.dumps(mapped_ev_ids),
                collection_source=str(r.get("collection_source") or "imported")[:80],
                verification_status=str(r.get("verification_status") or "directly_observed")[:32],
                is_inferred=bool(r.get("is_inferred", False)),
                observation_count=int(r.get("observation_count") or 1),
            ))

        for h in item.get("hypotheses") or []:
            if not isinstance(h, dict) or not h.get("title"):
                continue
            db.add(Hypothesis(
                investigation_id=inv.id,
                title=str(h["title"])[:220],
                description=str(h.get("description") or ""),
                hypothesis_type=str(h.get("hypothesis_type") or "analytical")[:64],
                confidence=float(h.get("confidence") if h.get("confidence") is not None else 0.5),
                supporting_evidence_ids_json=json.dumps([ev_map[x] for x in (h.get("legacy_supporting_evidence_ids") or []) if x in ev_map]),
                contradictory_evidence_ids_json=json.dumps([ev_map[x] for x in (h.get("legacy_contradictory_evidence_ids") or []) if x in ev_map]),
                assumptions_json=str(h.get("assumptions_json") or "[]"),
                missing_evidence_json=str(h.get("missing_evidence_json") or "[]"),
                recommended_steps_json=str(h.get("recommended_steps_json") or "[]"),
                status=str(h.get("status") or "active")[:32],
                generated_by=str(h.get("generated_by") or "imported")[:64],
            ))

        for c in item.get("contradictions") or []:
            if not isinstance(c, dict) or not c.get("title"):
                continue
            db.add(Contradiction(
                investigation_id=inv.id,
                entity_id=ent_map.get(c.get("legacy_entity_id")),
                category=str(c.get("category") or "general")[:64],
                severity=str(c.get("severity") or "medium")[:24],
                title=str(c["title"])[:220],
                explanation=str(c.get("explanation") or ""),
                claim_a_json=str(c.get("claim_a_json") or "{}"),
                claim_b_json=str(c.get("claim_b_json") or "{}"),
                evidence_ids_json=json.dumps([ev_map[x] for x in (c.get("legacy_evidence_ids") or []) if x in ev_map]),
                status=str(c.get("status") or "unresolved")[:32],
                resolution_note=str(c.get("resolution_note") or ""),
            ))

        for p in item.get("ai_task_prompts") or []:
            if not isinstance(p, dict) or not p.get("title"):
                continue
            db.add(AITaskPrompt(
                investigation_id=inv.id,
                task_key=str(p.get("task_key") or "imported")[:80],
                title=str(p["title"])[:200],
                category=str(p.get("category") or "general")[:64],
                target_app=str(p.get("target_app") or "")[:120],
                execution_mode=str(p.get("execution_mode") or "hybrid")[:24],
                prompt_text=str(p.get("prompt_text") or ""),
                context_json=str(p.get("context_json") or "{}"),
                status=str(p.get("status") or "pending")[:32],
                response_text=str(p.get("response_text") or ""),
                proposed_actions_json=str(p.get("proposed_actions_json") or "[]"),
                executed_by=str(p.get("executed_by") or "")[:100],
            ))

        for a in item.get("annotations") or []:
            if not isinstance(a, dict) or not a.get("note"):
                continue
            db.add(AnalystAnnotation(
                owner_id=owner_id,
                investigation_id=inv.id,
                target_kind=str(a.get("target_kind") or "investigation")[:40],
                target_id=int(a.get("target_id") or 0),
                note=str(a["note"]),
            ))

        imported_summary.append({
            "id": inv.id,
            "public_id": inv.public_id,
            "title": inv.title,
            "target": inv.target,
            "target_type": inv.target_type,
            "entities_imported": len(ent_map),
            "evidence_imported": len(ev_map),
        })

    db.commit()
    return {
        "imported_count": len(imported_summary),
        "investigations": imported_summary,
    }
