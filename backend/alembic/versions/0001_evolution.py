"""ARGUS evolution schema migration."""
from alembic import op
from app.core.migrations import migrate_schema

revision = "0001_evolution"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    migrate_schema(bind.engine)


def downgrade() -> None:
    pass
