from sqlalchemy import create_engine, inspect
from sqlalchemy.orm import sessionmaker

from app.core.database import Base
from app.core.migrations import migrate_schema
from app.models import User


def test_provider_scout_schema_addition_preserves_existing_user_rows():
    engine = create_engine("sqlite://")
    new_tables = {"provider_scout_candidates", "search_fabric_runs"}
    existing_tables = [table for table in Base.metadata.sorted_tables if table.name not in new_tables]
    Base.metadata.create_all(engine, tables=existing_tables)
    Session = sessionmaker(bind=engine)
    try:
        with Session() as db:
            db.add(User(email="preserved@example.test", password_hash="existing-hash"))
            db.commit()

        migrate_schema(engine)

        assert "provider_scout_candidates" in inspect(engine).get_table_names()
        assert "search_fabric_runs" in inspect(engine).get_table_names()
        with Session() as db:
            existing = db.query(User).filter_by(email="preserved@example.test").one()
            assert existing.password_hash == "existing-hash"
    finally:
        engine.dispose()
