"""Owner-bound Google OAuth safety and supported-field tests."""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlsplit

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.collectors import safe_http
from app.collectors.base import CollectionResult
from app.core.config import settings
from app.core.database import Base, get_db
import app.main as main_mod
from app.main import app
from app.models import GoogleOAuthConnection, GoogleOAuthState, Investigation, User
from app.services import google_owner


def setup_client():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)

    def override_db():
        session = Session()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = override_db
    client = TestClient(app)
    client.post("/api/v1/auth/register", json={
        "email": "owner@example.com", "password": "StrongPassword123!", "display_name": "Owner",
    })
    token = client.post("/api/v1/auth/login", json={
        "email": "owner@example.com", "password": "StrongPassword123!",
    }).json()["access_token"]
    return client, {"Authorization": f"Bearer {token}"}, Session


def configure_google(monkeypatch):
    key = Fernet.generate_key().decode()
    monkeypatch.setattr(settings, "google_oauth_client_id", "test-client.apps.googleusercontent.com")
    monkeypatch.setattr(settings, "google_oauth_client_secret", "test-secret")
    monkeypatch.setattr(settings, "google_oauth_redirect_uri", "https://argus.example/api/v1/google/oauth/callback")
    monkeypatch.setattr(settings, "google_oauth_token_encryption_key", key)
    return key


def start_flow(client, headers, permissions=None):
    response = client.post("/api/v1/google/oauth/start", headers=headers, json=permissions or {})
    assert response.status_code == 200
    return parse_qs(urlsplit(response.json()["authorization_url"]).query)["state"][0]


def test_google_oauth_routes_require_session_and_configuration(monkeypatch):
    client, headers, _ = setup_client()
    try:
        assert client.get("/api/v1/google/oauth/status").status_code == 401
        monkeypatch.setattr(settings, "google_oauth_client_id", "")
        response = client.post("/api/v1/google/oauth/start", headers=headers)
        assert response.status_code == 503
        assert client.get("/api/v1/google/oauth/status", headers=headers).json()["configured"] is False
    finally:
        client.close()
        app.dependency_overrides.clear()


def test_oauth_start_uses_pkce_and_only_requests_selected_optional_scopes(monkeypatch):
    configure_google(monkeypatch)
    client, headers, Session = setup_client()
    try:
        response = client.post("/api/v1/google/oauth/start", headers=headers, json={
            "request_calendar_scope": True, "request_play_games_scope": True,
            "request_workspace_admin_scope": True,
        })
        assert response.status_code == 200
        data = response.json()
        assert data["authorization_url"].startswith("https://accounts.google.com/o/oauth2/v2/auth?")
        assert "code_challenge_method=S256" in data["authorization_url"]
        assert "calendar.readonly" in data["authorization_url"]
        assert "auth%2Fgames" in data["authorization_url"]
        query = parse_qs(urlsplit(data["authorization_url"]).query)
        assert query["state"][0] and query["code_challenge"][0]
        with Session() as db:
            state = db.query(GoogleOAuthState).one()
            assert state.state_hash != query["state"][0]
            expires_at = state.expires_at.replace(tzinfo=timezone.utc) if state.expires_at.tzinfo is None else state.expires_at
            assert expires_at > datetime.now(timezone.utc)
            assert google_owner.decrypt_secret(state.encrypted_code_verifier)
            assert google_owner.PLAY_GAMES_SCOPE in state.requested_scopes
            assert google_owner.WORKSPACE_CUSTOMER_SCOPE in state.requested_scopes
    finally:
        client.close()
        app.dependency_overrides.clear()


