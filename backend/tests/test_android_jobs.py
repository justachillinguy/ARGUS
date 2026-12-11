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

    def fixture_archive(endpoint, params, accept, **kwargs):
        if endpoint == "https://rdap.verisign.com/com/v1/domain/example.com":
            return {"objectClassName": "domain", "ldhName": "EXAMPLE.COM",
                    "events": [{"eventAction": "registration", "eventDate": "1995-08-14T04:00:00Z"}]}
        if endpoint == "https://digitalassetlinks.googleapis.com/v1/statements:list":
            assert params["source.web.site"] == "https://example.com"
            return {"maxAge": "600s"}
        if endpoint == "https://api.xposedornot.com/v1/breaches":
            assert params == {"domain": "example.com"}
            return {"exposedBreaches": [{"breachID": "Fixture", "domain": "example.com", "exposedData": ["Email addresses"]}]}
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
    assert finished["saved_steps"] == finished["total_steps"] == 6
    assert finished["includes_public_sources"] is True
    assert len(archive_requests) == 1
    assert set(dns_calls) == {("example.com", kind) for kind in ("A", "AAAA", "MX", "TXT")}
    with sessions() as db:
        assert db.get(Investigation, case).status == "completed"
        assert db.query(ModuleRun).count() == 6
        assert {e.module_id for e in db.query(Evidence).all()} == {
            "local.case_review", "local.domain_dns", "local.homepage_archive", "local.domain_rdap", "local.asset_links", "local.service_breach_history",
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

    def mismatch(endpoint, params, accept, **kwargs):
        if endpoint == "https://rdap.verisign.com/com/v1/domain/example.com":
            return {"objectClassName": "domain", "ldhName": "EXAMPLE.COM"}
        if endpoint == "https://api.xposedornot.com/v1/breaches":
            assert params == {"domain": "example.com"}
            return {"exposedBreaches": []}
        requests.append(params)
        if endpoint == "https://digitalassetlinks.googleapis.com/v1/statements:list":
            return {"maxAge": "600s"}
        return {"url": params["url"], "archived_snapshots": {"closest": {
            "status": "200", "timestamp": "20261210005146", "available": True,
            "url": "https://web.archive.org/web/20261210005146/https://unrelated.example/",
        }}}

    monkeypatch.setattr(android_runtime, "_provider_json", mismatch)
    worker.start()
    assert client.post(job_path(case), json={"include_public_sources": True}).status_code == 202
    eventually(lambda: client.get(job_path(case)).json()["status"] == "partially_completed")
    assert requests == [{"url": "https://example.com/"}, {"source.web.site": "https://example.com",
                        "relation": "delegate_permission/common.handle_all_urls"}]
    with sessions() as db:
        assert db.query(Evidence).filter_by(module_id="local.homepage_archive").count() == 0
        assert db.query(ModuleRun).filter_by(module_id="local.job.archive").one().error_message == "invalid_provider_response"


def test_public_adapters_only_use_the_supplied_public_identifier(local_engine, monkeypatch):
    client, worker, sessions, create, _ = local_engine
    mail = create("email", "private-part@example.com")
    digest = create("hash", "8ed4b4ed952526d89899e723f3488de4")
    btc = "1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa"
    bitcoin = create("crypto", btc)
    unsupported = create("crypto", "0x" + "1" * 40)
    queries, calls = [], []

    def fixture_dns(name, kind):
        queries.append((name, kind))
        if name.startswith("_dmarc."):
            return [{"value": '"v=DMARC1; p=reject"'}]
        return [{"value": '"v=spf1 -all"'}] if kind == "TXT" else [{"value": "0 mail.example.com."}]

    def fixture_provider(endpoint, params, accept, *, allow_not_found=False):
        calls.append((endpoint, params, accept))
        if endpoint.startswith("https://hashlookup.circl.lu/"):
            assert allow_not_found
            return {"MD5": "8ED4B4ED952526D89899E723F3488DE4", "FileName": "fixture.manifest",
                    "source": "Fixture", "Raw download": "https://not-visited.invalid"}
        return {"address": btc, "chain_stats": {"funded_txo_sum": 10, "spent_txo_sum": 4, "tx_count": 1},
                "mempool_stats": {"hidden": "not used"}}

    monkeypatch.setattr(android_runtime, "_query", fixture_dns)
    monkeypatch.setattr(android_runtime, "_provider_json", fixture_provider)
    worker.start()
    assert client.post(job_path(unsupported), json={"include_public_sources": True}).status_code == 422
    for case in (mail, digest, bitcoin):
        assert client.post(job_path(case), json={"include_public_sources": True}).status_code == 202
        eventually(lambda: client.get(job_path(case)).json()["status"] == "completed")
    assert queries == [("example.com", "MX"), ("example.com", "TXT"), ("_dmarc.example.com", "TXT")]
    assert calls == [
        ("https://hashlookup.circl.lu/lookup/md5/8ed4b4ed952526d89899e723f3488de4", {}, "application/json"),
        ("https://blockstream.info/api/address/" + btc, {}, "application/json"),
    ]
    with sessions() as db:
        email = db.query(Evidence).filter_by(investigation_id=mail, module_id="local.mail_dns").one()
        assert "private-part" not in email.normalized_json and "v=DMARC1" in email.normalized_json
        file = db.query(Evidence).filter_by(investigation_id=digest, module_id="local.known_hash").one()
        assert "fixture.manifest" in file.normalized_json and "not-visited" not in file.normalized_json
        summary = db.query(Evidence).filter_by(investigation_id=bitcoin, module_id="local.bitcoin_stats").one()
        assert '"Confirmed balance (sats)": 6' in summary.normalized_json and "hidden" not in summary.normalized_json


def test_catalog_is_complete_without_enabling_the_server_modules(local_engine):
    from app.collectors.registry import COLLECTORS

    client, _, _, _, _ = local_engine
    uri = "/api/v1/runtime/collector-coverage"
    assert client.get(uri, headers={"x-argus-local-key": "wrong"}).status_code == 403
    response = client.get(uri)
    assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
    mapping = {row["id"]: row for row in response.json()["collectors"]}
    assert len(mapping) == len(COLLECTORS) == 38
    assert set(mapping) == set(COLLECTORS)
    assert mapping["email.dns"]["status"] == "live"
    assert mapping["ip.ports"]["status"] == "unavailable"
    assert mapping["phone.intel"]["status"] == "offline"
    assert client.post("/api/v1/investigations/1/run").status_code == 404


def test_app_lookup_runs_and_rejects_bad_id_without_provider(local_engine, monkeypatch):
    client, worker, sessions, create, _ = local_engine
    good = create("organization", "appstore:284910350")
    bad = create("organization", "appstore:bad")
    calls = []

    def fixture(endpoint, params, accept, **kwargs):
        calls.append((endpoint, params))
        return {"resultCount": 1, "results": [{"kind": "software", "trackId": 284910350,
                                             "trackName": "Public test application", "sellerName": "Publisher",
                                             "artworkUrl512": "https://cdn.invalid/ignored"}]}

    monkeypatch.setattr(android_runtime, "_provider_json", fixture)
    worker.start()
    assert client.post(job_path(bad), json={"include_public_sources": True}).status_code == 422
    assert client.post(job_path(good), json={"include_public_sources": True}).json()["total_steps"] == 2
    eventually(lambda: client.get(job_path(good)).json()["status"] == "completed")
    assert calls == [("https://itunes.apple.com/lookup", {"id": "284910350", "country": "us", "entity": "software"})]
    with sessions() as db:
        evidence = db.query(Evidence).filter_by(investigation_id=good, module_id="local.app_store").one()
        assert "Public test application" in evidence.normalized_json
        assert "ignored" not in evidence.normalized_json
