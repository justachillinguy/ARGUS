from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base, get_db
from app.core.config import settings
from app.main import app


def test_default_local_login_is_captive_until_password_rotation(monkeypatch):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    TestSession = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)

    def override_db():
        with TestSession() as session:
            yield session

    monkeypatch.setattr(settings, "argus_bootstrap_default_admin", True)
    monkeypatch.setattr("app.main.engine", engine)
    monkeypatch.setattr("app.main.SessionLocal", TestSession)
    app.dependency_overrides[get_db] = override_db
    try:
        with TestClient(app) as client:
            status = client.get("/api/v1/auth/status")
            assert status.status_code == 200 and status.json()["default_login_available"] is True
            login = client.post("/api/v1/auth/login", json={"email": "argus", "password": "argus"})
            assert login.status_code == 200
            token = login.json()["access_token"]
            headers = {"Authorization": f"Bearer {token}"}
            assert login.json()["user"]["must_change_password"] is True
            assert client.get("/api/v1/auth/me", headers=headers).json()["must_change_password"] is True
            assert client.get("/api/v1/investigations", headers=headers).status_code == 403
            assert client.post("/api/v1/auth/change-password", headers=headers, json={
                "current_password": "wrong", "new_password": "DifferentHorse2030",
            }).status_code == 400
            changed = client.post("/api/v1/auth/change-password", headers=headers, json={
                "current_password": "argus", "new_password": "DifferentHorse2030",
            })
            assert changed.status_code == 200 and changed.json()["user"]["must_change_password"] is False
            assert client.get("/api/v1/investigations", headers=headers).status_code == 401
            headers = {"Authorization": f"Bearer {changed.json()['access_token']}"}
            assert client.get("/api/v1/investigations", headers=headers).status_code == 200
            assert client.post("/api/v1/auth/login", json={"email": "argus", "password": "argus"}).status_code == 401
            assert client.post("/api/v1/auth/login", json={"email": "argus", "password": "DifferentHorse2030"}).status_code == 200
    finally:
        app.dependency_overrides.clear()
        Base.metadata.drop_all(engine)
        engine.dispose()


def test_default_account_bootstrap_does_not_replace_existing_database_users(monkeypatch):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    TestSession = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    # Simulate the users table from the pre-5.1 schema: migration must add new
    # columns without replacing or resetting the existing account.
    with engine.begin() as conn:
        conn.execute(text("""CREATE TABLE users (
            id INTEGER PRIMARY KEY, email VARCHAR(255) NOT NULL UNIQUE,
            password_hash VARCHAR(255) NOT NULL, display_name VARCHAR(120) NOT NULL,
            role VARCHAR(32) NOT NULL, is_active BOOLEAN NOT NULL,
            created_at DATETIME NOT NULL
        )"""))
        conn.execute(text("""INSERT INTO users
            (id, email, password_hash, display_name, role, is_active, created_at)
            VALUES (7, 'existing@example.test', 'existing-hash', 'Existing Analyst', 'analyst', 1, CURRENT_TIMESTAMP)"""))
    monkeypatch.setattr(settings, "argus_bootstrap_default_admin", True)
    monkeypatch.setattr("app.main.engine", engine)
    monkeypatch.setattr("app.main.SessionLocal", TestSession)

    def override_db():
        with TestSession() as db:
            yield db
    app.dependency_overrides[get_db] = override_db
    try:
        with TestClient(app) as client:
            status = client.get("/api/v1/auth/status")
            assert status.json()["initialized"] is True
            assert status.json()["default_login_available"] is False
            assert client.post("/api/v1/auth/login", json={"email": "argus", "password": "argus"}).status_code == 401
    finally:
        app.dependency_overrides.clear()
        Base.metadata.drop_all(engine)
        engine.dispose()
