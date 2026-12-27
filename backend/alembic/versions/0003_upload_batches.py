"""Add upload_batches table

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-27

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003"
down_revision: Union[str, None] = "0002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "upload_batches",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("batch_id", sa.String(100), nullable=False, unique=True),
        sa.Column(
            "batch_type",
            sa.Enum("linelist", "pms", name="batchtype"),
            nullable=False,
        ),
        sa.Column("file_name", sa.String(255), nullable=False),
        sa.Column("row_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "uploaded_by",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index("ix_upload_batches_batch_id", "upload_batches", ["batch_id"])
    op.create_index("ix_upload_batches_batch_type", "upload_batches", ["batch_type"])
    op.create_index("ix_upload_batches_created_at", "upload_batches", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_upload_batches_created_at", table_name="upload_batches")
    op.drop_index("ix_upload_batches_batch_type", table_name="upload_batches")
    op.drop_index("ix_upload_batches_batch_id", table_name="upload_batches")
    op.drop_table("upload_batches")
    op.execute("DROP TYPE IF EXISTS batchtype")
