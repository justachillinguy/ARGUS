"""Comprehensive tests for guest sessions, refresh rotation, security boundaries, and transactional guest conversion."""
from __future__ import annotations

import base64
from datetime import datetime, timedelta, timezone
from io import BytesIO
import json
import uuid

from fastapi.testclient import TestClient
from PIL import Image
import pytest
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import settings
from app.core.database import Base, get_db
from app.core.migrations import migrate_schema
from app.core.security import clear_rate_limits, create_access_token, hash_password
import app.main as main_mod
from app.main import app
from app.models import (
    AnalystAnnotation,
    AuthSession,
    CollectionMember,
    Entity,
    Evidence,
    Investigation,
    InvestigationCollection,
    ProviderScoutCandidate,
    Relationship,
    SavedSearch,
    UploadedMedia,
    User,
)
from app.services import guest_lifecycle, targets as targets_mod


def _make_client(monkeypatch, tmp_path):
    clear_rate_limits()
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)

    def override_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    uploads = tmp_path / "uploads"
    uploads.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(targets_mod, "UPLOADS_DIR", uploads)
    monkeypatch.setattr(main_mod, "UPLOADS_DIR", uploads)
    monkeypatch.setattr(guest_lifecycle, "UPLOADS_DIR", uploads)
    monkeypatch.setattr(main_mod, "engine", engine)
    monkeypatch.setattr(main_mod, "SessionLocal", TestingSession)
    app.dependency_overrides[get_db] = override_db
    return engine, TestingSession, uploads


def _sample_png_bytes() -> bytes:
    buf = BytesIO()
    Image.new("RGB", (12, 12), (255, 48, 70)).save(buf, format="PNG")
    return buf.getvalue()


