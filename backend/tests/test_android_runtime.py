from types import SimpleNamespace
import json

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from android_entry import _acquire_workspace_lock, local_only
from app.core.security import clear_rate_limits, get_current_user
from app.services import android_runtime as runtime

URL = "/api/v1/runtime"


@pytest.mark.parametrize("value", [
    "https://example.com", "127.0.0.1", "localhost", "box.local",
    "example.com:53", "foo..com", "a.internal", "x%2flocalhost", " example.com",
])
def test_domain_rejects_urls_ips_and_private_suffixes(value):
    with pytest.raises(HTTPException) as error:
        runtime.public_domain(value)
    assert error.value.status_code == 422


def test_normalizes_domain():
    assert runtime.public_domain("EXAMPLE.COM.") == "example.com"


@pytest.fixture
def guarded_app():
    app = FastAPI()
    app.include_router(runtime.router)

    @app.post("/api/v1/investigations/1/run")
    def must_never_run():
        pytest.fail("The Android loopback gate allowed an unauthorized route")

    yield app
    clear_rate_limits()


def test_runtime_requires_app_key_and_account(guarded_app):
    client = TestClient(local_only(guarded_app, "test-app-key"))
    assert client.get(f"{URL}/capabilities").status_code == 403
    client.headers["x-argus-local-key"] = "test-app-key"
    assert client.get(f"{URL}/capabilities").status_code in (401, 403)
    assert client.post("/api/v1/investigations/1/run").status_code == 404


def test_manual_lookup_returns_partial_result_without_running_workflow(guarded_app, monkeypatch):
    guarded_app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=1)
    client = TestClient(local_only(guarded_app, "test-app-key"),
                        headers={"x-argus-local-key": "test-app-key"})

    def simulated_lookup(domain, kind):
        assert domain == "example.com"
        if kind == "A":
            return [{"type": "A", "value": "192.0.2.1"}]
        if kind == "AAAA":
            raise runtime.ProviderUnavailable("provider_timeout")
        return []

    monkeypatch.setattr(runtime, "_query", simulated_lookup)
    caps = client.get(f"{URL}/capabilities").json()["capabilities"]
    assert caps["domain_dns"]["status"] == "available"
    assert caps["investigation_execution"]["status"] == "unsupported_platform"
    response = client.post(f"{URL}/dns-lookup", json={"domain":"example.com"})
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert response.json()["errors"] == {"AAAA": "provider_timeout"}
    assert response.json()["records"] == [{"type": "A", "value": "192.0.2.1"}]
    for _ in range(5):
        assert client.post(f"{URL}/dns-lookup", json={"domain":"example.com"}).status_code == 200
    assert client.post(f"{URL}/dns-lookup", json={"domain":"example.com"}).status_code == 429


def test_resolver_destination_cannot_be_controlled(monkeypatch):
    class Response:
        status_code = 200
        def __enter__(self): return self
        def __exit__(self, *_): pass
        def iter_content(self, **_):
            yield json.dumps({"Status": 0, "Answer": [{"type": 1, "data": "192.0.2.3"}]}).encode()

    class Session:
        trust_env = True
        def __enter__(self): return self
        def __exit__(self, *_): pass
        def get(self, url, **kwargs):
            assert url == "https://cloudflare-dns.com/dns-query"
            assert kwargs["params"] == {"name": "example.com", "type": "A"}
            assert set(kwargs["headers"]) == {"Accept"}
            assert kwargs["allow_redirects"] is False
            assert not self.trust_env
            return Response()

    monkeypatch.setattr(runtime.requests, "Session", Session)
    assert runtime._query("example.com", "A") == [{"type": "A", "value":"192.0.2.3"}]


def test_lock_rejects_duplicate_workspace_owner_and_releases(tmp_path):
    first = _acquire_workspace_lock(tmp_path)
    try:
        with pytest.raises(RuntimeError, match="already open"):
            _acquire_workspace_lock(tmp_path)
    finally:
        first.close()
    with _acquire_workspace_lock(tmp_path):
        pass


