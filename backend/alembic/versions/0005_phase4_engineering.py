"""Phase 4: async OCR metadata, revisions, BOM entries, and weld tracking

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-27

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0005"
down_revision: Union[str, None] = "0004"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Extend PostgreSQL enum type for ISOStatus with queued/processing states
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        with op.get_context().autocommit_block():
            op.execute("ALTER TYPE isostatus ADD VALUE IF NOT EXISTS 'queued'")
            op.execute("ALTER TYPE isostatus ADD VALUE IF NOT EXISTS 'processing'")

    # Extend iso_drawings with OCR metadata, engineering fields, and revision tracking
    op.add_column("iso_drawings", sa.Column("error_message", sa.Text(), nullable=True))
    op.add_column("iso_drawings", sa.Column("ocr_confidence", sa.JSON(), nullable=True))
    op.add_column("iso_drawings", sa.Column("ocr_provider", sa.String(), nullable=True, server_default="tesseract"))
    op.add_column("iso_drawings", sa.Column("ocr_attempts", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("iso_drawings", sa.Column("revision", sa.String(), nullable=True))
    op.add_column("iso_drawings", sa.Column("schedule", sa.String(), nullable=True))
    op.add_column("iso_drawings", sa.Column("design_pressure", sa.String(), nullable=True))
    op.add_column("iso_drawings", sa.Column("design_temperature", sa.String(), nullable=True))
    op.add_column("iso_drawings", sa.Column("from_equipment", sa.String(), nullable=True))
    op.add_column("iso_drawings", sa.Column("to_equipment", sa.String(), nullable=True))
    op.add_column(
        "iso_drawings",
        sa.Column(
            "supersedes_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("iso_drawings.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.add_column(
        "iso_drawings",
        sa.Column("is_superseded", sa.Boolean(), nullable=False, server_default="false"),
    )
    op.create_index("ix_iso_drawings_line_number", "iso_drawings", ["line_number"])
    op.create_index("ix_iso_drawings_supersedes_id", "iso_drawings", ["supersedes_id"])

    # Create bom_entries table
    op.create_table(
        "bom_entries",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "iso_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("iso_drawings.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("item_no", sa.String(), nullable=True),
        sa.Column("component_type", sa.String(), nullable=False),
        sa.Column("description", sa.String(), nullable=True),
        sa.Column("pipe_size", sa.String(), nullable=True),
        sa.Column("spec", sa.String(), nullable=True),
        sa.Column("material", sa.String(), nullable=True),
        sa.Column("rating", sa.String(), nullable=True),
        sa.Column("quantity", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("validation_status", sa.String(), nullable=False, server_default="pending"),
        sa.Column("validation_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_bom_entries_iso_id", "bom_entries", ["iso_id"])

    # Create welds table
    op.create_table(
        "welds",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "iso_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("iso_drawings.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("weld_number", sa.String(), nullable=False),
        sa.Column("weld_type", sa.String(), nullable=True),
        sa.Column("pipe_size", sa.String(), nullable=True),
        sa.Column("welder_stamp", sa.String(), nullable=True),
        sa.Column("ndt_method", sa.String(), nullable=True),
        sa.Column("ndt_status", sa.String(), nullable=False, server_default="pending"),
        sa.Column("inspection_date", sa.DateTime(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_welds_iso_id", "welds", ["iso_id"])


def downgrade() -> None:
    op.drop_index("ix_welds_iso_id", table_name="welds")
    op.drop_table("welds")
    op.drop_index("ix_bom_entries_iso_id", table_name="bom_entries")
    op.drop_table("bom_entries")
    op.drop_index("ix_iso_drawings_supersedes_id", table_name="iso_drawings")
    op.drop_index("ix_iso_drawings_line_number", table_name="iso_drawings")
    for col in (
        "is_superseded",
        "supersedes_id",
        "to_equipment",
        "from_equipment",
        "design_temperature",
        "design_pressure",
        "schedule",
        "revision",
        "ocr_attempts",
        "ocr_provider",
        "ocr_confidence",
        "error_message",
    ):
        op.drop_column("iso_drawings", col)
