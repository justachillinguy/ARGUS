"""Idempotent database schema migration engine for SQLite and PostgreSQL.

Ensures existing ARGUS databases upgrade cleanly without losing data, while
recording applied migration versions in `schema_migrations`.
"""
from __future__ import annotations

from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import sessionmaker

from app.core.database import Base
from app.models import SchemaMigration


MIGRATION_VERSION = "2026_12_09_008_guest_sessions_and_auth_refresh"
MIGRATION_DESCRIPTION = "Guest identities, retention expiry, and revocable refresh-token sessions"

COLUMN_ADDITIONS: dict[str, list[tuple[str, str]]] = {
    "users": [
        ("must_change_password", "BOOLEAN NOT NULL DEFAULT 0"),
        ("auth_token_version", "INTEGER NOT NULL DEFAULT 0"),
        ("is_initial_admin", "BOOLEAN NOT NULL DEFAULT 0"),
        ("is_guest", "BOOLEAN NOT NULL DEFAULT 0"),
        ("guest_expires_at", "DATETIME"),
    ],
    "google_oauth_states": [
        ("requested_scopes", "TEXT NOT NULL DEFAULT ''"),
    ],
    "investigations": [
        ("mode", "VARCHAR(32) NOT NULL DEFAULT 'standard'"),
        ("ai_mode", "VARCHAR(24) NOT NULL DEFAULT 'hybrid'"),
        ("max_hops", "INTEGER NOT NULL DEFAULT 2"),
        ("max_tasks", "INTEGER NOT NULL DEFAULT 40"),
        ("scope_json", "TEXT NOT NULL DEFAULT '{}'"),
        ("is_hidden", "BOOLEAN NOT NULL DEFAULT 0"),
        ("exclude_from_correlation", "BOOLEAN NOT NULL DEFAULT 0"),
        ("paused_at", "DATETIME"),
    ],
    "entities": [
        ("is_primary_target", "BOOLEAN NOT NULL DEFAULT 0"),
        ("source_count", "INTEGER NOT NULL DEFAULT 1"),
    ],
    "relationships": [
        ("collection_source", "VARCHAR(80) NOT NULL DEFAULT ''"),
        ("verification_status", "VARCHAR(32) NOT NULL DEFAULT 'directly_observed'"),
        ("is_inferred", "BOOLEAN NOT NULL DEFAULT 0"),
        ("observation_count", "INTEGER NOT NULL DEFAULT 1"),
        ("first_seen", "DATETIME"),
        ("last_seen", "DATETIME"),
    ],
    "evidence": [
        ("source_id", "VARCHAR(80) NOT NULL DEFAULT ''"),
        ("publication_at", "DATETIME"),
        ("expires_at", "DATETIME"),
        ("source_reliability", "FLOAT NOT NULL DEFAULT 0.8"),
        ("observation_tier", "VARCHAR(32) NOT NULL DEFAULT 'normalized_fact'"),
        ("freshness_status", "VARCHAR(32) NOT NULL DEFAULT 'fresh'"),
        ("version", "INTEGER NOT NULL DEFAULT 1"),
    ],
    "module_runs": [
        ("task_id", "INTEGER"),
        ("hop_depth", "INTEGER NOT NULL DEFAULT 0"),
        ("priority", "INTEGER NOT NULL DEFAULT 50"),
        ("target_value", "VARCHAR(500) NOT NULL DEFAULT ''"),
        ("cache_hit", "BOOLEAN NOT NULL DEFAULT 0"),
    ],
    "investigation_tasks": [
        ("lease_owner", "VARCHAR(80) NOT NULL DEFAULT ''"),
        ("lease_expires_at", "DATETIME"),
        ("heartbeat_at", "DATETIME"),
    ],
}


def migrate_schema(target_engine: Engine) -> list[str]:
    """Create new tables and add any missing columns to existing tables safely."""
    import app.models  # noqa: F401 - register all declarative models

    Base.metadata.create_all(bind=target_engine)
    inspector = inspect(target_engine)
    existing_tables = set(inspector.get_table_names())
    applied_changes: list[str] = []

    with target_engine.begin() as conn:
        for table_name, columns in COLUMN_ADDITIONS.items():
            if table_name not in existing_tables:
                continue
            existing_cols = {col["name"] for col in inspector.get_columns(table_name)}
            for col_name, col_ddl in columns:
                if col_name not in existing_cols:
                    ddl = col_ddl
                    if target_engine.dialect.name == "postgresql":
                        ddl = ddl.replace("DATETIME", "TIMESTAMP WITH TIME ZONE")
                        if ddl.startswith("BOOLEAN "):
                            ddl = ddl.replace("DEFAULT 0", "DEFAULT FALSE")
                    conn.execute(text(f"ALTER TABLE {table_name} ADD COLUMN {col_name} {ddl}"))
                    applied_changes.append(f"{table_name}.{col_name}")
        if "users" in existing_tables:
            initial_admin_predicate = "is_initial_admin IS TRUE" if target_engine.dialect.name == "postgresql" else "is_initial_admin = 1"
            conn.execute(text(f"CREATE UNIQUE INDEX IF NOT EXISTS uq_users_initial_admin ON users (is_initial_admin) WHERE {initial_admin_predicate}"))
        if "investigation_events" in existing_tables:
            conn.execute(text("CREATE INDEX IF NOT EXISTS ix_investigation_events_scope_id ON investigation_events (investigation_id, id)"))
        if "investigation_tasks" in existing_tables:
            conn.execute(text("CREATE INDEX IF NOT EXISTS ix_investigation_tasks_lease_owner ON investigation_tasks (lease_owner)"))
            conn.execute(text("CREATE INDEX IF NOT EXISTS ix_investigation_tasks_lease_expires_at ON investigation_tasks (lease_expires_at)"))

    Session = sessionmaker(bind=target_engine)
    with Session() as db:
        if not db.query(SchemaMigration).filter_by(version=MIGRATION_VERSION).first():
            db.add(SchemaMigration(version=MIGRATION_VERSION, description=MIGRATION_DESCRIPTION))
            db.commit()
            applied_changes.append(f"migration:{MIGRATION_VERSION}")
    return applied_changes
