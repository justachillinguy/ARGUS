"""Evidence-bound normalization, provenance persistence, and universal correlation pipeline."""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta, timezone
from sqlalchemy.orm import Session

from app.models import Entity, Evidence, Relationship


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _normalize(value: str) -> str:
    return value.strip().lower().rstrip(".")


def _parse_dt(raw: str | None) -> datetime | None:
    if not raw or not isinstance(raw, str):
        return None
    try:
        return datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None


def _safe_json(raw: str | None) -> dict:
    try:
        parsed = json.loads(raw or "{}")
        return parsed if isinstance(parsed, dict) else {}
    except json.JSONDecodeError:
        return {}


def compute_freshness(collected_at: datetime | None, expires_at: datetime | None = None) -> str:
    if not collected_at:
        return "unknown"
    now = _now()
    if collected_at.tzinfo is None:
        collected_at = collected_at.replace(tzinfo=timezone.utc)
    if expires_at is not None:
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        if now > expires_at:
            return "expired"
    age = now - collected_at
    if age > timedelta(days=30):
        return "stale"
    if age > timedelta(days=7):
        return "aging"
    return "fresh"


def persist_result(db: Session, investigation_id: int, collector, result) -> tuple[int, int]:
    """Persist evidence observations, normalized entities, and evidence-linked relationships."""
    collector_reliability = float(getattr(collector, "reliability", 0.85) or 0.85)
    now = _now()
    result_metadata = getattr(result, "metadata", {}) or {}
    from_cache = bool(result_metadata.get("cache_hit"))
    cache_fetched_at = _parse_dt(result_metadata.get("cache_fetched_at")) if from_cache else None
    cache_expires_at = _parse_dt(result_metadata.get("cache_expires_at")) if from_cache else None
    evidence_ids: list[int] = []
    new_evidence_count = 0

    for item in result.evidence:
        normalized_json = json.dumps(item.get("normalized", {}), sort_keys=True, ensure_ascii=False)
        module_id = item.get("module_id", collector.module_id)
        source_url = item.get("source_url", "")
        digest = hashlib.sha256((module_id + "\n" + source_url + "\n" + normalized_json).encode()).hexdigest()

        existing_ev = (
            db.query(Evidence)
            .filter_by(investigation_id=investigation_id, evidence_hash=digest)
            .first()
        )
        if existing_ev:
            existing_ev.retrieved_at = now
            if from_cache:
                # Replaying a cached payload is not a new source observation.
                existing_ev.freshness_status = compute_freshness(existing_ev.collected_at, existing_ev.expires_at)
            else:
                # Identical content was fetched again from the source now; refresh the observation window.
                ttl_seconds = int(getattr(collector, "cache_ttl_seconds", 86400) or 86400)
                existing_ev.collected_at = now
                existing_ev.expires_at = now + timedelta(seconds=max(ttl_seconds, 3600))
                existing_ev.freshness_status = "fresh"
            evidence_ids.append(existing_ev.id)
            continue

        # Preserve older observations; mark prior version of same module+url as historical version
        prior_versions = (
            db.query(Evidence)
            .filter_by(investigation_id=investigation_id, module_id=module_id, source_url=source_url)
            .all()
        )
        next_version = 1
        if prior_versions:
            next_version = max((ev.version or 1) for ev in prior_versions) + 1
            for old_ev in prior_versions:
                if old_ev.freshness_status == "fresh":
                    old_ev.freshness_status = "superseded"

        ttl_seconds = int(getattr(collector, "cache_ttl_seconds", 86400) or 86400)
        observation_time = cache_fetched_at or _parse_dt(item.get("collected_at")) or now
        expires_at = cache_expires_at or observation_time + timedelta(seconds=max(ttl_seconds, 3600))
        record = Evidence(
            investigation_id=investigation_id,
            module_id=module_id,
            source_id=item.get("source_id", module_id),
            source_name=item.get("source_name", collector.name),
            source_url=source_url,
            collected_at=observation_time,
            retrieved_at=now,
            publication_at=_parse_dt(item.get("publication_at")),
            expires_at=expires_at,
            raw_reference="sha256:" + digest,
            normalized_json=normalized_json,
            evidence_hash=digest,
            confidence=float(item.get("confidence", 0.8)),
            source_reliability=float(item.get("source_reliability", collector_reliability)),
            verification_status=item.get("verification_status", "directly_observed"),
            observation_tier=item.get("observation_tier", "normalized_fact"),
            freshness_status=compute_freshness(observation_time, expires_at),
            version=next_version,
        )
        db.add(record)
        db.flush()
        evidence_ids.append(record.id)
        new_evidence_count += 1

    entity_map: dict[tuple[str, str], int] = {}
    added_entities = 0
    for item in result.entities:
        kind = item["entity_type"]
        value = item["value"].strip()
        normalized = _normalize(value)
        key = (kind, normalized)
        record = db.query(Entity).filter_by(
            investigation_id=investigation_id, entity_type=kind, normalized_value=normalized
        ).first()
        if not record:
            data_payload = dict(item.get("data") or {})
            data_payload.setdefault("_sources", [])
            if collector.module_id not in data_payload["_sources"]:
                data_payload["_sources"].append(collector.module_id)
            record = Entity(
                investigation_id=investigation_id,
                entity_type=kind,
                value=value,
                normalized_value=normalized,
                label=item.get("label", value),
                data_json=json.dumps(data_payload, sort_keys=True, ensure_ascii=False),
                confidence=float(item.get("confidence", 0.8)),
                source_count=1,
            )
            db.add(record)
            db.flush()
            added_entities += 1
        else:
            record.last_seen = now
            record.confidence = max(record.confidence, float(item.get("confidence", 0.8)))
            existing_data = _safe_json(record.data_json)
            sources = list(existing_data.get("_sources") or [])
            if collector.module_id not in sources:
                sources.append(collector.module_id)
                record.source_count = max(record.source_count or 1, len(sources))
            incoming_data = item.get("data") or {}
            if incoming_data:
                existing_data.update(incoming_data)
            existing_data["_sources"] = sources
            record.data_json = json.dumps(existing_data, sort_keys=True, ensure_ascii=False)
            if item.get("label") and (not record.label or record.label == record.value):
                record.label = item["label"]
        entity_map[key] = record.id

    # Include entities already present (including original targets).
    all_entities = db.query(Entity).filter_by(investigation_id=investigation_id).all()
    for record in all_entities:
        entity_map[(record.entity_type, record.normalized_value)] = record.id

    seen_rels: dict[tuple[int, int, str], Relationship] = {}
    for item in result.relationships:
        source_norm = _normalize(item["source"])
        target_norm = _normalize(item["target"])
        source_id = next((eid for (_kind, norm), eid in entity_map.items() if norm == source_norm), None)
        target_id = next((eid for (_kind, norm), eid in entity_map.items() if norm == target_norm), None)
        if source_id is None or target_id is None or source_id == target_id:
            continue
        relationship_type = item.get("type", "related_to")
        rel_key = (source_id, target_id, relationship_type)
        record = seen_rels.get(rel_key) or db.query(Relationship).filter_by(
            investigation_id=investigation_id,
            source_entity_id=source_id,
            target_entity_id=target_id,
            relationship_type=relationship_type,
        ).first()
        if not record:
            record = Relationship(
                investigation_id=investigation_id,
                source_entity_id=source_id,
                target_entity_id=target_id,
                relationship_type=relationship_type,
                explanation=item.get("explanation", ""),
                confidence=float(item.get("confidence", 0.5)),
                evidence_ids_json=json.dumps(evidence_ids),
                collection_source=collector.module_id,
                verification_status=item.get("verification_status", "directly_observed"),
                is_inferred=bool(item.get("is_inferred", False)),
                observation_count=1,
                first_seen=now,
                last_seen=now,
            )
            db.add(record)
            seen_rels[rel_key] = record
        else:
            seen_rels[rel_key] = record
            record.last_seen = now
            record.observation_count = (record.observation_count or 1) + 1
            record.confidence = max(record.confidence, float(item.get("confidence", 0.5)))
            try:
                existing_ev_ids = json.loads(record.evidence_ids_json or "[]")
            except json.JSONDecodeError:
                existing_ev_ids = []
            merged_ids = list(dict.fromkeys([*existing_ev_ids, *evidence_ids]))
            record.evidence_ids_json = json.dumps(merged_ids)

    # Link evidence to the best-matching entity discovered in this call (or primary entity)
    if evidence_ids:
        preferred_entity_id = next(iter(entity_map.values()), None)
        primary = db.query(Entity).filter_by(investigation_id=investigation_id).order_by(Entity.id.asc()).first()
        attach_id = preferred_entity_id or (primary.id if primary else None)
        if attach_id:
            for evidence_id in evidence_ids:
                evidence_record = db.query(Evidence).filter_by(id=evidence_id).first()
                if evidence_record and evidence_record.entity_id is None:
                    evidence_record.entity_id = attach_id

    db.commit()
    return added_entities, new_evidence_count if new_evidence_count else len(evidence_ids)
