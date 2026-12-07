import pytest
from app.collectors import safe_http
from app.collectors.safe_http import resolve_public, safe_http_get, SafeFetchError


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
