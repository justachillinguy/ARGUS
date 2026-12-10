import json

import pytest

from app.services import public_organization as org


def record(identifier="https://ror.org/01ggx4157", name="Example Research Institute", **other):
    return {"id": identifier,
            "names": [{"types": ["ror_display", "label"], "value": name},
                      {"types": ["acronym"], "value": "ERI"}],
            "status": "active",
            "types": ["facility", "education"],
            "locations": [{"geonames_details": {"country_code": "GB", "lat": 51.3, "lng": 1.0}}],
            "links": [{"type": "website", "value": "https://not-visited.invalid/"}],
            **other}


@pytest.mark.parametrize("target,source", [
    ("https://github.com/github", "github"), ("gitHub/../users/person", "github"),
    ("my.user", "github"), ("bad--slug", "github"), ("a" * 40, "github"),
    ("a@corp.example", "ror"), ("https://bad.example", "ror"), ("www.bad.example", "ror"),
    ("127.0.0.1", "ror"), ("Example* [OR] All", "ror"),
])
def test_bad_input_never_touches_network(monkeypatch, target, source):
    monkeypatch.setattr(org, "_get_json", lambda *_, **__: pytest.fail("unexpected network call"))
    with pytest.raises(org.OrganizationLookupError, match="invalid_target"):
        org.lookup_public_organization(target, source)


def test_github_reads_public_fields_only(monkeypatch):
    def fixture(url, **kwargs):
        assert url == "https://api.github.com/orgs/github" and not kwargs
        return {"login": "GitHub", "type": "Organization", "id": 1, "public_repos": 427,
                "email": "private@example.test", "location": "exact address", "is_verified": True,
                "members_url": "https://must-not-follow.invalid/", "description": "free text"}

    monkeypatch.setattr(org, "_get_json", fixture)
    result = org.lookup_public_organization(" GitHub ", "github")
    assert result["source_id"] == "github_org"
    assert result["source_url"] == "https://api.github.com/orgs/github"
    assert result["facts"] == {"GitHub organization": "GitHub", "GitHub organization ID": 1,
                               "Public repositories": 427, "GitHub verified": True}


@pytest.mark.parametrize("data,code", [
    ({"type": "User"}, "not_found"),
    ({"type": "Organization", "login": "elsewhere", "id": 1, "public_repos": 427}, "invalid_response"),
    ({"type": "Organization", "login": "github", "id": True, "public_repos": 427}, "invalid_response"),
    ({"type": "Organization", "login": "github", "id": 1, "public_repos": -1}, "invalid_response"),
])
def test_github_distinguishes_orgs_from_users(monkeypatch, data, code):
    monkeypatch.setattr(org, "_get_json", lambda *_: data)
    with pytest.raises(org.OrganizationLookupError, match=code):
        org.lookup_public_organization("github", "github")


def test_ror_uses_exact_phrase_and_drops_personal_or_precise_data(monkeypatch):
    def fixture(url, *, params):
        assert url == "https://api.ror.org/v2/organizations"
        assert params == {"query": '"Example Research Institute \\(West\\)"'}
        return {"number_of_results": 2, "items": [record("https://ror.org/04hf68923", "Example Institute"),
                record(name="Example Research Institute (West)")]}

    monkeypatch.setattr(org, "_get_json", fixture)
    result = org.lookup_public_organization("Example Research Institute (West)", "ror")
    assert result["source_url"] == "https://ror.org/01ggx4157"
    assert result["facts"] == {"Research organization": "Example Research Institute (West)", "ROR ID": "01ggx4157",
                               "Registry status": "active", "Organization types": "education, facility",
                               "Registered countries": "GB"}


@pytest.mark.parametrize("target,results,total,code", [
    ("Example", [record()], 1, "no_exact_match"),
    ("Example Research Institute", [], 0, "no_exact_match"),
    ("ERI", [record(), record("https://ror.org/04hf68923", "Another Research Institute")], 2, "ambiguous_match"),
    ("ERI", [record()], 21, "query_too_broad"),
    ("ERI", [record("https://ror.org@elsewhere.test/01ggx4157")], 1, "invalid_response"),
    ("ERI", [record()], 0, "invalid_response"),
])
def test_ror_does_not_pick_a_guess(monkeypatch, target, results, total, code):
    monkeypatch.setattr(org, "_get_json", lambda *a, **k: {"items": results, "number_of_results": total})
    with pytest.raises(org.OrganizationLookupError, match=code):
        org.lookup_public_organization(target, "ror")


class Response:
    def __init__(self, status=200, headers=None, raw=None):
        self.status_code = status
        self.headers = headers if headers is not None else {"Content-Type": "application/json"}
        self.raw = raw if raw is not None else json.dumps(
            {"login": "github", "type": "Organization", "id": 1, "public_repos": 0}
        ).encode()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return None

    def iter_content(self, chunk_size):
        yield self.raw


class TestHttp:
    @pytest.fixture(autouse=True)
    def stub_session(self, monkeypatch):
        class Session:
            trust_env: bool

            def __enter__(inner):
                return inner

            def __exit__(inner, *exc):
                return None

            def get(inner, url, **kwargs):
                assert url == "https://api.github.com/orgs/github"
                assert not inner.trust_env
                assert kwargs["allow_redirects"] is False and kwargs["stream"] is True
                assert kwargs["timeout"] == (4, 4)
                assert "Authorization" not in kwargs["headers"]
                return self.response

        monkeypatch.setattr(org.requests, "Session", Session)

    def test_one_fixed_https_request(self):
        self.response = Response()
        assert org.lookup_public_organization("github", "github")["facts"]["Public repositories"] == 0

    @pytest.mark.parametrize("response,code", [
        (Response(302, {"Location": "http://127.0.0.1/admin"}), "provider_unavailable"),
        (Response(404), "not_found"),
        (Response(403, {"X-RateLimit-Remaining": "0"}), "rate_limited"),
        (Response(429), "rate_limited"),
        (Response(headers={"Content-Type": "text/html"}), "invalid_response"),
        (Response(raw=b" " * (org._MAX_BYTES + 1)), "invalid_response"),
        (Response(raw=b"not-json"), "invalid_response"),
        (Response(raw=b"[]"), "invalid_response"),
    ])
    def test_provider_failures_are_precise_and_bounded(self, response, code):
        self.response = response
        with pytest.raises(org.OrganizationLookupError, match=code):
            org.lookup_public_organization("github", "github")