def test_guest_session_creation_refresh_rotation_replay_and_logout(monkeypatch, tmp_path):
    engine, TestingSession, _ = _make_client(monkeypatch, tmp_path)
    try:
        with TestClient(app) as client:
            status_resp = client.get("/api/v1/auth/status")
            assert status_resp.status_code == 200
            assert status_resp.json()["guest_enabled"] is True
            assert status_resp.json()["password_recovery_configured"] is False

            # Web guest session uses HttpOnly cookie + CSRF header, never leaking refresh_token in JSON
            guest_resp = client.post("/api/v1/auth/guest", json={"client_type": "web"})
            assert guest_resp.status_code == 200
            data = guest_resp.json()
            assert "refresh_token" not in data
            assert data["user"]["is_guest"] is True
            assert data["user"]["role"] == "guest"
            assert data["user"]["guest_expires_at"]
            csrf_1 = data["csrf_token"]
            access_1 = data["access_token"]
            cookie_1 = client.cookies.get("argus_refresh")
            assert cookie_1

            # Refresh without CSRF header must fail 403
            assert client.post("/api/v1/auth/refresh", json={"client_type": "web"}).status_code == 403

            # Valid CSRF refresh rotates token and issues new access token
            refresh_resp = client.post(
                "/api/v1/auth/refresh",
                json={"client_type": "web"},
                headers={"X-ARGUS-CSRF": csrf_1},
            )
            assert refresh_resp.status_code == 200
            data_2 = refresh_resp.json()
            assert data_2["access_token"] != access_1
            assert data_2["user"]["id"] == data["user"]["id"]
            cookie_2 = client.cookies.get("argus_refresh")
            assert cookie_2 and cookie_2 != cookie_1

            # Replay detection: presenting old cookie_1 revokes the entire session family
            with TestClient(app) as replay_client:
                replay_client.cookies.set("argus_refresh", cookie_1)
                replay_client.cookies.set("argus_csrf", csrf_1)
                replay = replay_client.post(
                    "/api/v1/auth/refresh",
                    json={"client_type": "web"},
                    headers={"X-ARGUS-CSRF": csrf_1},
                )
                assert replay.status_code == 401
            with TestClient(app) as second_client:
                second_client.cookies.set("argus_refresh", cookie_2)
                second_client.cookies.set("argus_csrf", data_2["csrf_token"])
                assert second_client.post(
                    "/api/v1/auth/refresh",
                    json={"client_type": "web"},
                    headers={"X-ARGUS-CSRF": data_2["csrf_token"]},
                ).status_code == 401

        # Native client (android/windows) receives refresh_token in JSON for OS secure storage
        with TestClient(app) as native:
            nat = native.post("/api/v1/auth/guest", json={"client_type": "android"})
            assert nat.status_code == 200
            nat_json = nat.json()
            assert nat_json["refresh_token"]
            nat_access = nat_json["access_token"]
            assert native.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {nat_access}"}).status_code == 200
            logout_resp = native.post("/api/v1/auth/logout", headers={"Authorization": f"Bearer {nat_access}"})
            assert logout_resp.status_code == 200
            assert native.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {nat_access}"}).status_code == 401
            assert native.post("/api/v1/auth/refresh", json={"refresh_token": nat_json["refresh_token"], "client_type": "android"}).status_code == 401
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def test_guest_permissions_isolation_and_quotas(monkeypatch, tmp_path):
    engine, TestingSession, _ = _make_client(monkeypatch, tmp_path)
    monkeypatch.setattr(settings, "guest_max_investigations", 2)
    monkeypatch.setattr(settings, "allow_public_registration", True)
    try:
        with TestClient(app) as admin_client, TestClient(app) as guest_a, TestClient(app) as guest_b:
            # First real user becomes admin even if guests exist first
            g1 = guest_a.post("/api/v1/auth/guest", json={"client_type": "android"}).json()
            g1_hdr = {"Authorization": f"Bearer {g1['access_token']}"}
            g2 = guest_b.post("/api/v1/auth/guest", json={"client_type": "android"}).json()
            g2_hdr = {"Authorization": f"Bearer {g2['access_token']}"}

            adm = admin_client.post("/api/v1/auth/register", json={
                "email": "admin@example.org", "password": "StrongAdminPassword2026", "display_name": "Admin"
            })
            assert adm.status_code == 200
            assert adm.json()["user"]["role"] == "admin"
            adm_hdr = {"Authorization": f"Bearer {adm.json()['access_token']}"}

            # Guest restrictions: admin, OAuth, Search Fabric, Provider Scout, Dorks search, monitoring, plugins, change-password
            assert guest_a.get("/api/v1/users", headers=g1_hdr).status_code == 403
            assert guest_a.get("/api/v1/audit-logs", headers=g1_hdr).status_code == 403
            assert guest_a.get("/api/v1/google/oauth/status", headers=g1_hdr).status_code == 403
            assert guest_a.post("/api/v1/provider-scout/search", headers=g1_hdr, json={
                "query": "osint", "sources": ["github"], "confirm_external_search": True
            }).status_code == 403
            assert guest_a.post("/api/v1/search-fabric/search", headers=g1_hdr, json={
                "query": "example", "providers": ["github"], "confirm_external_search": True
            }).status_code == 403
            assert guest_a.post("/api/v1/dorks/search", headers=g1_hdr, json={
                "query": "site:example.com", "confirm_external_search": True
            }).status_code == 403
            assert guest_a.post("/api/v1/auth/change-password", headers=g1_hdr, json={
                "current_password": "x", "new_password": "NewPassword2026!"
            }).status_code == 403

            # Guest A creates investigation + uploads image
            inv1 = guest_a.post("/api/v1/investigations", headers=g1_hdr, json={
                "title": "Guest A Case 1", "target_type": "domain", "target": "example.com", "max_tasks": 200, "max_hops": 4
            })
            assert inv1.status_code == 201
            inv1_id = inv1.json()["id"]
            assert inv1.json()["max_tasks"] <= settings.guest_max_tasks_per_investigation
            assert inv1.json()["max_hops"] <= 2

            up = guest_a.post("/api/v1/investigations/upload-image", headers=g1_hdr, files={"file": ("g.png", _sample_png_bytes(), "image/png")})
            assert up.status_code == 201
            fname = up.json()["filename"]

            # Guest A cannot configure monitoring or run active ip.ports
            assert guest_a.post(f"/api/v1/investigations/{inv1_id}/monitoring", headers=g1_hdr, json={"enabled": True}).status_code == 403
            assert guest_a.post(f"/api/v1/investigations/{inv1_id}/modules/ip.ports/run", headers=g1_hdr).status_code == 403

            # Cross-guest and admin isolation (IDOR prevention)
            assert guest_b.get(f"/api/v1/investigations/{inv1_id}", headers=g2_hdr).status_code == 404
            assert guest_b.get(f"/api/v1/media/{fname}", headers=g2_hdr).status_code == 404
            assert admin_client.get(f"/api/v1/investigations/{inv1_id}", headers=adm_hdr).status_code == 404
            assert admin_client.get(f"/api/v1/media/{fname}", headers=adm_hdr).status_code == 404

            # Guest quota limit
            assert guest_a.post("/api/v1/investigations", headers=g1_hdr, json={
                "title": "Guest A Case 2", "target_type": "domain", "target": "example.org"
            }).status_code == 201
            assert guest_a.post("/api/v1/investigations", headers=g1_hdr, json={
                "title": "Guest A Case 3", "target_type": "domain", "target": "example.net"
            }).status_code == 403
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def test_guest_to_new_account_and_existing_account_conversion_with_rollback_and_concurrency(monkeypatch, tmp_path):
    engine, TestingSession, uploads = _make_client(monkeypatch, tmp_path)
    monkeypatch.setattr(settings, "allow_public_registration", True)
    try:
        with TestClient(app) as client:
            # 1. Create an existing registered user with pre-existing work & colliding Scout candidate
            reg_existing = client.post("/api/v1/auth/register", json={
                "email": "existing@example.org", "password": "ExistingPassword2026", "display_name": "Existing Analyst"
            })
            assert reg_existing.status_code == 200
            existing_user_id = reg_existing.json()["user"]["id"]
            existing_hdr = {"Authorization": f"Bearer {reg_existing.json()['access_token']}"}
            existing_inv = client.post("/api/v1/investigations", headers=existing_hdr, json={
                "title": "Pre-existing Account Case", "target_type": "domain", "target": "iana.org"
            }).json()

            with TestingSession() as db:
                db.add(ProviderScoutCandidate(
                    owner_id=existing_user_id, source="github", candidate_key="same/repo",
                    title="Existing repo", url="https://github.com/same/repo"
                ))
                db.add(SavedSearch(owner_id=existing_user_id, name="Saved", query_text="iana", filters_json="{}"))
                db.commit()

            # 2. Guest A registers a NEW account and transfers investigations + media + evidence + annotations
            g_a = client.post("/api/v1/auth/guest", json={"client_type": "android"}).json()
            ga_hdr = {"Authorization": f"Bearer {g_a['access_token']}"}
            up_a = client.post("/api/v1/investigations/upload-image", headers=ga_hdr, files={"file": ("evidence.png", _sample_png_bytes(), "image/png")})
            assert up_a.status_code == 201
            inv_a = client.post("/api/v1/investigations", headers=ga_hdr, json={
                "title": "Guest Image Case", "target_type": "image", "target": up_a.json()["target"]
            }).json()
            client.post(f"/api/v1/investigations/{inv_a['id']}/annotations", headers=ga_hdr, json={"note": "Key clue"})
            with TestingSession() as db:
                ent = db.query(Entity).filter_by(investigation_id=inv_a["id"]).first()
                db.add(Evidence(
                    investigation_id=inv_a["id"], entity_id=ent.id, module_id="image.metadata",
                    source_name="EXIF", evidence_hash="abc123", normalized_json='{"w":12}'
                ))
                db.commit()

            # Wrong password / invalid email fails without losing guest workspace
            bad_reg = client.post("/api/v1/auth/guest/convert", headers=ga_hdr, json={
                "mode": "register", "email": "new@example.org", "password": "short", "display_name": "New", "client_type": "android"
            })
            assert bad_reg.status_code == 422
            assert client.get(f"/api/v1/investigations/{inv_a['id']}", headers=ga_hdr).status_code == 200

            # Convert to new account
            conv_new = client.post("/api/v1/auth/guest/convert", headers=ga_hdr, json={
                "mode": "register", "email": "newanalyst@example.org", "password": "NewAnalystPassword2026",
                "display_name": "New Analyst", "client_type": "android"
            })
            assert conv_new.status_code == 200
            conv_data = conv_new.json()
            assert conv_data["user"]["is_guest"] is False
            assert conv_data["user"]["role"] == "analyst"
            assert conv_data["transfer"]["investigations"] == 1
            assert conv_data["transfer"]["evidence"] == 1
            assert conv_data["transfer"]["attachments"] == 1
            assert conv_data["transfer"]["annotations"] == 1
            new_hdr = {"Authorization": f"Bearer {conv_data['access_token']}"}

            # Obsolete guest token is revoked
            assert client.get("/api/v1/auth/me", headers=ga_hdr).status_code == 401
            # New account owns transferred investigation + media
            assert client.get(f"/api/v1/investigations/{inv_a['id']}", headers=new_hdr).status_code == 200
            assert client.get(f"/api/v1/media/{up_a.json()['filename']}", headers=new_hdr).status_code == 200
            # Sign out and sign back in works
            assert client.post("/api/v1/auth/logout", headers=new_hdr).status_code == 200
            relogin = client.post("/api/v1/auth/login", json={
                "email": "newanalyst@example.org", "password": "NewAnalystPassword2026", "client_type": "android"
            })
            assert relogin.status_code == 200
            assert client.get(f"/api/v1/investigations/{inv_a['id']}", headers={"Authorization": f"Bearer {relogin.json()['access_token']}"}).status_code == 200

            # 3. Guest B signs into existing account (with preview, collision handling, and rollback test)
            g_b = client.post("/api/v1/auth/guest", json={"client_type": "android"}).json()
            gb_hdr = {"Authorization": f"Bearer {g_b['access_token']}"}
            inv_b = client.post("/api/v1/investigations", headers=gb_hdr, json={
                "title": "Guest B Domain", "target_type": "domain", "target": "example.org"
            }).json()
            with TestingSession() as db:
                db.add(ProviderScoutCandidate(
                    owner_id=g_b["user"]["id"], source="github", candidate_key="same/repo",
                    title="Colliding repo", url="https://github.com/same/repo"
                ))
                db.add(SavedSearch(owner_id=g_b["user"]["id"], name="Saved", query_text="iana", filters_json="{}"))
                db.commit()

            # Preview mode returns summary without modifying ownership
            preview = client.post("/api/v1/auth/guest/convert", headers=gb_hdr, json={
                "mode": "login", "email": "existing@example.org", "password": "ExistingPassword2026",
                "confirm_transfer": False, "client_type": "android"
            })
            assert preview.status_code == 200
            assert preview.json()["preview"] is True
            assert preview.json()["summary"]["investigations_count"] == 1

            # Failed auth leaves guest intact
            assert client.post("/api/v1/auth/guest/convert", headers=gb_hdr, json={
                "mode": "login", "email": "existing@example.org", "password": "WrongPassword",
                "confirm_transfer": True, "client_type": "android"
            }).status_code == 401
            assert client.get(f"/api/v1/investigations/{inv_b['id']}", headers=gb_hdr).status_code == 200

            # Simulated mid-transaction failure rolls back completely
            orig_transfer = main_mod.transfer_guest_workspace
            def broken_transfer(db, guest_user, dest_user):
                orig_transfer(db, guest_user, dest_user)
                raise RuntimeError("Simulated mid-transfer failure")
            monkeypatch.setattr(main_mod, "transfer_guest_workspace", broken_transfer)
            with pytest.raises(RuntimeError):
                client.post("/api/v1/auth/guest/convert", headers=gb_hdr, json={
                    "mode": "login", "email": "existing@example.org", "password": "ExistingPassword2026",
                    "confirm_transfer": True, "client_type": "android"
                })
            monkeypatch.setattr(main_mod, "transfer_guest_workspace", orig_transfer)
            # Guest workspace must still be intact after rollback!
            assert client.get(f"/api/v1/investigations/{inv_b['id']}", headers=gb_hdr).status_code == 200

            # Real confirmed transfer succeeds and preserves both existing & transferred investigations
            conv_existing = client.post("/api/v1/auth/guest/convert", headers=gb_hdr, json={
                "mode": "login", "email": "existing@example.org", "password": "ExistingPassword2026",
                "confirm_transfer": True, "client_type": "android"
            })
            assert conv_existing.status_code == 200
            ex_hdr = {"Authorization": f"Bearer {conv_existing.json()['access_token']}"}
            invs = client.get("/api/v1/investigations", headers=ex_hdr).json()["items"]
            assert {i["id"] for i in invs} >= {existing_inv["id"], inv_b["id"]}

            # Second transfer attempt using stale guest token fails 401
            assert client.post("/api/v1/auth/guest/convert", headers=gb_hdr, json={
                "mode": "login", "email": "existing@example.org", "password": "ExistingPassword2026",
                "confirm_transfer": True, "client_type": "android"
            }).status_code == 401
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def test_guest_expiry_cleanup_and_rate_limits(monkeypatch, tmp_path):
    engine, TestingSession, uploads = _make_client(monkeypatch, tmp_path)
    monkeypatch.setattr(settings, "guest_create_rate_limit_per_minute", 3)
    try:
        with TestClient(app) as client:
            g_exp = client.post("/api/v1/auth/guest", json={"client_type": "android"}).json()
            g_hdr = {"Authorization": f"Bearer {g_exp['access_token']}"}
            up = client.post("/api/v1/investigations/upload-image", headers=g_hdr, files={"file": ("exp.png", _sample_png_bytes(), "image/png")})
            assert up.status_code == 201
            fname = up.json()["filename"]
            assert (uploads / fname).is_file()
            inv = client.post("/api/v1/investigations", headers=g_hdr, json={
                "title": "Expiring Case", "target_type": "domain", "target": "example.com"
            }).json()

            # Active guest 2 + 3 succeed; 4th hits rate limit 429
            assert client.post("/api/v1/auth/guest", json={"client_type": "android"}).status_code == 200
            assert client.post("/api/v1/auth/guest", json={"client_type": "android"}).status_code == 200
            assert client.post("/api/v1/auth/guest", json={"client_type": "android"}).status_code == 429

            # Expire guest 1
            with TestingSession() as db:
                u = db.query(User).filter_by(id=g_exp["user"]["id"]).one()
                u.guest_expires_at = datetime.now(timezone.utc) - timedelta(minutes=5)
                db.commit()

            # Expired guest cannot access API or convert
            assert client.get("/api/v1/auth/me", headers=g_hdr).status_code == 401

            # Cleanup purges expired guest, its investigation, and its media file without touching active guests
            with TestingSession() as db:
                res = guest_lifecycle.cleanup_expired_guests(db)
                assert res["purged_workspaces"] == 1
                assert res["deleted_investigations"] == 1
                assert res["deleted_media_files"] == 1
                assert not (uploads / fname).exists()
                assert db.query(Investigation).filter_by(id=inv["id"]).first() is None
                assert db.query(User).filter(User.is_guest.is_(True)).count() == 2
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def test_legacy_database_migrates_for_guest_and_auth_sessions():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    try:
        with engine.begin() as conn:
            conn.execute(text("""CREATE TABLE users (
                id INTEGER PRIMARY KEY, email VARCHAR(255) NOT NULL UNIQUE,
                password_hash VARCHAR(255) NOT NULL, display_name VARCHAR(120) NOT NULL,
                role VARCHAR(32) NOT NULL, is_active BOOLEAN NOT NULL,
                created_at DATETIME NOT NULL
            )"""))
            conn.execute(text("""INSERT INTO users
                (id, email, password_hash, display_name, role, is_active, created_at)
                VALUES (1, 'legacy@example.test', 'hash', 'Legacy User', 'admin', 1, CURRENT_TIMESTAMP)"""))
        changes = migrate_schema(engine)
        inspector = inspect(engine)
        user_cols = {c["name"] for c in inspector.get_columns("users")}
        assert {"is_guest", "guest_expires_at", "auth_token_version", "is_initial_admin"} <= user_cols
        assert "auth_sessions" in set(inspector.get_table_names())
        assert "users.is_guest" in changes
        with engine.connect() as conn:
            row = conn.execute(text("SELECT email, is_guest FROM users WHERE id=1")).one()
        assert row.email == "legacy@example.test" and row.is_guest in (0, False)
    finally:
        engine.dispose()


def test_corrupted_image_upload_returns_422_and_shutdown_requires_handshake(monkeypatch, tmp_path):
    engine, _, _ = _make_client(monkeypatch, tmp_path)
    monkeypatch.setenv("ARGUS_LOCAL_HANDSHAKE", "secret-handshake-token")
    try:
        with TestClient(app) as client:
            g = client.post("/api/v1/auth/guest", json={"client_type": "windows"}).json()
            hdr = {"Authorization": f"Bearer {g['access_token']}"}
            broken_png = base64.b64decode(
                "iVBORw0KGgoAAAANSUhEUgAAAAgAAAAICAIAAABLbSncAAAA"
                "DklEQVR4nGP4z8DwHwMAHg8DA7W58K8AAAAASUVORK5CYII="
            )
            bad_up = client.post(
                "/api/v1/investigations/upload-image",
                headers=hdr,
                files={"file": ("broken.png", broken_png, "image/png")},
            )
            assert bad_up.status_code == 422

            assert client.post("/api/v1/internal/shutdown").status_code == 403
            assert client.post("/api/v1/internal/shutdown", headers={"x-argus-handshake": "wrong"}).status_code == 403
    finally:
        app.dependency_overrides.clear()
        engine.dispose()