def test_local_domain_run_requires_ownership_and_saves_deduplicated_evidence(guarded_app, monkeypatch, tmp_path):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session
    from app.core.database import Base
    from app.models import Entity, Evidence, Investigation, ModuleRun, Relationship

    engine = create_engine(f"sqlite:///{tmp_path / 'case.sqlite'}")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        item = Investigation(public_id="fixture", owner_id=101, title="Synthetic case",
                             target_type="domain", target="example.com")
        db.add(item)
        db.flush()
        db.add(Entity(investigation_id=item.id, entity_type="domain", value="example.com",
                      normalized_value="example.com", is_primary_target=True))
        case_id = item.id
        db.commit()

    def db_dependency():
        with Session(engine) as db:
            yield db

    account = SimpleNamespace(id=102)
    guarded_app.dependency_overrides[runtime.get_db] = db_dependency
    guarded_app.dependency_overrides[get_current_user] = lambda: account
    client = TestClient(local_only(guarded_app, "test-app-key"),
                        headers={"x-argus-local-key": "test-app-key"})
    path = f"{URL}/domain-cases/{case_id}/run"
    requests_seen = []

    def fixture_query(domain, kind):
        assert domain == "example.com"
        requests_seen.append(kind)
        if kind == "AAAA":
            raise runtime.ProviderUnavailable("provider_timeout")
        if kind == "A":
            return [{"type": "A", "value": "93.184.216.34"}, {"type": "A", "value": "127.0.0.1"}]
        return []

    monkeypatch.setattr(runtime, "_query", fixture_query)
    assert client.post(path, json={"authorized": True}).status_code == 404
    account.id = 101
    assert client.post(path, json={"authorized": False}).status_code == 403
    assert client.post(path, json={"authorized": True, "domain": "other.example.com"}).status_code == 422
    assert not requests_seen
    first = client.post(path, json={"authorized": True})
    second = client.post(path, json={"authorized": True})
    assert first.status_code == second.status_code == 200
    assert first.json()["status"] == "partially_completed"
    assert first.json()["evidence_id"] == second.json()["evidence_id"]
    assert first.json()["errors"] == {"AAAA": "provider_timeout"}
    with Session(engine) as db:
        assert db.get(Investigation, case_id).status == "partially_completed"
        assert db.query(Evidence).count() == 1
        assert db.query(Relationship).one().relationship_type == "resolves_to"
        assert db.query(Entity).filter_by(entity_type="ip").one().value == "93.184.216.34"
        assert db.query(ModuleRun).count() == 2

    def unavailable(*_):
        raise runtime.ProviderUnavailable("provider_unavailable")

    monkeypatch.setattr(runtime, "_query", unavailable)
    assert client.post(path, json={"authorized": True}).status_code == 503
    with Session(engine) as db:
        assert db.get(Investigation, case_id).status == "partially_completed"
        assert db.query(Evidence).count() == 1
        assert db.query(ModuleRun).filter_by(status="failed").count() == 1
    engine.dispose()


