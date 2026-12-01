"""the words of the user that led to a version of an item

Revision ID: a4c8e2f6b135
Revises: d7f1b3c5e924
Create Date: 2026-11-30 12:00:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a4c8e2f6b135"
down_revision: str | None = "d7f1b3c5e924"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "revision_answers",
        sa.Column("item_id", sa.Uuid(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("request_key", sa.String(), nullable=False),
        sa.Column("words", sa.Text(), nullable=False),
        sa.Column("step_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["item_id", "version"],
            ["item_revisions.item_id", "item_revisions.version"],
            name=op.f("fk_revision_answers_item_id_item_revisions"),
        ),
        sa.PrimaryKeyConstraint(
            "item_id", "version", "run_id", "request_key", name=op.f("pk_revision_answers")
        ),
    )


def downgrade() -> None:
    op.drop_table("revision_answers")
