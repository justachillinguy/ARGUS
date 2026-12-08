import json
from datetime import datetime, timezone

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base
from app.models import ProviderScoutCandidate, User
from app.services import provider_scout


def test_provider_scout_persists_owner_scoped_recommendations_without_execution(monkeypatch):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, expire_on_commit=False)
    try:
        with Session() as db:
            owner = User(email="scout@example.test", password_hash="not-a-real-password")
            db.add(owner)
            db.commit()
            owner_id = owner.id

            candidates = [{
                "source": "github", "candidate_key": "example/research-tool", "title": "example/research-tool",
                "url": "https://github.com/example/research-tool", "summary": "Public test fixture",
                "metadata": {"stars": 32, "archived": False, "license_spdx": "MIT",
                             "pushed_at": datetime.now(timezone.utc).isoformat(), "topics": [], "forks": 3,
                             "open_issues": 0, "owner": "example"},
                "assessment": {"metadata_signal_score": 40, "signals": ["fixture"], "limitations": ["unverified"]},
            }]
            monkeypatch.setattr(provider_scout, "_github_candidates", lambda _query: candidates)
            first = provider_scout.discover(db, owner_id, "generic capability", ["github"])
            second = provider_scout.discover(db, owner_id, "generic capability", ["github"])

            assert first["execution"] == "none"
            assert first["candidates_upserted"] == second["candidates_upserted"] == 1
            rows = db.query(ProviderScoutCandidate).filter_by(owner_id=owner_id).all()
            assert len(rows) == 1
            serialized = provider_scout.serialize_candidate(rows[0])
            assert serialized["execution_enabled"] is False
            assert serialized["review_state"] == "pending"
            assert json.loads(rows[0].metadata_json)["license_spdx"] == "MIT"
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()


def test_provider_scout_github_score_is_bounded_and_marks_archive_penalty():
    score, signals = provider_scout._github_score({
        "stars": 1000, "pushed_at": "2026-12-01T00:00:00Z", "license_spdx": "MIT", "archived": True,
    })
    assert score == 25
    assert score <= 50
    assert "repository is archived" in signals
    assert any("license identifier declared" in item for item in signals)


def test_brave_discovery_without_key_does_not_call_network(monkeypatch):
    monkeypatch.setattr(provider_scout.settings, "brave_search_api_key", "")
    monkeypatch.setattr(provider_scout, "_request_json", lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("network must not be called")))
    try:
        provider_scout._web_candidates("generic search")
    except provider_scout.ScoutError as exc:
        assert exc.code == "credentials_missing"
    else:
        raise AssertionError("expected credentials_missing")


def test_candidate_url_validation_rejects_non_https_and_credentials():
    assert provider_scout._safe_web_url("http://github.com/example/tool") is None
    assert provider_scout._safe_web_url("https://user:secret@example.com/tool") is None
    assert provider_scout._safe_web_url("https://example.com/tool") == "https://example.com/tool"
