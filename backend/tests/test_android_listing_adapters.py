from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi import HTTPException

from app.services import android_listing_adapters as adapter
from app.services import android_runtime as runtime


def test_asset_links_filters_relation_origin_and_excludes_certificate(monkeypatch):
    def row(origin="https://example.com.", relation=adapter._RELATION, name="com.example.app"):
        return {"source": {"web": {"site": origin}}, "relation": relation,
                "target": {"androidApp": {"packageName": name, "certificate": "do not save"}}}

    def fixture(endpoint, params, *_args, **_kwargs):
        assert endpoint == adapter._GOOGLE
        assert params == {"source.web.site": "https://example.com", "relation": adapter._RELATION}
        return {"statements": [row(), row(), row("https://wrong.com", name="com.wrong.app"),
                               row(relation="delegate_permission/common.get_login_creds", name="com.other.app")]}

    monkeypatch.setattr(runtime, "_provider_json", fixture)
    with pytest.raises(HTTPException):
        adapter.asset_links("example.com/secret")
    _, url, data, partial = adapter.asset_links("Example.com")
    assert parse_qs(urlsplit(url).query)["source.web.site"] == ["https://example.com"]
    assert data == {"Website origin": "https://example.com", "Android App Links packages": ["com.example.app"]}
    assert partial is False


def test_asset_links_reports_provider_failure(monkeypatch):
    monkeypatch.setattr(runtime, "_provider_json", lambda *_a, **_kw: {"errorCode": ["ERROR_CODE_PERMISSION_DENIED"]})
    with pytest.raises(runtime.ProviderUnavailable) as error:
        adapter.asset_links("example.com")
    assert error.value.reason == "provider_unavailable"
