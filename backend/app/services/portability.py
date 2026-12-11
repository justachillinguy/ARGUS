"""Portable JSON export & import of complete ARGUS investigation bundles with ID remapping."""
from __future__ import annotations

from datetime import datetime, timezone
import base64
import hashlib
import io
import json
import os
from pathlib import Path
import re
from typing import Any
import uuid

from PIL import Image, UnidentifiedImageError
from sqlalchemy.orm import Session

from app.services.targets import UPLOADS_DIR
from app.models import (
    AITaskPrompt, AnalystAnnotation, Contradiction, Entity, Evidence,
    Hypothesis, Investigation, InvestigationTarget, Relationship, UploadedMedia,
)

MAX_BUNDLE_BYTES = 50 * 1024 * 1024
MAX_ATTACHMENT_BYTES = 12 * 1024 * 1024
MAX_TOTAL_ATTACHMENT_BYTES = 32 * 1024 * 1024
UPLOAD_REF_RE = re.compile(r"upload://([a-f0-9]{32}\.(?:jpg|jpeg|png|webp|gif|tif|tiff))")
SAFE_ATTACHMENT_RE = re.compile(r"^[a-f0-9]{32}\.(?:jpg|jpeg|png|webp|gif|tif|tiff)$")


def _canonical_json(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


def _bundle_digest(bundle: dict[str, Any]) -> str:
    unsigned = {key: value for key, value in bundle.items() if key != "integrity"}
    return hashlib.sha256(_canonical_json(unsigned)).hexdigest()


def _collect_upload_refs(value: Any, found: set[str]) -> None:
    if isinstance(value, dict):
        for nested in value.values():
            _collect_upload_refs(nested, found)
    elif isinstance(value, list):
        for nested in value:
            _collect_upload_refs(nested, found)
    elif isinstance(value, str):
        found.update(UPLOAD_REF_RE.findall(value))


def _replace_upload_refs(value: Any, mapping: dict[str, str]) -> Any:
    if isinstance(value, dict):
        return {key: _replace_upload_refs(nested, mapping) for key, nested in value.items()}
    if isinstance(value, list):
        return [_replace_upload_refs(nested, mapping) for nested in value]
    if isinstance(value, str):
        for old, new in mapping.items():
            value = value.replace(f"upload://{old}", f"upload://{new}")
        return value
    return value


def _read_export_attachments(bundle: dict[str, Any]) -> tuple[list[dict[str, Any]], list[str]]:
    refs: set[str] = set()
    _collect_upload_refs(bundle.get("investigations", []), refs)
    if len(refs) > 500:
        raise ValueError("An export may contain at most 500 uploaded images")
    attachments: list[dict[str, Any]] = []
    missing: list[str] = []
    total = 0
    for filename in sorted(refs):
        if not SAFE_ATTACHMENT_RE.fullmatch(filename):
            continue
        path = (UPLOADS_DIR / filename).resolve()
        if path.parent != UPLOADS_DIR.resolve() or not path.is_file():
            missing.append(filename)
            continue
        if path.stat().st_size > MAX_ATTACHMENT_BYTES or total + path.stat().st_size > MAX_TOTAL_ATTACHMENT_BYTES:
            raise ValueError("Investigation attachments exceed the portability size limit")
        raw = path.read_bytes()
        if len(raw) > MAX_ATTACHMENT_BYTES or total + len(raw) > MAX_TOTAL_ATTACHMENT_BYTES:
            raise ValueError("Investigation attachments exceed the portability size limit")
        total += len(raw)
        attachments.append({
            "filename": filename,
            "size_bytes": len(raw),
            "sha256": hashlib.sha256(raw).hexdigest(),
            "data_base64": base64.b64encode(raw).decode("ascii"),
        })
    return attachments, missing


def _validate_and_store_attachments(bundle: dict[str, Any], db: Session, owner_id: int) -> tuple[dict[str, str], list[Path]]:
    attachments = bundle.get("attachments", [])
    if not isinstance(attachments, list) or len(attachments) > 500:
        raise ValueError("Invalid attachments list")
    remap: dict[str, str] = {}
    files: list[tuple[Path, bytes]] = []
    total = 0
    seen: set[str] = set()
    for item in attachments:
        if not isinstance(item, dict):
            raise ValueError("Invalid attachment entry")
        filename = item.get("filename")
        if not isinstance(filename, str) or not SAFE_ATTACHMENT_RE.fullmatch(filename) or filename in seen:
            raise ValueError("Invalid or duplicate attachment filename")
        seen.add(filename)
        encoded = item.get("data_base64")
        if not isinstance(encoded, str) or len(encoded) > ((MAX_ATTACHMENT_BYTES + 2) // 3) * 4:
            raise ValueError("Invalid or oversized attachment payload")
        try:
            raw = base64.b64decode(encoded, validate=True)
        except (ValueError, TypeError) as exc:
            raise ValueError("Invalid base64 attachment payload") from exc
        digest = hashlib.sha256(raw).hexdigest()
        if len(raw) > MAX_ATTACHMENT_BYTES or item.get("size_bytes") != len(raw) or item.get("sha256") != digest:
            raise ValueError(f"Attachment integrity check failed for {filename}")
        total += len(raw)
        if total > MAX_TOTAL_ATTACHMENT_BYTES:
            raise ValueError("Attachments exceed the total import size limit")
        try:
            with Image.open(io.BytesIO(raw)) as image:
                if image.width < 1 or image.height < 1 or image.width * image.height > 40_000_000:
                    raise ValueError(f"Attachment dimensions exceed limit for {filename}")
                expected_formats = {"jpg": {"JPEG"}, "jpeg": {"JPEG"}, "png": {"PNG"}, "webp": {"WEBP"}, "gif": {"GIF"}, "tif": {"TIFF"}, "tiff": {"TIFF"}}
                if image.format not in expected_formats.get(filename.rsplit(".", 1)[1], set()):
                    raise ValueError(f"Attachment extension does not match its image content: {filename}")
                image.verify()
        except (UnidentifiedImageError, OSError) as exc:
            raise ValueError(f"Attachment is not a valid image: {filename}") from exc
        suffix = filename.rsplit(".", 1)[1]
        new_name = f"{uuid.uuid4().hex}.{suffix}"
        remap[filename] = new_name
        files.append((UPLOADS_DIR / new_name, raw))

    _collect_upload_refs(bundle.get("investigations", []), refs := set())
    if not refs.issubset(seen):
        raise ValueError("Bundle references an attachment that is not included")

    written: list[Path] = []
    try:
        UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
        for path, raw in files:
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "wb") as stream:
                stream.write(raw)
            written.append(path)
    except Exception:
        for path in written:
            path.unlink(missing_ok=True)
        raise
    try:
        db.add_all(UploadedMedia(filename=name, owner_id=owner_id) for name in remap.values())
        db.flush()
    except Exception:
        for path in written:
            path.unlink(missing_ok=True)
        raise
    return remap, written

def _parse_datetime(value: Any, default: datetime | None = None) -> datetime | None:
    if value in (None, ""):
        return default
    if not isinstance(value, str):
        raise ValueError("Bundle timestamp must be an ISO-8601 string")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("Bundle contains an invalid ISO-8601 timestamp") from exc
    return parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed


def _safe_list(raw: str | None) -> list[Any]:
    try:
        v = json.loads(raw or "[]")
        return v if isinstance(v, list) else []
    except json.JSONDecodeError:
        return []


def export_investigations_bundle(
    db: Session, owner_id: int, include_hidden: bool = True, investigation_id: int | None = None,
) -> dict[str, Any]:
    """Serialize owner-scoped investigation content as a checksummed portable JSON bundle."""
    q = db.query(Investigation).filter(Investigation.owner_id == owner_id)
    if investigation_id is not None:
        q = q.filter(Investigation.id == investigation_id)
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
                    "created_at": t.created_at.isoformat() if t.created_at else None,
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
                    "first_seen": e.first_seen.isoformat() if e.first_seen else None,
                    "last_seen": e.last_seen.isoformat() if e.last_seen else None,
                }
                for e in entities
            ],
            "evidence": [
                {
                    "legacy_id": ev.id,
                    "legacy_entity_id": ev.entity_id,
                    "collected_at": ev.collected_at.isoformat() if ev.collected_at else None,
                    "retrieved_at": ev.retrieved_at.isoformat() if ev.retrieved_at else None,
                    "publication_at": ev.publication_at.isoformat() if ev.publication_at else None,
                    "expires_at": ev.expires_at.isoformat() if ev.expires_at else None,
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
                    "legacy_id": r.id,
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
                    "first_seen": r.first_seen.isoformat() if r.first_seen else None,
                    "last_seen": r.last_seen.isoformat() if r.last_seen else None,
                }
                for r in relationships
            ],
            "hypotheses": [
                {
                    "legacy_id": h.id,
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
                    "created_at": h.created_at.isoformat() if h.created_at else None,
                    "updated_at": h.updated_at.isoformat() if h.updated_at else None,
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
                    "detected_at": c.detected_at.isoformat() if c.detected_at else None,
                    "updated_at": c.updated_at.isoformat() if c.updated_at else None,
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
                    "created_at": p.created_at.isoformat() if p.created_at else None,
                    "updated_at": p.updated_at.isoformat() if p.updated_at else None,
                }
                for p in ai_prompts
            ],
            "annotations": [
                {
                    "target_kind": a.target_kind,
                    "target_id": a.target_id,
                    "note": a.note,
                    "tags_json": a.tags_json,
                    "created_at": a.created_at.isoformat() if a.created_at else None,
                    "updated_at": a.updated_at.isoformat() if a.updated_at else None,
                }
                for a in annotations
            ],
        })

    bundle: dict[str, Any] = {
        "schema": "argus.investigations.bundle.v1",
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "total_investigations": len(exported),
        "investigations": exported,
    }
    attachments, missing_attachments = _read_export_attachments(bundle)
    bundle["attachments"] = attachments
    bundle["attachment_warnings"] = [
        {"filename": name, "warning": "Referenced upload was not present in local media storage"}
        for name in missing_attachments
    ]
    bundle["integrity"] = {"algorithm": "sha256", "digest": _bundle_digest(bundle)}
    if len(_canonical_json(bundle)) > MAX_BUNDLE_BYTES:
        raise ValueError("Export exceeds the 50 MiB portability size limit")
    return bundle


