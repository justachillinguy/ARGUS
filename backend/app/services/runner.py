"""Durable task-queue investigation runner with caching, bounded concurrency, pause/resume, and SSE events."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import json
import threading
import time
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.collectors.base import CollectionResult
from app.collectors.registry import COLLECTORS, collectors_for
from app.core.database import SessionLocal
from app.core.logging import get_logger
from app.models import Entity, Investigation, InvestigationTask, ModuleRun, ProviderCache, User
from app.services.analysis import refresh_investigation_summary
from app.services.contradictions import detect_contradictions
from app.services.correlation import persist_result
from app.services.enrichment import run_dynamic_enrichment
from app.services.events import event_bus
from app.services.planner import effective_limits, plan_followup_tasks, plan_initial_tasks
from app.services.resolution import run_entity_resolution
from app.services.temporal import capture_snapshot
from app.services.task_queue import LeaseHeartbeat, TaskLeaseLost, claim_next_task, clear_lease, new_worker_id, verify_task_lease


_HOST_LAST_CALL: dict[str, float] = {}
_RATE_LOCK = threading.Lock()
_log = get_logger("runner")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _respect_rate_limit(collector) -> None:
    rpm = max(1, int(getattr(collector, "rate_limit_rpm", 30) or 30))
    min_interval = min(1.5, 60.0 / rpm)
    key = collector.module_id.split(".")[0]
    with _RATE_LOCK:
        last = _HOST_LAST_CALL.get(key, 0.0)
        now_m = time.monotonic()
        wait = (last + min_interval) - now_m
        if wait > 0:
            time.sleep(min(wait, 0.5))
        _HOST_LAST_CALL[key] = time.monotonic()


def _cache_key(module_id: str, target_value: str) -> str:
    # Older username results can contain site shells incorrectly recorded as profiles.
    namespace = "username.platforms:profile-proof-v2" if module_id == "username.platforms" else module_id
    return hashlib.sha256(f"{namespace}:{target_value.strip().lower()}".encode()).hexdigest()


def _load_cached_result(db: Session, module_id: str, target_value: str) -> CollectionResult | None:
    key = _cache_key(module_id, target_value)
    row = db.query(ProviderCache).filter_by(cache_key=key).first()
    if not row:
        return None
    expires = row.expires_at
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)
    if _now() > expires:
        return None
    try:
        payload = json.loads(row.response_json or "{}")
    except json.JSONDecodeError:
        return None
    return CollectionResult(
        entities=payload.get("entities", []),
        relationships=payload.get("relationships", []),
        evidence=payload.get("evidence", []),
        warnings=payload.get("warnings", []),
        metadata={
            "cache_hit": True,
            "cache_fetched_at": row.fetched_at.isoformat() if row.fetched_at else None,
            "cache_expires_at": row.expires_at.isoformat() if row.expires_at else None,
        },
    )


def _save_cached_result(db: Session, collector, target_value: str, result: CollectionResult) -> None:
    ttl = int(getattr(collector, "cache_ttl_seconds", 900))
    if ttl <= 0:
        return
    key = _cache_key(collector.module_id, target_value)
    payload = json.dumps({
        "entities": result.entities,
        "relationships": result.relationships,
        "evidence": result.evidence,
        "warnings": result.warnings,
    }, ensure_ascii=False)
    now = _now()
    row = db.query(ProviderCache).filter_by(cache_key=key).first()
    if row:
        row.response_json = payload
        row.fetched_at = now
        row.expires_at = now + timedelta(seconds=ttl)
    else:
        db.add(ProviderCache(
            cache_key=key,
            module_id=collector.module_id,
            target_value=target_value,
            response_json=payload,
            fetched_at=now,
            expires_at=now + timedelta(seconds=ttl),
        ))
    db.commit()


def recover_interrupted_tasks(db: Session) -> int:
    """Requeue only expired/legacy unleased task claims; preserve live worker leases."""
    now = _now()
    expired = db.query(InvestigationTask).filter(
        InvestigationTask.status == "running",
        or_(InvestigationTask.lease_expires_at.is_(None), InvestigationTask.lease_expires_at <= now),
    ).all()
    affected_investigations: set[int] = set()
    for task in expired:
        affected_investigations.add(task.investigation_id)
        run = db.query(ModuleRun).filter_by(task_id=task.id).order_by(ModuleRun.id.desc()).first()
        if task.retry_count < task.max_retries:
            task.retry_count += 1
            task.status = "queued"
            task.scheduled_at = now + timedelta(seconds=min(3600, 5 * (2 ** (task.retry_count - 1))))
            task.error_message = f"Recovered expired worker lease (attempt {task.retry_count}/{task.max_retries})."
            if run:
                run.status = "pending"
                run.error_message = task.error_message
                run.finished_at = None
        else:
            task.status = "dead_letter"
            task.finished_at = now
            task.error_message = "Worker lease expired after maximum attempts; no automatic retry is scheduled and operator intervention is required."
            if run:
                run.status = "failed"
                run.error_message = task.error_message
                run.finished_at = now
        clear_lease(task)
    for investigation_id in affected_investigations:
        investigation = db.query(Investigation).filter_by(id=investigation_id).first()
        if investigation and investigation.status == "running":
            investigation.status = "pending"
    db.commit()
    return len(expired)


def execute_investigation(investigation_id: int, requested_module_ids: list[str] | None = None):
    db: Session = SessionLocal()
    try:
        investigation = db.query(Investigation).filter_by(id=investigation_id).first()
        if not investigation:
            return

        # Ensure queued tasks exist (supports both schedule_module_runs + direct test invocation)
        queued = (
            db.query(InvestigationTask)
            .filter_by(investigation_id=investigation_id, status="queued")
            .count()
        )
        if queued == 0:
            plan_initial_tasks(db, investigation, requested_module_ids)

        limits = effective_limits(investigation)
        investigation.status = "running"
        investigation.paused_at = None
        db.commit()
        _log.info("investigation started", extra={"structured": {"investigation_id": investigation_id, "mode": investigation.mode, "max_hops": limits["max_hops"]}})
        event_bus.publish(investigation_id, "investigation.started", {"mode": investigation.mode, "max_hops": limits["max_hops"]}, db=db)

        failed = 0
        completed = 0
        worker_id = new_worker_id()

        while True:
            db.refresh(investigation)
            if investigation.status in {"cancelled", "paused"}:
                if investigation.status == "paused":
                    db.query(InvestigationTask).filter_by(investigation_id=investigation_id, status="queued").update({"status": "paused"})
                    db.commit()
                    event_bus.publish(investigation_id, "investigation.paused", {}, db=db)
                else:
                    event_bus.publish(investigation_id, "investigation.cancelled", {}, db=db)
                break

            task = claim_next_task(db, investigation_id, worker_id)
            if not task:
                recover_interrupted_tasks(db)
                queued_count = db.query(InvestigationTask).filter_by(investigation_id=investigation_id, status="queued").count()
                running_count = db.query(InvestigationTask).filter_by(investigation_id=investigation_id, status="running").count()
                if queued_count or running_count:
                    time.sleep(0.2)
                    continue
                break

            collector = COLLECTORS.get(task.module_id)
            run = db.query(ModuleRun).filter_by(task_id=task.id).order_by(ModuleRun.id.desc()).first()
            if run is None:
                run = ModuleRun(
                    investigation_id=investigation_id,
                    module_id=task.module_id,
                    task_id=task.id,
                    hop_depth=task.hop_depth,
                    priority=task.priority,
                    target_value=task.target_value,
                )
                db.add(run)
                db.flush()

            if collector is None or collector.execution_disabled_reason or task.target_type not in collector.supported_types:
                task.status = "failed"
                task.error_message = (
                    f"Unknown module '{task.module_id}'" if collector is None
                    else collector.execution_disabled_reason or "This source no longer supports the task target type."
                )
                task.finished_at = _now()
                clear_lease(task)
                run.status = "failed"
                run.error_message = task.error_message
                run.finished_at = _now()
                db.commit()
                failed += 1
                continue

            owner = db.query(User).filter_by(id=investigation.owner_id).first()
            if owner and owner.is_guest and (collector.risk != "passive" or bool(collector.required_credentials)):
                task.status = "failed"
                task.error_message = "Skipped for guest session: active or credentialed module requires a registered account."
                task.finished_at = _now()
                clear_lease(task)
                run.status = "failed"
                run.error_message = task.error_message
                run.finished_at = _now()
                db.commit()
                failed += 1
                continue

            task.status = "running"
            task.started_at = _now()
            run.status = "running"
            run.started_at = _now()
            db.commit()
            event_bus.publish(investigation_id, "task.started", {"task_id": task.id, "module_id": task.module_id, "target": task.target_value, "hop": task.hop_depth}, db=db)
            lease_heartbeat = None
            try:
                lease_heartbeat = LeaseHeartbeat(task.id, worker_id).start()
                before_ids = {e.id for e in db.query(Entity.id).filter_by(investigation_id=investigation_id).all()}
                cached_result = None
                if not limits["bypass_cache"] and collector.cache_ttl_seconds > 0:
                    cached_result = _load_cached_result(db, collector.module_id, task.target_value)
                if cached_result is not None:
                    result = cached_result
                    run.cache_hit = True
                else:
                    _respect_rate_limit(collector)
                    result = collector.collect(task.target_value)
                    verify_task_lease(db, task.id, worker_id)
                    _save_cached_result(db, collector, task.target_value, result)

                verify_task_lease(db, task.id, worker_id)
                added_entities, evidence_count = persist_result(db, investigation_id, collector, result)
                verify_task_lease(db, task.id, worker_id)
                task.status = "completed"
                task.finished_at = _now()
                clear_lease(task)
                task.result_summary_json = json.dumps({"added_entities": added_entities, "evidence_count": evidence_count, "cache_hit": run.cache_hit})
                run.status = "completed"
                run.found_count = added_entities + evidence_count
                run.error_message = "\n".join(result.warnings)
                run.finished_at = _now()
                db.commit()
                if lease_heartbeat:
                    lease_heartbeat.stop()
                completed += 1

                # Dynamic follow-up planning for newly discovered entities
                if limits["allow_followups"] and added_entities > 0:
                    new_entities = (
                        db.query(Entity)
                        .filter(Entity.investigation_id == investigation_id, ~Entity.id.in_(before_ids) if before_ids else True)
                        .all()
                    )
                    followups = plan_followup_tasks(db, investigation, task, new_entities)
                    if followups:
                        event_bus.publish(investigation_id, "planner.scheduled", {"count": len(followups), "hop": task.hop_depth + 1}, db=db)

                event_bus.publish(
                    investigation_id,
                    "task.completed",
                    {"task_id": task.id, "module_id": task.module_id, "added_entities": added_entities, "evidence_count": evidence_count, "cache_hit": run.cache_hit},
                    db=db,
                )
            except Exception as exc:
                db.rollback()
                task_id = task.id
                run_id = run.id
                if lease_heartbeat:
                    lease_heartbeat.stop()
                task = db.query(InvestigationTask).filter_by(id=task_id).first()
                run = db.query(ModuleRun).filter_by(id=run_id).first()
                if task and (task.status != "running" or task.lease_owner != worker_id):
                    continue
                err_text = f"{type(exc).__name__}: {str(exc)[:650]}"
                if task and task.retry_count < task.max_retries and not isinstance(exc, ValueError):
                    task.retry_count += 1
                    task.status = "queued"
                    task.priority = max(10, task.priority - 15)
                    task.error_message = f"Retry {task.retry_count}/{task.max_retries}: {err_text}"
                    task.scheduled_at = _now() + timedelta(seconds=min(300, 2 ** task.retry_count))
                    clear_lease(task)
                    if run:
                        run.status = "pending"
                        run.error_message = task.error_message
                    db.commit()
                    event_bus.publish(investigation_id, "task.retrying", {"task_id": task.id, "module_id": task.module_id, "attempt": task.retry_count}, db=db)
                else:
                    if task:
                        task.status = "failed"
                        task.error_message = err_text
                        task.finished_at = _now()
                        clear_lease(task)
                    if run:
                        run.status = "failed"
                        run.error_message = err_text
                        run.finished_at = _now()
                    db.commit()
                    failed += 1
                    _log.warning("collector task failed", extra={"structured": {"investigation_id": investigation_id, "module_id": collector.module_id, "error": err_text[:200]}})
                    event_bus.publish(investigation_id, "task.failed", {"task_id": task.id if task else None, "module_id": collector.module_id, "error": err_text}, db=db)

        db.refresh(investigation)
        if investigation.status not in {"cancelled", "paused"}:
            completed = db.query(InvestigationTask).filter_by(investigation_id=investigation_id, status="completed").count()
            failed = db.query(InvestigationTask).filter(
                InvestigationTask.investigation_id == investigation_id,
                InvestigationTask.status.in_(["failed", "dead_letter"]),
            ).count()
            if not requested_module_ids and investigation.mode not in {"quick", "manual"}:
                run_dynamic_enrichment(db, investigation)
            if failed and completed:
                investigation.status = "partially_completed"
            elif failed and not completed:
                investigation.status = "failed"
            else:
                investigation.status = "completed"
            investigation.updated_at = _now()
            db.commit()

        # Post-collection intelligence passes
        if investigation.status not in {"cancelled", "paused"}:
            run_entity_resolution(db, investigation)
            detect_contradictions(db, investigation)
            capture_snapshot(db, investigation)
            refresh_investigation_summary(db, investigation)
            event_bus.publish(investigation_id, "investigation.completed", {"status": investigation.status}, db=db)
    finally:
        db.close()


def schedule_module_runs(db: Session, investigation: Investigation, module_ids: list[str] | None = None) -> list[int]:
    tasks = plan_initial_tasks(db, investigation, module_ids)
    runs = (
        db.query(ModuleRun)
        .filter(ModuleRun.task_id.in_([t.id for t in tasks]))
        .all()
    ) if tasks else []
    return [r.id for r in runs]


def pause_investigation_tasks(db: Session, investigation: Investigation) -> int:
    investigation.status = "paused"
    investigation.paused_at = _now()
    updated = db.query(InvestigationTask).filter_by(investigation_id=investigation.id, status="queued").update({"status": "paused"})
    db.commit()
    event_bus.publish(investigation.id, "investigation.paused", {"paused_tasks": updated}, db=db)
    return updated


def resume_investigation_tasks(db: Session, investigation: Investigation) -> int:
    updated = db.query(InvestigationTask).filter_by(investigation_id=investigation.id, status="paused").update({"status": "queued"})
    investigation.status = "pending"
    investigation.paused_at = None
    db.commit()
    event_bus.publish(investigation.id, "investigation.resumed", {"queued_tasks": updated}, db=db)
    return updated
