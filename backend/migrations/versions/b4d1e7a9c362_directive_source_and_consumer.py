"""where the instruction of a directive came from, and the step that received it

Revision ID: b4d1e7a9c362
Revises: f7c2a9d4e183
Create Date: 2026-12-22 11:00:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b4d1e7a9c362"
down_revision: str | None = "f7c2a9d4e183"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("directives", schema=None) as batch_op:
        batch_op.add_column(sa.Column("source", sa.String(), nullable=True))
        batch_op.add_column(sa.Column("consumed_by_step_id", sa.Uuid(), nullable=True))
    # A directive of an earlier version came from a message (an `intent`), from the answer of a
    # review (a `rework` the user decided) or from a step that asked for the interviews again.
    op.execute(
        "UPDATE directives SET source = CASE"
        " WHEN kind = 'intent' THEN 'message'"
        " WHEN human_decision_id IS NOT NULL THEN 'review_feedback'"
        " ELSE 'rework' END"
    )
    with op.batch_alter_table("directives", schema=None) as batch_op:
        batch_op.alter_column("source", existing_type=sa.String(), nullable=False)


def downgrade() -> None:
    with op.batch_alter_table("directives", schema=None) as batch_op:
        batch_op.drop_column("consumed_by_step_id")
        batch_op.drop_column("source")
