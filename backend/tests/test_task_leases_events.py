import asyncio
from datetime import datetime, timedelta, timezone
import uuid

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
import pytest

from app.core.database import Base
from app.models import Investigation, InvestigationEvent, InvestigationTask
from app.services.events import InvestigationEventBus, format_sse, recent_persisted_events
from app.services.runner import recover_interrupted_tasks
from app.services.task_queue import TaskLeaseLost, claim_next_task, heartbeat_task, verify_task_lease


def make_session():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    return engine, sessionmaker(bind=engine, expire_on_commit=False)


def make_investigation(db):
    investigation = Investigation(
        public_id=f"test-event-lease-{uuid.uuid4()}", owner_id=1, title="Test", description="",
        target_type="domain", target="example.test", status="pending",
    )
    db.add(investigation)
    db.commit()
    return investigation


def make_task(db, investigation_id, *, priority=50, status="queued", lease_expires_at=None, retries=0, max_retries=2):
    task = InvestigationTask(
        investigation_id=investigation_id, module_id="test.module", target_type="domain",
        target_value="example.test", dedup_key=f"dedup-{priority}-{status}-{retries}",
        status=status, priority=priority, scheduled_at=datetime.now(timezone.utc) - timedelta(seconds=1),
        lease_owner="worker-stale" if status == "running" else "", lease_expires_at=lease_expires_at,
        retry_count=retries, max_retries=max_retries,
    )
    db.add(task)
    db.commit()
    return task


def test_claim_is_atomic_ordered_and_heartbeat_is_owner_bound():
    _, Session = make_session()
    with Session() as db:
        inv = make_investigation(db)
        low = make_task(db, inv.id, priority=10)
        high = make_task(db, inv.id, priority=90)
        now = datetime.now(timezone.utc)
        claimed = claim_next_task(db, inv.id, "worker-A", now=now)
        assert claimed.id == high.id
        assert claimed.status == "running" and claimed.lease_owner == "worker-A"
        assert claimed.lease_expires_at.replace(tzinfo=timezone.utc) > now
        assert claim_next_task(db, inv.id, "worker-A", now=now).id == low.id
        assert not heartbeat_task(db, high.id, "worker-B", now=now)
        assert heartbeat_task(db, high.id, "worker-A", now=now)
        verify_task_lease(db, high.id, "worker-A", now=now)
        with pytest.raises(TaskLeaseLost):
            verify_task_lease(db, high.id, "worker-B", now=now)
        with pytest.raises(TaskLeaseLost):
            verify_task_lease(db, high.id, "worker-A", now=now + timedelta(hours=1))


def test_expired_claim_requeues_with_backoff_then_dead_letters():
    _, Session = make_session()
    with Session() as db:
        inv = make_investigation(db)
        now = datetime.now(timezone.utc)
        retry = make_task(db, inv.id, status="running", lease_expires_at=now - timedelta(seconds=5), retries=0)
        dead = make_task(db, inv.id, status="running", lease_expires_at=now - timedelta(seconds=5), retries=2, max_retries=2)
        assert recover_interrupted_tasks(db) == 2
        db.refresh(retry)
        db.refresh(dead)
        assert retry.status == "queued" and retry.retry_count == 1
        assert retry.lease_owner == "" and retry.lease_expires_at is None
        assert retry.scheduled_at.replace(tzinfo=timezone.utc) > now
        assert dead.status == "dead_letter"
        assert dead.finished_at is not None


def test_live_event_queue_overflow_is_bounded_and_keeps_latest_wakeup():
    queue = asyncio.Queue(maxsize=1)
    queue.put_nowait({"id": 1})

    # This callback runs on the subscriber loop; a full queue must not raise QueueFull.
    InvestigationEventBus._enqueue_live_event(queue, {"id": 2})

    assert queue.qsize() == 1
    assert queue.get_nowait() == {"id": 2}


def test_unsubscribe_removes_empty_investigation_subscriber_bucket():
    bus = InvestigationEventBus()
    loop = asyncio.new_event_loop()
    try:
        queue = bus.subscribe(7, loop)
        bus.unsubscribe(7, queue)
        assert 7 not in bus._subscribers
    finally:
        loop.close()


def test_persisted_events_are_investigation_scoped_and_replayable_by_id():
    _, Session = make_session()
    bus = InvestigationEventBus()
    with Session() as db:
        inv = make_investigation(db)
        other = make_investigation(db)
        bus.publish(inv.id, "task.completed", {"task_id": 4}, db=db)
        bus.publish(inv.id, "task.failed", {"task_id": 5}, db=db)
        bus.publish(other.id, "investigation.started", {}, db=db)

        page = recent_persisted_events(db, inv.id, after_id=0, limit=10)
        assert [event["type"] for event in page] == ["task.completed", "task.failed"]
        assert page[0]["payload"] == {"task_id": 4}
        assert len(recent_persisted_events(db, inv.id, after_id=page[0]["id"])) == 1
        assert len(db.query(InvestigationEvent).filter_by(investigation_id=other.id).all()) == 1
        assert format_sse(page[0]).startswith(f"id: {page[0]['id']}\nevent: task.completed\n")


def test_sse_wakeup_replays_older_database_rows_before_the_notified_event(monkeypatch):
    from app import main

    _, session = make_session()
    with session() as db:
        investigation_id = make_investigation(db).id
    bus = InvestigationEventBus()
    monkeypatch.setattr(main, "event_bus", bus)
    monkeypatch.setattr(main, "_ephemeral_db", session)
    monkeypatch.setattr(main, "resolve_bearer_user", lambda *_args, **_kwargs: object())
    monkeypatch.setattr(main, "owned_investigation", lambda *_args: None)

    async def newest_notification(awaitable, timeout):
        awaitable.close()
        with session() as db:
            bus.publish(investigation_id, "task.first", {}, db=db)
            bus.publish(investigation_id, "task.second", {}, db=db)
            return recent_persisted_events(db, investigation_id)[-1]

    monkeypatch.setattr(main.asyncio, "wait_for", newest_notification)

    async def consume():
        request = type("Request", (), {"url": type("URL", (), {"path": "/events"})()})()
        response = await main.stream_investigation_events(investigation_id, request, None, None, 0)
        stream = response.body_iterator
        try:
            assert "event: task.first" in await anext(stream)
            assert "event: task.second" in await anext(stream)
        finally:
            await stream.aclose()

    asyncio.run(consume())
