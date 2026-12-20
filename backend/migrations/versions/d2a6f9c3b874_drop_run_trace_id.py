"""drop the trace id of a run, which was never set: a run may have several traces

Revision ID: d2a6f9c3b874
Revises: c1d7e4a82b36
Create Date: 2026-12-20 13:30:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d2a6f9c3b874"
down_revision: str | None = "c1d7e4a82b36"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("runs", schema=None) as batch_op:
        batch_op.drop_column("trace_id")


def downgrade() -> None:
    with op.batch_alter_table("runs", schema=None) as batch_op:
        batch_op.add_column(sa.Column("trace_id", sa.String(), nullable=True))