def test_offline_review_owned_cases_and_url_dns_scope(guarded_app, monkeypatch, tmp_path):
    import hashlib
    from io import BytesIO
    from PIL import Image
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session

    from app.core.database import Base
    from app.models import Evidence, Investigation, ModuleRun, UploadedMedia
    from app.schemas import TARGET_TYPES
    from app.services import local_case_analysis as review
    from typing import get_args

    engine = create_engine(f"sqlite:///{tmp_path / 'review.sqlite'}")
    Base.metadata.create_all(engine)
    monkeypatch.setattr(review, "UPLOADS_DIR", tmp_path)
    image_name = f"{'a' * 32}.png"
    buffer = BytesIO()
    Image.new("RGB", (4, 3)).save(buffer, format="PNG")
    (tmp_path / image_name).write_bytes(buffer.getvalue())
    values = {
        "domain": "example.com", "ip": "192.0.2.35", "url": "https://example.com/a?token=secret#part",
        "email": "analyst@example.com", "username": "sample-user", "name": "Fictional Person",
        "organization": "Example Organization", "image": f"upload://{image_name}", "phone": "+12025550123",
        "crypto": "0x" + "1" * 40, "hash": "a" * 64, "cert": "aa:" * 31 + "aa",
        "asn": "AS65534", "gaia": "12345678901234567890",
    }
    assert set(values) == set(get_args(TARGET_TYPES))
    cases = {}
    with Session(engine) as db:
        db.add(UploadedMedia(filename=image_name, owner_id=101))
        for kind, value in values.items():
            case = Investigation(public_id=kind, owner_id=101, title="Synthetic review",
                                 target_type=kind, target=value, status="pending")
            db.add(case)
            db.flush()
            cases[kind] = case.id
        foreign_upload = Investigation(public_id="foreign-upload", owner_id=102, title="Foreign image reference",
                                       target_type="image", target=values["image"])
        unsafe_url = Investigation(public_id="unsafe-url", owner_id=101, title="Local hostname",
                                    target_type="url", target="http://127.0.0.1/admin")
        db.add_all([foreign_upload, unsafe_url])
        db.flush()
        foreign_id, unsafe_id = foreign_upload.id, unsafe_url.id
        db.commit()

    def db_dependency():
        with Session(engine) as db:
            yield db

    account = SimpleNamespace(id=102)
    guarded_app.dependency_overrides[runtime.get_db] = db_dependency
    guarded_app.dependency_overrides[get_current_user] = lambda: account
    client = TestClient(local_only(guarded_app, "test-app-key"))
    path = lambda case: f"{URL}/cases/{case}/review"
    assert client.post(path(cases["image"])).status_code == 403
    client.headers["x-argus-local-key"] = "test-app-key"
    assert client.post(path(cases["image"])).status_code == 404
    assert client.post(path(foreign_id)).status_code == 404
    account.id = 101

    def no_network(*_args, **_kwargs):
        pytest.fail("Offline review must not make any network request.")

    monkeypatch.setattr(runtime.requests.sessions.Session, "request", no_network)
    capabilities = client.get(f"{URL}/capabilities").json()["capabilities"]
    assert set(capabilities["case_review"]["targets"]) == set(values)
    assert capabilities["case_review"]["requires_internet"] is False
    for kind, case in cases.items():
        clear_rate_limits()
        response = client.post(path(case))
        assert response.status_code == 200, (kind, response.text)
        assert response.headers["cache-control"] == "no-store"
        assert response.json()["facts"]
        assert response.json()["case_counts"]["Saved evidence"] == 0
        assert response.json()["evidence_id"] == client.post(path(case)).json()["evidence_id"]
        if kind == "image":
            assert response.json()["facts"]["SHA-256"] == hashlib.sha256(buffer.getvalue()).hexdigest()
        if kind == "url":
            assert "token=secret" not in response.text

    with Session(engine) as db:
        assert db.query(Evidence).count() == len(values)
        assert db.query(ModuleRun).count() == 2 * len(values)
        assert all(db.get(Investigation, case).status == "pending" for case in cases.values())

    requests_seen = []

    def fixture_query(domain, record_type):
        requests_seen.append((domain, record_type))
        return []

    monkeypatch.setattr(runtime, "_query", fixture_query)
    dns = f'{URL}/url-cases/{cases["url"]}/run'
    assert client.post(dns, json={"authorized": False}).status_code == 403
    assert client.post(f"{URL}/url-cases/{unsafe_id}/run", json={"authorized": True}).status_code == 422
    assert not requests_seen
    response = client.post(dns, json={"authorized": True})
    assert response.status_code == 200
    assert response.json()["domain"] == "example.com"
    assert set(requests_seen) == {("example.com", kind) for kind in ("A", "AAAA", "MX", "TXT")}
    assert "token=secret" not in response.text

    with Session(engine) as db:
        assert db.get(Investigation, cases["url"]).status == "completed"
        assert db.query(Evidence).filter_by(investigation_id=cases["url"]).count() == 2
    engine.dispose()


