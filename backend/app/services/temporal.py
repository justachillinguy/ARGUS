"""Temporal intelligence: snapshots, historical diffing, change alerts, and monitoring schedules."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import json
from sqlalchemy.orm import Session

from app.models import ChangeEvent, Entity, Evidence, Investigation, InvestigationSnapshot, MonitoringSchedule, Relationship


def _now() -> datetime:
    return datetime.now(timezone.utc)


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


def capture_snapshot(db: Session, investigation: Investigation) -> tuple[InvestigationSnapshot, list[ChangeEvent]]:
    """Capture current investigation state and compute diff events against the previous snapshot."""
    entities = db.query(Entity).filter_by(investigation_id=investigation.id).order_by(Entity.id.asc()).all()
    relationships = db.query(Relationship).filter_by(investigation_id=investigation.id).order_by(Relationship.id.asc()).all()
    evidence_rows = db.query(Evidence).filter_by(investigation_id=investigation.id).order_by(Evidence.id.asc()).all()

    entity_state = {
        f"{e.entity_type}:{e.normalized_value}": {
            "id": e.id,
            "type": e.entity_type,
            "value": e.value,
            "confidence": round(e.confidence, 3),
            "source_count": e.source_count or 1,
            "sources": _safe_json(e.data_json).get("_sources", []),
        }
        for e in entities
    }
    rel_keys = sorted(f"{r.source_entity_id}->{r.target_entity_id}:{r.relationship_type}" for r in relationships)
    state_payload = {
        "entities": entity_state,
        "relationships": rel_keys,
        "evidence_hashes": [ev.evidence_hash for ev in evidence_rows],
    }
    state_raw = json.dumps(state_payload, sort_keys=True, ensure_ascii=False)
    snap_hash = hashlib.sha256(state_raw.encode()).hexdigest()

    prev = (
        db.query(InvestigationSnapshot)
        .filter_by(investigation_id=investigation.id)
        .order_by(InvestigationSnapshot.id.desc())
        .first()
    )

    if prev and prev.snapshot_hash == snap_hash:
        return prev, []

    snap = InvestigationSnapshot(
        investigation_id=investigation.id,
        snapshot_hash=snap_hash,
        entity_count=len(entities),
        relationship_count=len(relationships),
        evidence_count=len(evidence_rows),
        state_json=state_raw,
    )
    db.add(snap)
    db.flush()

    changes: list[ChangeEvent] = []
    if prev is not None:
        prev_state = _safe_json(prev.state_json)
        prev_entities: dict = prev_state.get("entities") or {}

        added_keys = sorted(set(entity_state.keys()) - set(prev_entities.keys()))
        missing_keys = sorted(set(prev_entities.keys()) - set(entity_state.keys()))

        if added_keys:
            by_cat: dict[str, list[str]] = {}
            all_sources: set[str] = set()
            for key in added_keys:
                item = entity_state[key]
                by_cat.setdefault(item["type"], []).append(item["value"])
                all_sources.update(item.get("sources") or [])
            severity = "high" if any(k in by_cat for k in ("breach", "threat_indicator", "vulnerability")) else "info"
            evt = ChangeEvent(
                investigation_id=investigation.id,
                snapshot_id=snap.id,
                change_type="entities_added",
                category="discovery",
                severity=severity,
                summary=f"Discovered {len(added_keys)} new indicator(s): " + ", ".join(added_keys[:6]),
                what_changed_json=json.dumps({"added": by_cat}, ensure_ascii=False),
                sources_json=json.dumps(sorted(all_sources)),
                corroborated=len(all_sources) > 1,
                affected_entities_json=json.dumps([entity_state[k]["value"] for k in added_keys[:15]]),
            )
            db.add(evt)
            changes.append(evt)

        if missing_keys:
            # Never interpret missing observations as proof of disappearance!
            evt = ChangeEvent(
                investigation_id=investigation.id,
                snapshot_id=snap.id,
                change_type="observation_absent",
                category="freshness",
                severity="low",
                summary=f"{len(missing_keys)} previously seen item(s) not present in latest snapshot (missing observation is not proof of absence).",
                what_changed_json=json.dumps({"not_observed": missing_keys[:20]}, ensure_ascii=False),
                sources_json="[]",
                corroborated=False,
                affected_entities_json=json.dumps([prev_entities[k]["value"] for k in missing_keys[:15]]),
            )
            db.add(evt)
            changes.append(evt)

        prev_rels = set(prev_state.get("relationships") or [])
        new_rels = set(rel_keys) - prev_rels
        if new_rels:
            evt = ChangeEvent(
                investigation_id=investigation.id,
                snapshot_id=snap.id,
                change_type="relationships_added",
                category="graph",
                severity="info",
                summary=f"Established {len(new_rels)} new relationship link(s).",
                what_changed_json=json.dumps({"new_relationship_count": len(new_rels)}),
                sources_json="[]",
                corroborated=False,
                affected_entities_json="[]",
            )
            db.add(evt)
            changes.append(evt)
    else:
        evt = ChangeEvent(
            investigation_id=investigation.id,
            snapshot_id=snap.id,
            change_type="baseline_captured",
            category="baseline",
            severity="info",
            summary=f"Initial baseline captured ({len(entities)} entities, {len(relationships)} links, {len(evidence_rows)} evidence records).",
            what_changed_json=json.dumps({"entity_count": len(entities), "relationship_count": len(relationships), "evidence_count": len(evidence_rows)}),
            sources_json="[]",
            corroborated=len(evidence_rows) > 1,
            affected_entities_json="[]",
        )
        db.add(evt)
        changes.append(evt)

    db.commit()
    return snap, changes


def build_timeline(db: Session, investigation: Investigation) -> list[dict]:
    """Unified chronological timeline of evidence collections, snapshots, and detected changes."""
    events: list[dict] = []
    for ev in db.query(Evidence).filter_by(investigation_id=investigation.id).order_by(Evidence.collected_at.desc()).limit(100).all():
        events.append({
            "kind": "evidence",
            "id": ev.id,
            "timestamp": ev.collected_at.isoformat() if ev.collected_at else None,
            "title": f"{ev.source_name} ({ev.module_id})",
            "detail": f"Verification: {ev.verification_status} · Freshness: {ev.freshness_status} · Confidence {round(ev.confidence * 100)}%",
            "severity": "info",
            "metadata": {"source_url": ev.source_url, "evidence_hash": ev.evidence_hash, "version": ev.version},
        })
    for ch in db.query(ChangeEvent).filter_by(investigation_id=investigation.id).order_by(ChangeEvent.detected_at.desc()).limit(50).all():
        events.append({
            "kind": "change",
            "id": ch.id,
            "timestamp": ch.detected_at.isoformat() if ch.detected_at else None,
            "title": f"Change: {ch.change_type.replace('_', ' ')}",
            "detail": ch.summary,
            "severity": ch.severity,
            "corroborated": ch.corroborated,
            "what_changed": _safe_json(ch.what_changed_json),
            "sources": _safe_list(ch.sources_json),
            "affected_entities": _safe_list(ch.affected_entities_json),
        })
    events.sort(key=lambda x: x.get("timestamp") or "", reverse=True)
    return events


def upsert_monitoring_schedule(
    db: Session, investigation: Investigation, interval_minutes: int, budget_tasks: int, enabled: bool
) -> MonitoringSchedule:
    now = _now()
    row = db.query(MonitoringSchedule).filter_by(investigation_id=investigation.id).first()
    if not row:
        row = MonitoringSchedule(
            investigation_id=investigation.id,
            owner_id=investigation.owner_id,
            interval_minutes=interval_minutes,
            budget_tasks=budget_tasks,
            enabled=enabled,
            next_run_at=(now + timedelta(minutes=interval_minutes)) if enabled else None,
        )
        db.add(row)
    else:
        row.interval_minutes = interval_minutes
        row.budget_tasks = budget_tasks
        row.enabled = enabled
        row.next_run_at = (now + timedelta(minutes=interval_minutes)) if enabled else None
    db.commit()
    db.refresh(row)
    return row
