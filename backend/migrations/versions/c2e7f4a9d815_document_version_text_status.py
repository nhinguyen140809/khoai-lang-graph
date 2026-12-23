"""whether the plain text of a document version has been read

Revision ID: c2e7f4a9d815
Revises: b4d1e7a9c362
Create Date: 2026-12-23 10:00:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c2e7f4a9d815"
down_revision: str | None = "b4d1e7a9c362"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("document_versions", schema=None) as batch_op:
        batch_op.add_column(sa.Column("text_status", sa.String(), nullable=True))
    # Every version of an earlier version had its text read during its upload.
    op.execute("UPDATE document_versions SET text_status = 'ready'")
    with op.batch_alter_table("document_versions", schema=None) as batch_op:
        batch_op.alter_column("text_status", existing_type=sa.String(), nullable=False)


def downgrade() -> None:
    with op.batch_alter_table("document_versions", schema=None) as batch_op:
        batch_op.drop_column("text_status")