def test_oauth_minimizes_requested_scopes_by_default(monkeypatch):
    configure_google(monkeypatch)
    client, headers, Session = setup_client()
    try:
        response = client.post("/api/v1/google/oauth/start", headers=headers, json={})
        assert response.status_code == 200
        scopes = set(response.json()["scopes"])
        assert scopes == {"openid", "email", "profile"}
        with Session() as db:
            state = db.query(GoogleOAuthState).one()
            assert google_owner.CALENDAR_READ_SCOPE not in state.requested_scopes
            assert google_owner.PLAY_GAMES_SCOPE not in state.requested_scopes
    finally:
        client.close()
        app.dependency_overrides.clear()


@pytest.mark.parametrize("verified_email,expected_status", [
    ("owner@example.com", 200),
    ("someone-else@example.com", 403),
])
def test_oauth_callback_binds_verified_owner_and_encrypts_tokens(monkeypatch, verified_email, expected_status):
    configure_google(monkeypatch)
    monkeypatch.setattr(main_mod, "exchange_authorization_code", lambda _code, _verifier: {
        "access_token": "issued-access-token", "refresh_token": "issued-refresh-token",
        "expires_in": 3600, "scope": "openid email profile https://www.googleapis.com/auth/calendar.readonly",
    })
    monkeypatch.setattr(main_mod, "fetch_owner_profile", lambda _token: {
        "google_subject": "oidc-subject-abc", "email": verified_email, "display_name": "Owner",
        "profile_photo_url": "https://lh3.googleusercontent.com/photo",
    })
    revoked = []
    monkeypatch.setattr(main_mod, "revoke_token", lambda token: revoked.append(token) or True)
    client, headers, Session = setup_client()
    try:
        state = start_flow(client, headers, {"request_calendar_scope": True})
        response = client.get("/api/v1/google/oauth/callback", params={"state": state, "code": "authorization-code"})
        assert response.status_code == expected_status
        with Session() as db:
            connection = db.query(GoogleOAuthConnection).one_or_none()
            if expected_status == 200:
                assert connection is not None
                assert connection.google_subject == "oidc-subject-abc"
                assert connection.google_email == "owner@example.com"
                assert google_owner.decrypt_secret(connection.encrypted_access_token) == "issued-access-token"
                assert google_owner.decrypt_secret(connection.encrypted_refresh_token) == "issued-refresh-token"
                assert google_owner.CALENDAR_READ_SCOPE in connection.granted_scopes
            else:
                assert connection is None
                assert revoked == ["issued-refresh-token"]
            state_record = db.query(GoogleOAuthState).one()
            assert state_record.consumed_at is not None
        replay = client.get("/api/v1/google/oauth/callback", params={"state": state, "code": "authorization-code"})
        assert replay.status_code == 400
    finally:
        client.close()
        app.dependency_overrides.clear()


def test_collection_is_bound_to_owner_email_and_prior_investigation_consent(monkeypatch):
    configure_google(monkeypatch)
    monkeypatch.setattr(main_mod, "collect_owner_data", lambda *_args, **_kwargs: pytest.fail("provider call bypassed guard"))
    client, headers, Session = setup_client()
    try:
        with Session() as db:
            owner = db.query(User).filter_by(email="owner@example.com").one()
            db.add(GoogleOAuthConnection(
                owner_id=owner.id, google_subject="owner-sub", google_email=owner.email,
                encrypted_access_token=google_owner.encrypt_secret("access"),
                encrypted_refresh_token=google_owner.encrypt_secret("refresh"),
                granted_scopes=f"openid email profile {google_owner.PLAY_GAMES_SCOPE}",
            ))
            db.add_all([
                Investigation(public_id=str(uuid.uuid4()), owner_id=owner.id, title="No consent", description="", target_type="email", target=owner.email, status="pending", scope_json=json.dumps({"authorization_confirmed": False})),
                Investigation(public_id=str(uuid.uuid4()), owner_id=owner.id, title="Wrong target", description="", target_type="email", target="other@example.com", status="pending", scope_json=json.dumps({"authorization_confirmed": True})),
            ])
            db.commit()
            investigations = db.query(Investigation).order_by(Investigation.id).all()
            ids = [investigations[0].id, investigations[1].id]
        denied_consent = client.post("/api/v1/google/oauth/collect", headers=headers, json={
            "investigation_id": ids[0], "confirm_owner_authorized": True,
        })
        denied_target = client.post("/api/v1/google/oauth/collect", headers=headers, json={
            "investigation_id": ids[1], "confirm_owner_authorized": True,
        })
        assert denied_consent.status_code == 403
        assert denied_target.status_code == 403
    finally:
        client.close()
        app.dependency_overrides.clear()


