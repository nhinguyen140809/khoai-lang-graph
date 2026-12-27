"""a step names the state that its walk kept after it, in place of a copy of that state

Revision ID: d4f8b2c6e915
Revises: c5e9a3d7b214
Create Date: 2026-12-27 21:00:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d4f8b2c6e915"
down_revision: str | None = "c5e9a3d7b214"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("run_steps") as batch:
        batch.add_column(sa.Column("checkpoint_id", sa.String(), nullable=True))
        batch.drop_column("state_json")


def downgrade() -> None:
    with op.batch_alter_table("run_steps") as batch:
        batch.add_column(sa.Column("state_json", sa.LargeBinary(), nullable=True))
        batch.drop_column("checkpoint_id")
