"""the view of the app that a user chose

Revision ID: f7c2a9d4e183
Revises: e5b8c2d7f016
Create Date: 2026-12-20 19:00:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f7c2a9d4e183"
down_revision: str | None = "e5b8c2d7f016"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("user_settings", sa.Column("preferred_view", sa.String(), nullable=True))


def downgrade() -> None:
    op.drop_column("user_settings", "preferred_view")