def test_public_routing_saves_ripe_data_without_contacting_target(guarded_app, monkeypatch, tmp_path):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session

    from app.core.database import Base
    from app.models import Evidence, Investigation, ModuleRun

    engine = create_engine(f"sqlite:///{tmp_path / 'routing.sqlite'}")
    Base.metadata.create_all(engine)
    cases = {}
    with Session(engine) as db:
        for index, (kind, target) in enumerate([("ip", "193.0.6.139"), ("asn", "AS3333"),
                                                ("ip", "127.0.0.1"), ("ip", "224.0.0.1"),
                                                ("asn", "AS64512"), ("url", "https://example.com")]):
            item = Investigation(public_id=str(index), owner_id=101, title="Synthetic RIPEstat case",
                                 target_type=kind, target=target)
            db.add(item)
            db.flush()
            cases[index] = item.id
        db.commit()

    def db_dependency():
        with Session(engine) as db:
            yield db

    account = SimpleNamespace(id=102)
    guarded_app.dependency_overrides[runtime.get_db] = db_dependency
    guarded_app.dependency_overrides[get_current_user] = lambda: account
    client = TestClient(local_only(guarded_app, "test-app-key"),
                        headers={"x-argus-local-key": "test-app-key"})
    seen = []

    def fixture_provider(endpoint, params, accept):
        assert accept == "application/json"
        seen.append((endpoint, params))
        if endpoint == "https://stat.ripe.net/data/network-info/data.json":
            return {"status": "ok", "data": {"asns": ["3333"], "prefix": "193.0.0.0/21"}}
        assert endpoint == "https://stat.ripe.net/data/as-overview/data.json"
        return {"status": "ok", "data": {"resource": "3333", "holder": "RIPE NCC", "announced": True}}

    monkeypatch.setattr(runtime, "_provider_json", fixture_provider)
    path = lambda index: f"{URL}/cases/{cases[index]}/routing"
    assert client.post(path(0), json={"authorized": True}).status_code == 404
    account.id = 101
    assert client.post(path(0), json={"authorized": False}).status_code == 403
    for index in range(2, 6):
        assert client.post(path(index), json={"authorized": True}).status_code == 422
    assert not seen

    ip = client.post(path(0), json={"authorized": True})
    asn = client.post(path(1), json={"authorized": True})
    repeated = client.post(path(0), json={"authorized": True})
    assert ip.status_code == asn.status_code == repeated.status_code == 200
    assert ip.json()["facts"] == {"Covering prefix": "193.0.0.0/21", "Origin ASNs": "AS3333"}
    assert asn.json()["facts"] == {"Registry holder": "RIPE NCC", "Origin visible in RIPE RIS": True}
    assert repeated.json()["evidence_id"] == ip.json()["evidence_id"]
    assert seen == [
        ("https://stat.ripe.net/data/network-info/data.json", {"resource": "193.0.6.139"}),
        ("https://stat.ripe.net/data/as-overview/data.json", {"resource": "AS3333"}),
        ("https://stat.ripe.net/data/network-info/data.json", {"resource": "193.0.6.139"}),
    ]

    def unavailable(*_):
        raise runtime.ProviderUnavailable("provider_timeout")

    monkeypatch.setattr(runtime, "_provider_json", unavailable)
    assert client.post(path(0), json={"authorized": True}).status_code == 503
    with Session(engine) as db:
        assert db.query(Evidence).count() == 2
        assert db.get(Investigation, cases[0]).status == "completed"
        assert db.query(ModuleRun).filter_by(status="failed").count() == 1
    engine.dispose()
