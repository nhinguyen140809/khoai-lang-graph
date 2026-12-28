"""the key of a step and the update of the state that it returned

Revision ID: c5e9a3d7b214
Revises: b7e1f4a9c352
Create Date: 2026-12-27 18:00:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c5e9a3d7b214"
down_revision: str | None = "b7e1f4a9c352"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_SUCCEEDED_SQL = "status = 'succeeded'"


def upgrade() -> None:
    with op.batch_alter_table("run_steps") as batch:
        batch.add_column(sa.Column("step_seq", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("state_update_json", sa.LargeBinary(), nullable=True))
    op.create_index(
        "uq_run_steps_succeeded_step_seq",
        "run_steps",
        ["run_id", "step_seq"],
        unique=True,
        sqlite_where=sa.text(_SUCCEEDED_SQL),
        postgresql_where=sa.text(_SUCCEEDED_SQL),
    )


def downgrade() -> None:
    op.drop_index("uq_run_steps_succeeded_step_seq", table_name="run_steps")
    with op.batch_alter_table("run_steps") as batch:
        batch.drop_column("state_update_json")
        batch.drop_column("step_seq")