def test_owner_play_games_api_collects_extended_me_profile_only(monkeypatch):
    key = Fernet.generate_key().decode()
    monkeypatch.setattr(settings, "google_oauth_token_encryption_key", key)
    monkeypatch.setattr(settings, "google_oauth_client_id", "client")
    monkeypatch.setattr(settings, "google_oauth_client_secret", "secret")
    connection = GoogleOAuthConnection(
        owner_id=1, google_subject="oidc-owner-sub", google_email="owner@example.com",
        encrypted_access_token=google_owner.encrypt_secret("owner-access"),
        encrypted_refresh_token="", granted_scopes=f"openid email profile {google_owner.PLAY_GAMES_SCOPE}",
        access_token_expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
    )
    monkeypatch.setattr(google_owner, "fetch_owner_profile", lambda _token: {
        "google_subject": "oidc-owner-sub", "email": "owner@example.com", "display_name": "Owner",
        "profile_photo_url": "https://lh3.googleusercontent.com/a/owner",
        "profile_photo_custom_status": "not_exposed_by_oidc_userinfo",
        "cover_photo_url": "", "cover_photo_status": "not_exposed_by_oidc_userinfo",
        "last_profile_edit_at": None, "account_user_types": None,
        "source": "Google OpenID Connect userinfo", "collected_at": datetime.now(timezone.utc).isoformat(),
    })
    calls = []
    def fake_google_get(url, token, context, max_bytes=1_000_000):
        calls.append((url, token, context))
        assert url == "https://games.googleapis.com/games/v1/players/me"
        return {
            "playerId": "pgs-player-9", "gamePlayerId": "game-player-1", "displayName": "Game Owner",
            "avatarImageUrl": "https://lh3.googleusercontent.com/a/game-avatar",
            "bannerUrlLandscape": "https://lh3.googleusercontent.com/a/banner-landscape",
            "bannerUrlPortrait": "https://lh3.googleusercontent.com/a/banner-portrait",
            "profileSettings": {"profileVisible": True}, "title": "Champion",
            "experienceInfo": {
                "currentExperiencePoints": "1200",
                "currentLevel": {"level": 8, "minExperiencePoints": "1100"},
                "nextLevel": {"level": 9, "maxExperiencePoints": "1400"},
                "lastLevelUpTimestampMillis": "1730000000000",
            },
        }
    monkeypatch.setattr(google_owner, "_google_get_json", fake_google_get)
    result = google_owner.collect_owner_data(
        connection, include_calendar_events=False, include_play_games_profile=True, include_workspace_customer_data=False, max_events=10,
    )
    assert len(calls) == 1 and calls[0][1] == "owner-access"
    assert calls[0][2] == "Play Games player profile"
    player = next(item for item in result.entities if item["entity_type"] == "play_games_player")
    assert player["value"] == "play-games-player:pgs-player-9"
    assert player["data"]["id_namespace"] == "google_play_games_player_id"
    assert player["data"]["game_player_id"] == "game-player-1"
    assert player["data"]["experience"]["current_level"] == 8
    assert len([item for item in result.entities if item["entity_type"] == "image"]) == 4
    play_evidence = next(item for item in result.evidence if item["source_url"].endswith("/players/me"))
    assert play_evidence["normalized"]["player_id"] == "pgs-player-9"
    assert "global played-games history" in play_evidence["normalized"]["limitations"][2]
    field = next(item for item in result.evidence[-1]["normalized"]["requested_fields"] if item["id"] == "play_games_profile")
    assert field["status"] == "collected_owner_profile"


