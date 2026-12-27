"""the summaries of the older part of long conversations

Revision ID: a4d8e2c6f913
Revises: d9b3f6a1c274
Create Date: 2026-12-27 12:00:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a4d8e2c6f913"
down_revision: str | None = "d9b3f6a1c274"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "memory_summaries",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("scope_kind", sa.String(), nullable=False),
        sa.Column("scope_id", sa.Uuid(), nullable=False),
        sa.Column("agent_role", sa.String(), nullable=True),
        sa.Column("first_source_id", sa.Uuid(), nullable=False),
        sa.Column("last_source_id", sa.Uuid(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("model_id", sa.String(), nullable=False),
        sa.Column("prompt_version", sa.Integer(), nullable=False),
        sa.Column("created_in_step_id", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_memory_summaries")),
    )
    op.create_index(
        op.f("ix_memory_summaries_project_id"), "memory_summaries", ["project_id"], unique=False
    )
    op.create_index(
        op.f("ix_memory_summaries_created_in_step_id"),
        "memory_summaries",
        ["created_in_step_id"],
        unique=False,
    )
    op.create_index(
        "uq_memory_summaries_scope_last_source",
        "memory_summaries",
        ["scope_kind", "scope_id", "agent_role", "last_source_id"],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index("uq_memory_summaries_scope_last_source", table_name="memory_summaries")
    op.drop_index(op.f("ix_memory_summaries_created_in_step_id"), table_name="memory_summaries")
    op.drop_index(op.f("ix_memory_summaries_project_id"), table_name="memory_summaries")
    op.drop_table("memory_summaries")
