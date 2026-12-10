from threading import Event
from time import monotonic, sleep

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from android_entry import local_only
from app.core.database import Base, get_db
from app.core.security import clear_rate_limits, get_current_user
from app.models import EmbeddedCaseJob, Entity, Evidence, Investigation, ModuleRun, Relationship, User
from app.services import android_jobs, android_runtime


def eventually(check, timeout=5):
    deadline = monotonic() + timeout
    while monotonic() < deadline:
        status = check()
        if status:
            return status
        sleep(0.02)
    raise AssertionError("The investigation did not reach the expected state.")


@pytest.fixture
def local_engine(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'queue.sqlite'}")
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    worker = android_jobs.AndroidWorker(sessions, retry_after=0.1)
    monkeypatch.setattr(android_jobs, "worker", worker)
    with sessions() as db:
        db.add_all([User(id=user_id, email=f"{user_id}@example.test", password_hash="fixture",
                         display_name=f"Guest {user_id}", is_guest=True) for user_id in (101, 102)])
        db.commit()

    def create(kind, value):
        with sessions() as db:
            item = Investigation(owner_id=101, public_id=f"{kind}-{value}", title="Fixture",
                                 target_type=kind, target=value)
            db.add(item)
            db.flush()
            db.add(Entity(investigation_id=item.id, entity_type=kind, value=value,
                          normalized_value=value.lower(), is_primary_target=True))
            db.commit()
            return item.id

    def db_dependency():
        with sessions() as db:
            yield db

    app = FastAPI()
    app.include_router(android_jobs.router)
    app.include_router(android_runtime.router)
    app.dependency_overrides[get_db] = db_dependency
    app.dependency_overrides[get_current_user] = lambda: User(id=101)

    @app.post("/api/v1/investigations/1/run")
    def must_not_run():
        pytest.fail("The embedded backend must not expose the generic runner")

    client = TestClient(local_only(app, "fixture"), headers={"x-argus-local-key": "fixture"})
    try:
        yield client, worker, sessions, create, app
    finally:
        worker.stop()
        clear_rate_limits()
        engine.dispose()


def job_path(case_id):
    return f"/api/v1/runtime/cases/{case_id}/job"


def test_multistep_job_starts_automatically_persists_results_and_keeps_scope(local_engine, monkeypatch):
    client, worker, sessions, create, app = local_engine
    case = create("domain", "example.com")
    dns_calls = []

    def fixture_dns(domain, record_type):
        dns_calls.append((domain, record_type))
        return [{"type": "A", "value": "93.184.216.34"}] if record_type == "A" else []

    archive_requests = []

    def fixture_archive(endpoint, params, accept):
        archive_requests.append((endpoint, params, accept))
        assert endpoint == "https://archive.org/wayback/available"
        assert params == {"url": "https://example.com/"}
        assert accept == "application/json"
        return {"url": params["url"], "archived_snapshots": {"closest": {
            "status": "200", "timestamp": "20261210005146", "available": True,
            "url": "http://web.archive.org/web/20261210005146/https://example.com/",
        }}}

    monkeypatch.setattr(android_runtime, "_query", fixture_dns)
    monkeypatch.setattr(android_runtime, "_provider_json", fixture_archive)
    assert client.get(job_path(case)).json()["status"] == "created"
    assert client.post(job_path(case), json={}).status_code == 503
    worker.start()
    diag = client.get("/api/v1/runtime/worker").json()
    assert diag["database"] == diag["worker"] == "ready"
    assert client.post(job_path(case), json={"command": "no"}).status_code == 422
    assert client.post("/api/v1/investigations/1/run").status_code == 404
    assert client.get(job_path(case), headers={"x-argus-local-key": "wrong"}).status_code == 403
    app.dependency_overrides[get_current_user] = lambda: User(id=102)
    assert client.post(job_path(case), json={"include_public_sources": True}).status_code == 404
    app.dependency_overrides[get_current_user] = lambda: User(id=101)
    assert client.post(job_path(case), json={"include_public_sources": True}).status_code == 202

    def completed():
        result = client.get(job_path(case)).json()
        return result if result["status"] == "completed" else None

    finished = eventually(completed)
    assert finished["saved_steps"] == finished["total_steps"] == 3
    assert finished["includes_public_sources"] is True
    assert len(archive_requests) == 1
    assert set(dns_calls) == {("example.com", kind) for kind in ("A", "AAAA", "MX", "TXT")}
    with sessions() as db:
        assert db.get(Investigation, case).status == "completed"
        assert db.query(ModuleRun).count() == 3
        assert {e.module_id for e in db.query(Evidence).all()} == {
            "local.case_review", "local.domain_dns", "local.homepage_archive",
        }
        archive = db.query(Evidence).filter_by(module_id="local.homepage_archive").one()
        assert "2026-12-10T00:51:46" in archive.normalized_json
        addresses = db.query(Entity).filter_by(investigation_id=case, entity_type="ip").all()
        assert [row.value for row in addresses] == ["93.184.216.34"]
        assert db.query(Relationship).one().relationship_type == "resolves_to"


