import hashlib
import json

import pytest

from app.collectors import social
from app.services.analysis import build_app_matrix
from app.services.runner import _cache_key


@pytest.mark.parametrize(("platform", "url"), [
    ("Thingiverse", "https://www.thingiverse.com/example_handle/designs"),
    ("500px", "https://500px.com/p/example_handle"),
])
@pytest.mark.parametrize(("kind", "expected"), [
    ("shell", "inconclusive"),
    ("blocked", "inconclusive"),
    ("redirect", "inconclusive"),
    ("missing", "not_found"),
    ("different-handle", "inconclusive"),
    ("exact-handle", "found"),
])
def test_exact_public_profile_lookup(monkeypatch, platform, url, kind, expected):
    def fetch(requested_url, **kwargs):
        assert requested_url == url
        status = {"blocked": 403, "missing": 404}.get(kind, 200)
        final_url = url + "/login" if kind == "redirect" else url
        metadata = {
            "@type": "ProfilePage",
            "mainEntity": {"@type": "Person", "alternateName": "@Example_Handle"},
        }
        if kind == "different-handle":
            metadata["mainEntity"]["alternateName"] = "example_handle_extra"
        markup = f'<script type="application/ld+json">{json.dumps(metadata)}</script>'
        if kind == "shell":
            markup = f'<title>{platform}</title><meta property="og:image" content="https://example.org/logo.png">'
        return status, {"x-argus-final-url": final_url}, markup.encode()

    monkeypatch.setattr(social, "safe_http_get", fetch)
    result = social._check_exact_html_profile(platform, url, "example_handle")
    assert result["status"] == expected
    assert "avatar_url" not in result
    assert ("match_method" in result) == (expected == "found")


def test_legacy_username_cache_is_not_reused():
    legacy = hashlib.sha256(b"username.platforms:example_handle").hexdigest()
    assert _cache_key("username.platforms", "example_handle") != legacy

def test_app_matrix_excludes_older_unverified_profiles():
    profile = {"type": "social_profile", "value": "https://500px.com/p/example", "data": {"platform": "500px"}}
    assert build_app_matrix([profile], []) == []