def duplicate_investigation(db: Session, owner_id: int, investigation_id: int) -> dict[str, Any]:
    bundle = export_investigations_bundle(db, owner_id, investigation_id=investigation_id)
    if not bundle["investigations"]:
        raise ValueError("Investigation not found")
    case = bundle["investigations"][0]
    now = datetime.now(timezone.utc).isoformat()
    case.update({
        "title": f"{case['title'][:173]} (copy)",
        "created_at": now,
        "updated_at": now,
        "status": "pending",
        "is_hidden": False,
        "exclude_from_correlation": True,
    })
    bundle["integrity"]["digest"] = _bundle_digest(bundle)
    copied = import_investigations_bundle(db, owner_id, bundle)
    return copied["investigations"][0]



def _import_validated_bundle(db: Session, owner_id: int, raw_bundle: dict[str, Any] | list[Any]) -> dict[str, Any]:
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
            created_at=_parse_datetime(item.get("created_at"), datetime.now(timezone.utc)),
            updated_at=_parse_datetime(item.get("updated_at"), datetime.now(timezone.utc)),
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
                created_at=_parse_datetime(t.get("created_at"), datetime.now(timezone.utc)),
            ))
        db.flush()

        ent_map: dict[Any, int] = {}
        seen_ent_keys: dict[tuple[str, str], int] = {}
        for e in item.get("entities") or []:
            if not isinstance(e, dict) or not e.get("value"):
                continue
            etype = str(e.get("entity_type") or "domain")[:40]
            norm_v = str(e.get("normalized_value") or e.get("value"))[:500]
            entity_key = (etype, norm_v)
            if entity_key in seen_ent_keys:
                if e.get("legacy_id") is not None:
                    ent_map[e["legacy_id"]] = seen_ent_keys[entity_key]
                continue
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
                first_seen=_parse_datetime(e.get("first_seen"), datetime.now(timezone.utc)),
                last_seen=_parse_datetime(e.get("last_seen"), datetime.now(timezone.utc)),
            )
            db.add(row)
            db.flush()
            seen_ent_keys[entity_key] = row.id
            if e.get("legacy_id") is not None:
                ent_map[e["legacy_id"]] = row.id

        ev_map: dict[Any, int] = {}
        for ev in item.get("evidence") or []:
            if not isinstance(ev, dict):
                continue
            legacy_entity_id = ev.get("legacy_entity_id")
            if legacy_entity_id is not None and legacy_entity_id not in ent_map:
                raise ValueError("Evidence references an unknown entity ID")
            row = Evidence(
                investigation_id=inv.id,
                entity_id=ent_map.get(legacy_entity_id),
                collected_at=_parse_datetime(ev.get("collected_at"), datetime.now(timezone.utc)),
                retrieved_at=_parse_datetime(ev.get("retrieved_at"), datetime.now(timezone.utc)),
                publication_at=_parse_datetime(ev.get("publication_at")),
                expires_at=_parse_datetime(ev.get("expires_at")),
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

        seen_rel_keys: dict[tuple[int, int, str], int] = {}
        rel_map: dict[Any, int] = {}
        for r in item.get("relationships") or []:
            if not isinstance(r, dict):
                continue
            src_id = ent_map.get(r.get("legacy_source_entity_id"))
            dst_id = ent_map.get(r.get("legacy_target_entity_id"))
            rtype = str(r.get("relationship_type") or "related_to")[:64]
            if not src_id or not dst_id:
                raise ValueError("Relationship references an unknown entity ID")
            rel_key = (src_id, dst_id, rtype)
            if rel_key in seen_rel_keys:
                if r.get("legacy_id") is not None:
                    rel_map[r["legacy_id"]] = seen_rel_keys[rel_key]
                continue
            legacy_evidence_ids = r.get("legacy_evidence_ids") or []
            if not isinstance(legacy_evidence_ids, list) or any(eid not in ev_map for eid in legacy_evidence_ids):
                raise ValueError("Relationship references an unknown evidence ID")
            mapped_ev_ids = [ev_map[eid] for eid in legacy_evidence_ids]
            relationship = Relationship(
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
                first_seen=_parse_datetime(r.get("first_seen"), datetime.now(timezone.utc)),
                last_seen=_parse_datetime(r.get("last_seen"), datetime.now(timezone.utc)),
            )
            db.add(relationship)
            db.flush()
            seen_rel_keys[rel_key] = relationship.id
            if r.get("legacy_id") is not None:
                rel_map[r["legacy_id"]] = relationship.id

        hypothesis_map: dict[Any, int] = {}
        for h in item.get("hypotheses") or []:
            if not isinstance(h, dict) or not h.get("title"):
                continue
            supporting_ids = h.get("legacy_supporting_evidence_ids") or []
            contradictory_ids = h.get("legacy_contradictory_evidence_ids") or []
            if (not isinstance(supporting_ids, list) or not isinstance(contradictory_ids, list)
                    or any(eid not in ev_map for eid in supporting_ids + contradictory_ids)):
                raise ValueError("Hypothesis references an unknown evidence ID")
            hypothesis = Hypothesis(
                investigation_id=inv.id,
                title=str(h["title"])[:220],
                description=str(h.get("description") or ""),
                hypothesis_type=str(h.get("hypothesis_type") or "analytical")[:64],
                confidence=float(h.get("confidence") if h.get("confidence") is not None else 0.5),
                supporting_evidence_ids_json=json.dumps([ev_map[x] for x in supporting_ids]),
                contradictory_evidence_ids_json=json.dumps([ev_map[x] for x in contradictory_ids]),
                assumptions_json=str(h.get("assumptions_json") or "[]"),
                missing_evidence_json=str(h.get("missing_evidence_json") or "[]"),
                recommended_steps_json=str(h.get("recommended_steps_json") or "[]"),
                status=str(h.get("status") or "active")[:32],
                generated_by=str(h.get("generated_by") or "imported")[:64],
                created_at=_parse_datetime(h.get("created_at"), datetime.now(timezone.utc)),
                updated_at=_parse_datetime(h.get("updated_at"), datetime.now(timezone.utc)),
            )
            db.add(hypothesis)
            db.flush()
            if h.get("legacy_id") is not None:
                hypothesis_map[h["legacy_id"]] = hypothesis.id

        for c in item.get("contradictions") or []:
            if not isinstance(c, dict) or not c.get("title"):
                continue
            legacy_contradiction_evidence_ids = c.get("legacy_evidence_ids") or []
            if not isinstance(legacy_contradiction_evidence_ids, list) or any(eid not in ev_map for eid in legacy_contradiction_evidence_ids):
                raise ValueError("Contradiction references an unknown evidence ID")
            legacy_contradiction_entity_id = c.get("legacy_entity_id")
            if legacy_contradiction_entity_id is not None and legacy_contradiction_entity_id not in ent_map:
                raise ValueError("Contradiction references an unknown entity ID")
            db.add(Contradiction(
                investigation_id=inv.id,
                entity_id=ent_map.get(legacy_contradiction_entity_id),
                category=str(c.get("category") or "general")[:64],
                severity=str(c.get("severity") or "medium")[:24],
                title=str(c["title"])[:220],
                explanation=str(c.get("explanation") or ""),
                claim_a_json=str(c.get("claim_a_json") or "{}"),
                claim_b_json=str(c.get("claim_b_json") or "{}"),
                evidence_ids_json=json.dumps([ev_map[x] for x in legacy_contradiction_evidence_ids]),
                status=str(c.get("status") or "unresolved")[:32],
                resolution_note=str(c.get("resolution_note") or ""),
                detected_at=_parse_datetime(c.get("detected_at"), datetime.now(timezone.utc)),
                updated_at=_parse_datetime(c.get("updated_at"), datetime.now(timezone.utc)),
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
                created_at=_parse_datetime(p.get("created_at"), datetime.now(timezone.utc)),
                updated_at=_parse_datetime(p.get("updated_at"), datetime.now(timezone.utc)),
            ))

        annotation_id_maps = {
            "entity": ent_map,
            "evidence": ev_map,
            "relationship": rel_map,
            "hypothesis": hypothesis_map,
        }
        for a in item.get("annotations") or []:
            if not isinstance(a, dict) or not a.get("note"):
                continue
            target_kind = str(a.get("target_kind") or "investigation")[:40]
            old_target_id = a.get("target_id")
            if target_kind == "investigation":
                mapped_target_id = inv.id
            elif old_target_id is None:
                mapped_target_id = None
            elif target_kind in annotation_id_maps:
                mapped_target_id = annotation_id_maps[target_kind].get(old_target_id)
                if mapped_target_id is None:
                    raise ValueError(f"Annotation references an unknown {target_kind} ID")
            else:
                raise ValueError("Annotation has an unsupported target kind")
            db.add(AnalystAnnotation(
                owner_id=owner_id,
                investigation_id=inv.id,
                target_kind=target_kind,
                target_id=mapped_target_id,
                note=str(a["note"]),
                tags_json=str(a.get("tags_json") or "[]"),
                created_at=_parse_datetime(a.get("created_at"), datetime.now(timezone.utc)),
                updated_at=_parse_datetime(a.get("updated_at"), datetime.now(timezone.utc)),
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


def import_investigations_bundle(db: Session, owner_id: int, raw_bundle: dict[str, Any] | list[Any]) -> dict[str, Any]:
    """Verify, safely remap upload references, and import a bounded portable bundle."""
    written: list[Path] = []
    try:
        try:
            encoded = _canonical_json(raw_bundle)
        except (TypeError, ValueError) as exc:
            raise ValueError("Bundle must contain valid JSON values") from exc
        if len(encoded) > MAX_BUNDLE_BYTES:
            raise ValueError("Import exceeds the 50 MiB portability size limit")

        if isinstance(raw_bundle, dict):
            schema = raw_bundle.get("schema")
            if schema == "argus.investigations.bundle.v1":
                integrity = raw_bundle.get("integrity")
                if not isinstance(integrity, dict) or integrity.get("algorithm") != "sha256":
                    raise ValueError("Bundle integrity metadata is missing or unsupported")
                if integrity.get("digest") != _bundle_digest(raw_bundle):
                    raise ValueError("Bundle integrity check failed; the file may be damaged or modified")
            elif "integrity" in raw_bundle:
                raise ValueError("Unsupported bundle schema or integrity algorithm")
            if schema == "argus.investigations.bundle.v1":
                items = raw_bundle.get("investigations")
                if not isinstance(items, list):
                    raise ValueError("Invalid investigations list")
                if raw_bundle.get("total_investigations") != len(items):
                    raise ValueError("Investigation count does not match bundle contents")
            elif isinstance(raw_bundle.get("investigations"), list):
                items = raw_bundle["investigations"]
            elif raw_bundle.get("title") and raw_bundle.get("target"):
                items = [raw_bundle]
            else:
                items = []
            if len(items) > 200:
                raise ValueError("A bundle may contain at most 200 investigations")
            total_rows = 0
            row_fields = ("targets", "entities", "evidence", "relationships", "hypotheses", "contradictions", "ai_task_prompts", "annotations")
            for item in items:
                if not isinstance(item, dict):
                    raise ValueError("Each investigation entry must be an object")
                if not str(item.get("title") or "").strip() or not str(item.get("target") or "").strip():
                    raise ValueError("Every investigation requires a non-empty title and target")
                for field in row_fields:
                    rows = item.get(field, [])
                    if rows is not None and not isinstance(rows, list):
                        raise ValueError(f"Invalid {field} list in investigation bundle")
                    if any(not isinstance(row, dict) for row in (rows or [])):
                        raise ValueError(f"Every item in {field} must be an object")
                    total_rows += len(rows or [])
                    if total_rows > 250_000:
                        raise ValueError("Bundle contains too many investigation records")
        elif isinstance(raw_bundle, list):
            if len(raw_bundle) > 200:
                raise ValueError("A bundle may contain at most 200 investigations")
            items = raw_bundle
            for item in items:
                if not isinstance(item, dict) or not str(item.get("title") or "").strip() or not str(item.get("target") or "").strip():
                    raise ValueError("Every investigation requires a non-empty title and target")
                for field in ("targets", "entities", "evidence", "relationships", "hypotheses", "contradictions", "ai_task_prompts", "annotations"):
                    rows = item.get(field, [])
                    if rows is not None and (not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows)):
                        raise ValueError(f"Invalid {field} list in investigation bundle")
        else:
            raise ValueError("Invalid ARGUS bundle")

        remap: dict[str, str] = {}
        if isinstance(raw_bundle, dict):
            remap, written = _validate_and_store_attachments(raw_bundle, db, owner_id)
            if remap:
                raw_bundle = {**raw_bundle, "investigations": _replace_upload_refs(items, remap)}
        elif any(UPLOAD_REF_RE.search(str(item)) for item in raw_bundle):
            raise ValueError("Legacy upload references cannot be imported without bundled attachments")

        result = _import_validated_bundle(db, owner_id, raw_bundle)
        return result
    except Exception as exc:
        db.rollback()
        for path in written:
            path.unlink(missing_ok=True)
        if isinstance(exc, ValueError):
            raise
        raise ValueError(f"Bundle import failed validation: {type(exc).__name__}") from exc