def test_interrupt_recovers_at_checkpoint_and_stops_retrying_provider(local_engine, monkeypatch):
    client, worker, sessions, create, _ = local_engine
    case = create("ip", "193.0.6.139")
    server = client.post(job_path(case), json={"include_public_sources": True})
    assert server.status_code == 503
    with sessions() as db:
        item = db.get(Investigation, case)
        db.add(EmbeddedCaseJob(investigation_id=case, target_digest=android_jobs._identity(item),
                               plan_json='["review", "routing"]', status="running", cursor=1, saved_steps=1))
        db.add(Evidence(investigation_id=case, module_id="local.case_review", source_name="Fixture checkpoint",
                        evidence_hash="fixture"))
        item.status = "running"
        db.commit()

    calls = []

    def failing_provider(*args):
        calls.append(args)
        raise android_runtime.ProviderUnavailable("provider_timeout")

    monkeypatch.setattr(android_runtime, "_provider_json", failing_provider)
    worker.start()

    def partial():
        result = client.get(job_path(case)).json()
        return result if result["status"] == "partially_completed" else None

    assert eventually(partial)["reason"] == "provider_unavailable"
    assert len(calls) == 2
    with sessions() as db:
        assert db.query(Evidence).count() == 1
        assert db.query(ModuleRun).one().status == "failed"
        assert db.get(EmbeddedCaseJob, case).cursor == 2


def test_cancellation_during_public_lookup_has_a_terminal_state(local_engine, monkeypatch):
    client, worker, sessions, create, _ = local_engine
    case = create("organization", "github:apache")
    network_entered = Event()
    may_finish = Event()

    def fixture_lookup(target, source):
        assert (target, source) == ("apache", "github")
        network_entered.set()
        assert may_finish.wait(timeout=4)
        return {"source_id": "github_org", "source_name": "GitHub Organizations",
                "source_url": "https://api.github.com/orgs/apache", "facts": {"Public repositories": 123}}

    monkeypatch.setattr(android_jobs, "lookup_public_organization", fixture_lookup)
    worker.start()
    try:
        assert client.post(job_path(case), json={"include_public_sources": True}).status_code == 202
        assert network_entered.wait(timeout=4)
        duplicate = client.post(job_path(case), json={"include_public_sources": False}).json()
        assert duplicate["total_steps"] == 2
        assert client.post(job_path(case) + "/cancel").json()["reason"] == "cancelling"
    finally:
        may_finish.set()
    eventually(lambda: client.get(job_path(case)).json()["status"] == "cancelled")
    with sessions() as db:
        assert db.get(Investigation, case).status == "cancelled"
        assert db.query(Evidence).filter_by(module_id="local.case_review").count() == 1
        assert db.query(Evidence).filter_by(module_id="local.public_organization").count() == 1


def test_offline_job_without_live_capability(local_engine, monkeypatch):
    client, worker, sessions, create, _ = local_engine
    case = create("hash", "a" * 64)
    monkeypatch.setattr(android_runtime, "_provider_json", lambda *_: pytest.fail("Offline review must not use a provider"))
    monkeypatch.setattr(android_jobs, "lookup_public_organization", lambda *_: pytest.fail("Offline review must not use a provider"))
    worker.start()
    assert client.post(job_path(case), json={"include_public_sources": True}).status_code == 422
    response = client.post(job_path(case), json={})
    assert response.status_code == 202
    assert response.json()["includes_public_sources"] is False
    eventually(lambda: client.get(job_path(case)).json()["status"] == "completed")
    with sessions() as db:
        assert db.query(Evidence).count() == 1
        assert db.query(ModuleRun).one().module_id == "local.case_review"


def test_migration_adds_job_table_without_rewriting_cases(tmp_path):
    from app.core.migrations import migrate_schema
    from sqlalchemy import inspect

    engine = create_engine(f"sqlite:///{tmp_path / 'old.sqlite'}")
    Base.metadata.create_all(engine, tables=[t for t in Base.metadata.sorted_tables if t.name != "embedded_case_jobs"])
    sessions = sessionmaker(bind=engine)
    with sessions() as db:
        db.add(Investigation(owner_id=101, public_id="legacy", title="Existing", target_type="hash", target="a" * 64))
        db.commit()
    assert "embedded_case_jobs" not in inspect(engine).get_table_names()
    migrate_schema(engine)
    migrate_schema(engine)
    with sessions() as db:
        assert db.query(Investigation).one().title == "Existing"
        assert db.query(EmbeddedCaseJob).count() == 0
    engine.dispose()


def test_url_archive_omits_path_query_and_rejects_mismatched_captures(local_engine, monkeypatch):
    client, worker, sessions, create, _ = local_engine
    case = create("url", "https://example.com/document?key=fixture#fragment")
    monkeypatch.setattr(android_runtime, "_query", lambda *_: [])
    requests = []

    def mismatch(endpoint, params, accept):
        requests.append(params)
        return {"url": params["url"], "archived_snapshots": {"closest": {
            "status": "200", "timestamp": "20261210005146", "available": True,
            "url": "https://web.archive.org/web/20261210005146/https://unrelated.example/",
        }}}

    monkeypatch.setattr(android_runtime, "_provider_json", mismatch)
    worker.start()
    assert client.post(job_path(case), json={"include_public_sources": True}).status_code == 202
    eventually(lambda: client.get(job_path(case)).json()["status"] == "partially_completed")
    assert requests == [{"url": "https://example.com/"}]
    with sessions() as db:
        assert db.query(Evidence).filter_by(module_id="local.homepage_archive").count() == 0
        assert db.query(ModuleRun).filter_by(module_id="local.job.archive").one().error_message == "invalid_provider_response"
