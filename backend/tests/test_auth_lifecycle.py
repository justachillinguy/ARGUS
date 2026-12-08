from __future__ import annotations

import pytest
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base
from app.core.migrations import migrate_schema
from app.models import User


def test_initial_admin_partial_unique_index_arbitrates_concurrent_claims():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    try:
        with Session() as db:
            db.add(User(email="first@example.test", password_hash="unused", role="admin", is_initial_admin=True))
            db.commit()
            db.add(User(email="racing@example.test", password_hash="unused", role="admin", is_initial_admin=True))
            with pytest.raises(IntegrityError):
                db.commit()
            db.rollback()
            assert db.query(User).count() == 1
    finally:
        engine.dispose()


def test_existing_users_table_migrates_without_losing_rows_and_adds_claim_index():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    try:
        with engine.begin() as conn:
            conn.execute(text("CREATE TABLE users (id INTEGER PRIMARY KEY, email VARCHAR(255) NOT NULL UNIQUE, password_hash VARCHAR(255) NOT NULL, display_name VARCHAR(120) NOT NULL DEFAULT 'Analyst', role VARCHAR(32) NOT NULL DEFAULT 'analyst', is_active BOOLEAN NOT NULL DEFAULT 1)"))
            conn.execute(text("INSERT INTO users (id, email, password_hash, display_name, role, is_active) VALUES (1, 'legacy@example.test', 'hash', 'Legacy', 'admin', 1)"))
        changes = migrate_schema(engine)
        inspector = inspect(engine)
        assert "users.is_initial_admin" in changes
        assert "is_initial_admin" in {column["name"] for column in inspector.get_columns("users")}
        assert any(index["name"] == "uq_users_initial_admin" for index in inspector.get_indexes("users"))
        with engine.connect() as conn:
            row = conn.execute(text("SELECT email, is_initial_admin FROM users WHERE id=1")).one()
        assert row.email == "legacy@example.test" and row.is_initial_admin in (False, 0)
    finally:
        engine.dispose()
