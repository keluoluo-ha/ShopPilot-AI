"""Initial database setup: extensions and schemas.

Revision ID: 0001
Revises:
Create Date: 2026-12-13
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.execute("CREATE EXTENSION IF NOT EXISTS pgcrypto")
    op.execute("CREATE EXTENSION IF NOT EXISTS citext")
    op.execute("CREATE SCHEMA IF NOT EXISTS knowledge")
    op.execute("CREATE SCHEMA IF NOT EXISTS checkpoint")


def downgrade() -> None:
    op.execute("DROP SCHEMA IF EXISTS checkpoint")
    op.execute("DROP SCHEMA IF EXISTS knowledge")
    # Extensions are kept: other objects may depend on them.
