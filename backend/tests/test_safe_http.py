import pytest
from app.collectors import safe_http
from app.collectors.safe_http import resolve_public, safe_http_get, safe_http_post_form, safe_http_post_json, SafeFetchError


def test_loopback_resolution_is_rejected():
    with pytest.raises(SafeFetchError, match="non-public"):
        resolve_public("127.0.0.1")


def test_private_http_target_is_rejected_before_connection():
    with pytest.raises(SafeFetchError, match="non-public"):
        safe_http_get("http://127.0.0.1/")


def test_non_standard_port_is_rejected():
    with pytest.raises(SafeFetchError, match="standard"):
        safe_http_get("https://example.com:8443/")


def test_https_redirect_downgrade_is_rejected(monkeypatch):
    monkeypatch.setattr(
        safe_http, "_safe_http_get_once",
        lambda url, headers=None: (302, {"location": "http://public.example/next"}, b""),
    )
    with pytest.raises(SafeFetchError, match="downgrade"):
        safe_http_get("https://public.example/start", max_redirects=1)


def test_redirect_loop_is_rejected(monkeypatch):
    monkeypatch.setattr(
        safe_http, "_safe_http_get_once",
        lambda url, headers=None: (302, {"location": "/start"}, b""),
    )
    with pytest.raises(SafeFetchError, match="loop"):
        safe_http_get("https://public.example/start", max_redirects=2)


def test_post_requires_exact_allowlisted_provider_host():
    with pytest.raises(SafeFetchError, match="allowlist"):
        safe_http_post_json("https://api.example.com/lookup", {"query": "x"}, allowed_hosts=("elsewhere.example",))
    with pytest.raises(SafeFetchError, match="allowlist"):
        safe_http_post_json("https://api.example.com/lookup", {"query": "x"}, allowed_hosts=())


def test_post_refuses_http_public_and_private_destinations_by_default():
    with pytest.raises(SafeFetchError, match="HTTPS"):
        safe_http_post_json("http://api.example.com/lookup", {"query": "x"}, allowed_hosts=("api.example.com",))
    with pytest.raises(SafeFetchError, match="non-public"):
        safe_http_post_json("https://127.0.0.1/lookup", {"query": "x"}, allowed_hosts=("127.0.0.1",))


def test_post_enforces_request_response_size_and_response_content_type(monkeypatch):
    with pytest.raises(SafeFetchError, match="request body"):
        safe_http_post_json("https://api.example.com/lookup", {"blob": "x" * 100}, allowed_hosts=("api.example.com",), max_request_bytes=32)

    monkeypatch.setattr(safe_http, "_safe_http_request_once", lambda *a, **k: (200, {"content-type": "text/html"}, b"ok"))
    with pytest.raises(SafeFetchError, match="content type"):
        safe_http_post_json("https://api.example.com/lookup", {"query": "x"}, allowed_hosts=("api.example.com",))
    monkeypatch.setattr(safe_http, "_safe_http_request_once", lambda *a, **k: (200, {}, b"ok"))
    with pytest.raises(SafeFetchError, match="content type"):
        safe_http_post_json("https://api.example.com/lookup", {"query": "x"}, allowed_hosts=("api.example.com",))


def test_post_json_and_form_use_allowlists_without_following_redirects(monkeypatch):
    calls = []
    def fake_request(method, url, **kwargs):
        calls.append((method, url, kwargs))
        return 200, {"content-type": "application/json; charset=utf-8"}, b"{}"
    monkeypatch.setattr(safe_http, "_safe_http_request_once", fake_request)
    assert safe_http_post_json("https://api.example.com/v1", {"key": "value"}, allowed_hosts=("api.example.com",))[0] == 200
    assert safe_http_post_form("https://api.example.com/v1", {"key": "value"}, allowed_hosts=("api.example.com",))[0] == 200
    assert all(call[0] == "POST" and call[2]["allowed_hosts"] == ("api.example.com",) for call in calls)


def test_explicit_redirect_records_final_url(monkeypatch):
    calls = []
    def fake_get(url, headers=None):
        calls.append(url)
        if len(calls) == 1:
            return 301, {"location": "https://rdap.example/final"}, b""
        return 200, {"content-type": "application/json"}, b"{}"
    monkeypatch.setattr(safe_http, "_safe_http_get_once", fake_get)
    status, headers, body = safe_http_get("https://rdap.example/start", max_redirects=1)
    assert status == 200
    assert headers["x-argus-final-url"] == "https://rdap.example/final"
    assert body == b"{}"
    assert len(calls) == 2