def test_workspace_customer_lookup_is_admin_scoped_and_not_mislabelled_as_chat(monkeypatch):
    monkeypatch.setattr(settings, "google_oauth_token_encryption_key", Fernet.generate_key().decode())
    connection = GoogleOAuthConnection(
        owner_id=1, google_subject="admin-sub", google_email="admin@example.com",
        encrypted_access_token=google_owner.encrypt_secret("admin-access"),
        encrypted_refresh_token="",
        granted_scopes=f"openid email profile {google_owner.WORKSPACE_CUSTOMER_SCOPE}",
        access_token_expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
    )
    monkeypatch.setattr(google_owner, "fetch_owner_profile", lambda _token: {
        "google_subject": "admin-sub", "email": "admin@example.com", "display_name": "Admin",
        "profile_photo_url": "", "profile_photo_custom_status": "not_exposed_by_oidc_userinfo",
        "cover_photo_url": "", "cover_photo_status": "not_exposed_by_oidc_userinfo",
        "last_profile_edit_at": None, "account_user_types": None,
        "source": "Google OpenID Connect userinfo", "collected_at": datetime.now(timezone.utc).isoformat(),
    })
    calls = []
    def fake_google_get(url, token, context, max_bytes=1_000_000):
        calls.append((url, token, context))
        assert url == "https://admin.googleapis.com/admin/directory/v1/customers/my_customer"
        return {
            "id": "C12345", "customerDomain": "example.com",
            "customerCreationTime": "2020-01-01T00:00:00.000Z", "customerType": "domain",
            "alternateEmail": "not-collected@example.com",
        }
    monkeypatch.setattr(google_owner, "_google_get_json", fake_google_get)
    result = google_owner.collect_owner_data(
        connection, include_calendar_events=False, include_play_games_profile=False,
        include_workspace_customer_data=True, max_events=5,
    )
    assert len(calls) == 1 and calls[0][1] == "admin-access"
    assert calls[0][2] == "Workspace Admin Directory customer"
    customer = next(item for item in result.entities if item["entity_type"] == "workspace_customer")
    assert customer["value"] == "workspace-customer:C12345"
    assert customer["data"]["customer_domain"] == "example.com"
    assert "alternateEmail" not in customer["data"]
    evidence_record = next(item for item in result.evidence if "admin/directory" in item["source_url"])
    assert evidence_record["normalized"]["limitations"][0].find("not a Chat-specific") >= 0
    owner_summary = next(item for item in result.evidence if item["source_url"] == google_owner.OIDC_USERINFO_URL)["normalized"]
    assert owner_summary["google_chat_customer_id"]["status"] == "workspace_customer_collected_not_chat_entity"
    assert owner_summary["requested_fields"][4]["status"] == "workspace_customer_collected_not_chat_entity"
    assert not any("chat_entity_type" in str(item) for item in result.entities)


def test_play_games_collection_is_blocked_without_games_scope(monkeypatch):
    monkeypatch.setattr(settings, "google_oauth_token_encryption_key", Fernet.generate_key().decode())
    connection = GoogleOAuthConnection(
        owner_id=1, google_subject="sub", google_email="owner@example.com",
        encrypted_access_token=google_owner.encrypt_secret("access"), encrypted_refresh_token="",
        granted_scopes="openid email profile",
        access_token_expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
    )
    monkeypatch.setattr(google_owner, "fetch_owner_profile", lambda _token: {
        "google_subject": "sub", "email": "owner@example.com", "display_name": "Owner",
        "profile_photo_url": "", "profile_photo_custom_status": "not_exposed_by_oidc_userinfo",
        "cover_photo_url": "", "cover_photo_status": "not_exposed_by_oidc_userinfo",
        "last_profile_edit_at": None, "account_user_types": None,
        "source": "Google OpenID Connect userinfo", "collected_at": datetime.now(timezone.utc).isoformat(),
    })
    result = google_owner.collect_owner_data(
        connection, include_calendar_events=False, include_play_games_profile=True, include_workspace_customer_data=False, max_events=10,
    )
    assert any("games scope" in warning for warning in result.warnings)
    assert not any(item["entity_type"] == "play_games_player" for item in result.entities)


