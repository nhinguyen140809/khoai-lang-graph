"""what a step that succeeded did, for the steps after it

Revision ID: b7e1f4a9c352
Revises: a4d8e2c6f913
Create Date: 2026-12-27 13:00:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b7e1f4a9c352"
down_revision: str | None = "a4d8e2c6f913"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("run_steps") as batch:
        batch.add_column(sa.Column("recap_json", sa.LargeBinary(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("run_steps") as batch:
        batch.drop_column("recap_json")
