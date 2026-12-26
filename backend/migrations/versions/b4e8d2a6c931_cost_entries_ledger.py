"""keep the costs of the users in a ledger: one entry per cost, copied from the usage of each old
step of a run and each old reply of the assistant

Revision ID: b4e8d2a6c931
Revises: d6a3b8e1f420
Create Date: 2026-12-26 10:00:00.000000
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Sequence
from typing import Any

import sqlalchemy as sa
from alembic import op

revision: str = "b4e8d2a6c931"
down_revision: str | None = "d6a3b8e1f420"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# The values as this revision wrote them; a migration does not read the code that may change.
_RUN_STEP = "run_step"
_ASSISTANT_REPLY = "assistant_reply"
_ASSISTANT_ROLE = "assistant"
_COST_DECIMALS = 6
_TOKEN_KEYS = ("input_tokens", "output_tokens", "cache_read_tokens", "cache_write_tokens")

_ENTRIES = sa.table(
    "cost_entries",
    sa.column("id", sa.Uuid()),
    sa.column("user_id", sa.Uuid()),
    sa.column("project_id", sa.Uuid()),
    sa.column("source", sa.String()),
    sa.column("source_id", sa.Uuid()),
    sa.column("agent_role", sa.String()),
    sa.column("model_id", sa.String()),
    *(sa.column(key, sa.Integer()) for key in _TOKEN_KEYS),
    sa.column("cost_usd", sa.Float()),
    sa.column("duration_ms", sa.Integer()),
    sa.column("occurred_at", sa.DateTime()),
)
_RUNS = sa.table(
    "runs",
    sa.column("id", sa.Uuid()),
    sa.column("started_by", sa.Uuid()),
    sa.column("project_id", sa.Uuid()),
)
_STEPS = sa.table(
    "run_steps",
    sa.column("id", sa.Uuid()),
    sa.column("run_id", sa.Uuid()),
    sa.column("agent_role", sa.String()),
    sa.column("model_id", sa.String()),
    sa.column("usage_json", sa.LargeBinary()),
    sa.column("started_at", sa.DateTime()),
)
_TURNS = sa.table(
    "assistant_turns",
    sa.column("id", sa.Uuid()),
    sa.column("user_id", sa.Uuid()),
    sa.column("project_id", sa.Uuid()),
    sa.column("model_id", sa.String()),
    sa.column("usage_json", sa.LargeBinary()),
    sa.column("created_at", sa.DateTime()),
)


def _amounts(blob: bytes | None) -> dict[str, float | int] | None:
    """The amounts that a stored usage keeps, a missing or non-numeric one as zero; None when they
    are all zero."""
    stored = json.loads(bytes(blob or b"{}").decode("utf-8")) or {}

    def amount(key: str) -> float:
        value = stored.get(key, 0)
        return float(value) if isinstance(value, int | float) else 0.0

    amounts: dict[str, float | int] = {key: int(amount(key)) for key in _TOKEN_KEYS}
    amounts["cost_usd"] = round(amount("cost_usd"), _COST_DECIMALS)
    amounts["duration_ms"] = int(amount("duration_ms"))
    return amounts if any(amounts.values()) else None


def _entries_of(rows: Sequence[sa.Row[*tuple[Any, ...]]], source: str) -> list[dict[str, object]]:
    """The entry of each row whose usage is not all zero; a row reads as `id`, `user_id`,
    `project_id`, `agent_role`, `model_id`, `usage_json` and `occurred_at`."""
    return [
        {
            "id": uuid.uuid4(),  # noqa: TID251 - a migration reads no code of the app
            "user_id": row.user_id,
            "project_id": row.project_id,
            "source": source,
            "source_id": row.id,
            "agent_role": row.agent_role,
            "model_id": row.model_id,
            "occurred_at": row.occurred_at,
            **amounts,
        }
        for row in rows
        if (amounts := _amounts(row.usage_json)) is not None
    ]


def _copy_old_costs() -> None:
    connection = op.get_bind()
    steps = connection.execute(
        sa.select(
            _STEPS.c.id,
            _RUNS.c.started_by.label("user_id"),
            _RUNS.c.project_id,
            _STEPS.c.agent_role,
            _STEPS.c.model_id,
            _STEPS.c.usage_json,
            _STEPS.c.started_at.label("occurred_at"),
        ).join(_RUNS, _RUNS.c.id == _STEPS.c.run_id)
    ).all()
    turns = connection.execute(
        sa.select(
            _TURNS.c.id,
            _TURNS.c.user_id,
            _TURNS.c.project_id,
            sa.literal(_ASSISTANT_ROLE).label("agent_role"),
            _TURNS.c.model_id,
            _TURNS.c.usage_json,
            _TURNS.c.created_at.label("occurred_at"),
        )
    ).all()
    entries = _entries_of(steps, _RUN_STEP) + _entries_of(turns, _ASSISTANT_REPLY)
    if entries:
        connection.execute(sa.insert(_ENTRIES), entries)


def upgrade() -> None:
    op.create_table(
        "cost_entries",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("source", sa.String(), nullable=False),
        sa.Column("source_id", sa.Uuid(), nullable=False),
        sa.Column("agent_role", sa.String(), nullable=True),
        sa.Column("model_id", sa.String(), nullable=True),
        sa.Column("input_tokens", sa.Integer(), nullable=False),
        sa.Column("output_tokens", sa.Integer(), nullable=False),
        sa.Column("cache_read_tokens", sa.Integer(), nullable=False),
        sa.Column("cache_write_tokens", sa.Integer(), nullable=False),
        sa.Column("cost_usd", sa.Float(), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=False),
        sa.Column("occurred_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_cost_entries")),
    )
    op.create_index("ix_cost_entries_user_occurred", "cost_entries", ["user_id", "occurred_at"])
    op.create_index("ix_cost_entries_source", "cost_entries", ["source", "source_id"])
    _copy_old_costs()


def downgrade() -> None:
    op.drop_index("ix_cost_entries_source", table_name="cost_entries")
    op.drop_index("ix_cost_entries_user_occurred", table_name="cost_entries")
    op.drop_table("cost_entries")