def test_collect_route_forwards_explicit_play_games_owner_request(monkeypatch):
    configure_google(monkeypatch)
    calls = []
    monkeypatch.setattr(main_mod, "collect_owner_data", lambda connection, **kwargs: calls.append((connection.google_email, kwargs)) or CollectionResult())
    monkeypatch.setattr(main_mod, "persist_result", lambda *_args: (0, 0))
    monkeypatch.setattr(main_mod, "refresh_investigation_summary", lambda *_args: None)
    client, headers, Session = setup_client()
    try:
        with Session() as db:
            owner = db.query(User).filter_by(email="owner@example.com").one()
            db.add(GoogleOAuthConnection(
                owner_id=owner.id, google_subject="owner-sub", google_email=owner.email,
                encrypted_access_token=google_owner.encrypt_secret("access"),
                encrypted_refresh_token=google_owner.encrypt_secret("refresh"),
                granted_scopes=f"openid email profile {google_owner.PLAY_GAMES_SCOPE}",
                access_token_expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
            ))
            investigation = Investigation(
                public_id=str(uuid.uuid4()), owner_id=owner.id, title="Owner authorized",
                description="", target_type="email", target=owner.email, status="pending",
                scope_json=json.dumps({"authorization_confirmed": True}),
            )
            db.add(investigation)
            db.commit()
            investigation_id = investigation.id
        response = client.post("/api/v1/google/oauth/collect", headers=headers, json={
            "investigation_id": investigation_id,
            "confirm_owner_authorized": True,
            "include_play_games_profile": True,
        })
        assert response.status_code == 200, response.text
        assert calls == [("owner@example.com", {
            "include_calendar_events": False,
            "include_play_games_profile": True,
            "include_workspace_customer_data": False,
            "max_events": 50,
        })]
        assert response.json()["collection_scope"] == "connected_google_owner_only"
    finally:
        client.close()
        app.dependency_overrides.clear()


def test_external_profile_images_are_not_promoted_to_clickable_google_images():
    assert google_owner._is_google_image_url("https://lh3.googleusercontent.com/a/picture")
    assert not google_owner._is_google_image_url("http://lh3.googleusercontent.com/a/picture")
    assert not google_owner._is_google_image_url("https://googleusercontent.com.evil.example/image")
    assert not google_owner._is_google_image_url("https://attacker.example/image")


def test_oidc_profile_never_claims_gaia_and_marks_unavailable_fields(monkeypatch):
    monkeypatch.setattr(google_owner, "fetch_userinfo", lambda _token: {
        "sub": "oidc-subject-123", "email": "owner@example.com", "email_verified": True,
        "name": "Owner", "picture": "https://lh3.googleusercontent.com/photo",
    })
    profile = google_owner.fetch_owner_profile("access-token")
    assert profile["google_subject"] == "oidc-subject-123"
    assert profile["profile_photo_url"].startswith("https://")
    assert profile["cover_photo_status"] == "not_exposed_by_oidc_userinfo"
    assert profile["profile_photo_custom_status"] == "not_exposed_by_oidc_userinfo"
    assert profile["last_profile_edit_at"] is None
    assert profile["account_user_types"] is None
    assert "gaia" not in profile["google_subject"].lower()


