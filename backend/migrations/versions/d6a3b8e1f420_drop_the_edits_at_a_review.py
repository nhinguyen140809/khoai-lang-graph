"""drop the edits at a review: no checkpoint opens its documents to edits, and no decision lists
the items that the user edited

Revision ID: d6a3b8e1f420
Revises: c2e7f4a9d815
Create Date: 2026-12-24 10:00:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d6a3b8e1f420"
down_revision: str | None = "c2e7f4a9d815"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("interrupts", schema=None) as batch_op:
        batch_op.drop_column("allow_edits")
    with op.batch_alter_table("human_decisions", schema=None) as batch_op:
        batch_op.drop_column("modified_items_json")


def downgrade() -> None:
    with op.batch_alter_table("human_decisions", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column("modified_items_json", sa.LargeBinary(), nullable=False, server_default="[]")
        )
    with op.batch_alter_table("interrupts", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column("allow_edits", sa.Boolean(), nullable=False, server_default=sa.false())
        )
