"""the verdict of the last validation of a run, apart from whether its walk ended

Revision ID: c5e9a1d3f720
Revises: b4d8f2a6c013
Create Date: 2026-11-29 16:00:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c5e9a1d3f720"
down_revision: str | None = "b4d8f2a6c013"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("runs") as batch:
        batch.add_column(sa.Column("validation_status", sa.String(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("runs") as batch:
        batch.drop_column("validation_status")