def test_profile_email_must_be_verified(monkeypatch):
    from app.services.google_owner import GoogleOwnerError
    monkeypatch.setattr(google_owner, "fetch_userinfo", lambda _token: {
        "sub": "subject", "email": "owner@example.com", "email_verified": False,
    })
    with pytest.raises(GoogleOwnerError, match="verified"):
        google_owner.fetch_owner_profile("token")


def test_public_post_rejects_http_and_private_destinations(monkeypatch):
    with pytest.raises(safe_http.SafeFetchError):
        safe_http.safe_http_post_form("http://accounts.google.com/token", {"code": "secret"})
    monkeypatch.setattr(safe_http, "resolve_public", lambda _host: ["127.0.0.1"])
    with pytest.raises(safe_http.SafeFetchError):
        safe_http.safe_http_post_form("https://accounts.google.com/token", {"code": "secret"})


def test_owner_collection_keeps_gaia_distinct_and_calendar_bounded(monkeypatch):
    key = Fernet.generate_key().decode()
    monkeypatch.setattr(settings, "google_oauth_token_encryption_key", key)
    monkeypatch.setattr(settings, "google_oauth_client_id", "client")
    monkeypatch.setattr(settings, "google_oauth_client_secret", "secret")
    connection = GoogleOAuthConnection(
        owner_id=1, google_subject="oidc-sub-123", google_email="owner@example.com",
        encrypted_access_token=google_owner.encrypt_secret("access"),
        encrypted_refresh_token="", granted_scopes="openid email profile https://www.googleapis.com/auth/calendar.readonly",
        access_token_expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
    )
    monkeypatch.setattr(google_owner, "fetch_owner_profile", lambda _token: {
        "google_subject": "oidc-sub-123", "email": "owner@example.com", "display_name": "Owner",
        "profile_photo_url": "", "profile_photo_custom_status": "not_exposed_by_oidc_userinfo",
        "cover_photo_url": "", "cover_photo_status": "not_exposed_by_oidc_userinfo",
        "last_profile_edit_at": None, "account_user_types": None,
        "source": "Google OpenID Connect userinfo", "collected_at": datetime.now(timezone.utc).isoformat(),
    })
    requested = []
    def fake_get(url, headers, **kwargs):
        requested.append(url)
        return 200, {}, json.dumps({"items": [{"id": "evt-1", "summary": "Test", "start": {"date": "2026-12-07"}}]}).encode()
    monkeypatch.setattr(google_owner, "safe_http_get", fake_get)
    result = google_owner.collect_owner_data(connection, include_calendar_events=True, include_play_games_profile=False, include_workspace_customer_data=False, max_events=4)
    assert len(requested) == 1 and "maxResults=4" in requested[0]
    assert result.evidence
    summary = result.evidence[-1]["normalized"]
    assert summary["gaia_id_resolved"] is False
    assert summary["calendar"]["events_returned"] == 1
    assert summary["requested_fields"][0]["status"] == "not_resolved"
    assert any(item["entity_type"] == "calendar_event" for item in result.entities)


def test_disconnect_endpoint_removes_connection_row(monkeypatch):
    configure_google(monkeypatch)
    client, headers, Session = setup_client()
    try:
        with Session() as db:
            user = db.query(User).filter_by(email="owner@example.com").one()
            db.add(GoogleOAuthConnection(
                owner_id=user.id, google_subject="sub", google_email=user.email,
                encrypted_access_token=google_owner.encrypt_secret("a"),
                encrypted_refresh_token=google_owner.encrypt_secret("r"),
                granted_scopes="openid", access_token_expires_at=datetime.now(timezone.utc),
            ))
            db.commit()
        monkeypatch.setattr(google_owner, "revoke_connection", lambda _connection: True)
        response = client.delete("/api/v1/google/oauth/connection", headers=headers)
        assert response.status_code == 200 and response.json()["disconnected"] is True
        with Session() as db:
            assert db.query(GoogleOAuthConnection).count() == 0
    finally:
        client.close()
        app.dependency_overrides.clear()
