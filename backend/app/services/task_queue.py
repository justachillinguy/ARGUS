"""Atomic SQL task claims and leases for SQLite/PostgreSQL-backed local workers.

This lease layer prevents duplicate claims and permits stale-lease recovery. It does not
turn FastAPI BackgroundTasks into an independent/distributed worker service.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import threading
import uuid

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.database import SessionLocal
from app.models import InvestigationTask

DEFAULT_LEASE_SECONDS = 180
HEARTBEAT_INTERVAL_SECONDS = 30


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_worker_id() -> str:
    return f"local-{uuid.uuid4().hex}"


def claim_next_task(
    db: Session,
    investigation_id: int,
    worker_id: str,
    *,
    lease_seconds: int = DEFAULT_LEASE_SECONDS,
    now: datetime | None = None,
) -> InvestigationTask | None:
    """Atomically claim one highest-priority due task with a conditional UPDATE."""
    now = now or utcnow()
    expires = now + timedelta(seconds=max(30, int(lease_seconds)))
    candidate_id = db.execute(
        select(InvestigationTask.id)
        .where(
            InvestigationTask.investigation_id == investigation_id,
            InvestigationTask.status == "queued",
            InvestigationTask.scheduled_at <= now,
        )
        .order_by(InvestigationTask.priority.desc(), InvestigationTask.hop_depth.asc(), InvestigationTask.id.asc())
        .limit(1)
    ).scalar_one_or_none()
    if candidate_id is None:
        return None
    result = db.execute(
        update(InvestigationTask)
        .where(InvestigationTask.id == candidate_id, InvestigationTask.status == "queued")
        .values(
            status="running", lease_owner=worker_id, lease_expires_at=expires,
            heartbeat_at=now, started_at=now,
        )
        .execution_options(synchronize_session=False)
    )
    db.commit()
    if result.rowcount != 1:
        return None
    db.expire_all()
    task = db.query(InvestigationTask).filter_by(id=candidate_id, lease_owner=worker_id, status="running").first()
    return task


def heartbeat_task(db: Session, task_id: int, worker_id: str, *, lease_seconds: int = DEFAULT_LEASE_SECONDS, now: datetime | None = None) -> bool:
    now = now or utcnow()
    result = db.execute(
        update(InvestigationTask)
        .where(InvestigationTask.id == task_id, InvestigationTask.status == "running", InvestigationTask.lease_owner == worker_id)
        .values(heartbeat_at=now, lease_expires_at=now + timedelta(seconds=max(30, int(lease_seconds))))
        .execution_options(synchronize_session=False)
    )
    db.commit()
    return result.rowcount == 1


class TaskLeaseLost(RuntimeError):
    pass


def verify_task_lease(db: Session, task_id: int, worker_id: str, *, now: datetime | None = None) -> None:
    """Fence writes if this worker no longer owns an unexpired task lease."""
    now = now or utcnow()
    row = db.query(InvestigationTask.status, InvestigationTask.lease_owner, InvestigationTask.lease_expires_at).filter_by(id=task_id).first()
    if not row or row.status != "running" or row.lease_owner != worker_id or not row.lease_expires_at:
        raise TaskLeaseLost("Task lease is no longer owned by this worker")
    expires = row.lease_expires_at
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)
    if expires <= now:
        raise TaskLeaseLost("Task lease expired before the operation could be committed")


def clear_lease(task: InvestigationTask) -> None:
    task.lease_owner = ""
    task.lease_expires_at = None
    task.heartbeat_at = None


class LeaseHeartbeat:
    """Refresh a task lease in a small independent DB session until stopped."""

    def __init__(self, task_id: int, worker_id: str, interval: int = HEARTBEAT_INTERVAL_SECONDS):
        self.task_id = task_id
        self.worker_id = worker_id
        self.interval = max(5, int(interval))
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name=f"argus-lease-{task_id}", daemon=True)

    def start(self) -> "LeaseHeartbeat":
        self._thread.start()
        return self

    def _run(self) -> None:
        while not self._stop.wait(self.interval):
            db = SessionLocal()
            try:
                if not heartbeat_task(db, self.task_id, self.worker_id):
                    return
            except Exception:
                db.rollback()
            finally:
                db.close()

    def stop(self) -> None:
        self._stop.set()
        if self._thread.is_alive():
            self._thread.join(timeout=2)
