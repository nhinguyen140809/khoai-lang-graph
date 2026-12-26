"""keep the budgets of the users in a table of their own, and the usage of the runs, their steps
and the replies of the assistant only in the ledger of the costs

Revision ID: c7f3a9d2e514
Revises: b4e8d2a6c931
Create Date: 2026-12-26 14:00:00.000000
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c7f3a9d2e514"
down_revision: str | None = "b4e8d2a6c931"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# The value as this revision wrote it; a migration does not read the code that may change.
_MONTH = "month"
# The tables that kept a copy of the usage, which the ledger of the costs now holds alone.
_USAGE_TABLES = ("runs", "run_steps", "assistant_turns")
_NO_USAGE = b"{}"

_BUDGETS = sa.table(
    "budgets",
    sa.column("id", sa.Uuid()),
    sa.column("user_id", sa.Uuid()),
    sa.column("period", sa.String()),
    sa.column("limit_usd", sa.Float()),
)
_USERS = sa.table(
    "users",
    sa.column("id", sa.Uuid()),
    sa.column("monthly_budget_usd", sa.Double()),
)


def upgrade() -> None:
    """Create the budgets with the budget of each user who set one, then drop the old columns."""
    op.create_table(
        "budgets",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("period", sa.String(), nullable=False),
        sa.Column("limit_usd", sa.Float(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("uq_budgets_user_period", "budgets", ["user_id", "period"], unique=True)
    bind = op.get_bind()
    users = bind.execute(
        sa.select(_USERS.c.id, _USERS.c.monthly_budget_usd).where(
            _USERS.c.monthly_budget_usd.is_not(None)
        )
    ).all()
    if users:
        op.bulk_insert(
            _BUDGETS,
            [
                {
                    "id": uuid.uuid4(),  # noqa: TID251 - a migration reads no code of the app
                    "user_id": user.id,
                    "period": _MONTH,
                    "limit_usd": user.monthly_budget_usd,
                }
                for user in users
            ],
        )
    with op.batch_alter_table("users", schema=None) as batch_op:
        batch_op.drop_column("monthly_budget_usd")
    for table in _USAGE_TABLES:
        with op.batch_alter_table(table, schema=None) as batch_op:
            batch_op.drop_column("usage_json")


def downgrade() -> None:
    """Put the columns back: the budgets return to the users, the usage starts empty."""
    bind = op.get_bind()
    for table in _USAGE_TABLES:
        with op.batch_alter_table(table, schema=None) as batch_op:
            batch_op.add_column(sa.Column("usage_json", sa.LargeBinary(), nullable=True))
        usage = sa.table(table, sa.column("usage_json", sa.LargeBinary()))
        bind.execute(usage.update().values(usage_json=_NO_USAGE))
        with op.batch_alter_table(table, schema=None) as batch_op:
            batch_op.alter_column("usage_json", existing_type=sa.LargeBinary(), nullable=False)
    with op.batch_alter_table("users", schema=None) as batch_op:
        batch_op.add_column(sa.Column("monthly_budget_usd", sa.Double(), nullable=True))
    for budget in bind.execute(
        sa.select(_BUDGETS.c.user_id, _BUDGETS.c.limit_usd).where(_BUDGETS.c.period == _MONTH)
    ).all():
        bind.execute(
            _USERS.update()
            .where(_USERS.c.id == budget.user_id)
            .values(monthly_budget_usd=budget.limit_usd)
        )
    op.drop_index("uq_budgets_user_period", table_name="budgets")
    op.drop_table("budgets")
