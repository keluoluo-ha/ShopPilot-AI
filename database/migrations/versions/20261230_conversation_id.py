"""Alembic migration: group workflow runs into persistent conversations."""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision: str = "c0nv3rsat10n"
down_revision: str | None = "386ba202aeea"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("workflow_runs") as batch:
        batch.add_column(sa.Column("conversation_id", sa.String(length=64), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("workflow_runs") as batch:
        batch.drop_column("conversation_id")
