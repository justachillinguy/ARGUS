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
    pytest.importorskip("fcntl", reason="Android workspace locks use POSIX flock")
    first = _acquire_workspace_lock(tmp_path)
    try:
        with pytest.raises(RuntimeError, match="already open"):
            _acquire_workspace_lock(tmp_path)
    finally:
        first.close()
    with _acquire_workspace_lock(tmp_path):
        pass


def test_case_dns_ownership_partial_results_and_repeat(guarded_app, monkeypatch):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from app.core.database import Base, get_db
    from app.models import Evidence, Investigation, Relationship
    from sqlalchemy.pool import StaticPool

    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    sessions = sessionmaker(engine)
    with sessions.begin() as db:
        db.add(Investigation(id=7, public_id="case-seven", owner_id=4, title="Fixture",
                             target="example.com", target_type="domain"))

    def database():
        with sessions() as db:
            yield db

    def query(domain, kind):
        assert domain == "example.com"
        if kind == "AAAA":
            raise runtime.ProviderUnavailable("provider_timeout")
        return [{"type": "A", "value": "192.0.2.1"}] if kind == "A" else []

    guarded_app.dependency_overrides[get_db] = database
    guarded_app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=3)
    client = TestClient(local_only(guarded_app, "app-key"))
    path = f"{URL}/investigations/7/dns"
    assert client.post(path).status_code == 403
    client.headers["x-argus-local-key"] = "app-key"
    monkeypatch.setattr(runtime, "_query", lambda *_: pytest.fail("unowned lookup"))
    assert client.post(path).status_code == 404
    guarded_app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=4)
    monkeypatch.setattr(runtime, "_query", query)
    for _ in range(2):
        result = client.post(path)
        assert result.status_code == 200
        assert result.json()["errors"] == {"AAAA": "provider_timeout"}
    with sessions() as db:
        rows = db.query(Evidence).filter_by(investigation_id=7).all()
        assert len(rows) == 3
        assert {json.loads(row.normalized_json)["type"] for row in rows} == {"A", "MX", "TXT"}
        assert db.query(Relationship).filter_by(investigation_id=7, relationship_type="resolves_to").count() == 1
