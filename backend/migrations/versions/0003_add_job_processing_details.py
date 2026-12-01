"""Add processing details to jobs and a stable order to import validation errors.

Generated from the ORM models (alembic autogenerate), then adjusted by hand:
- the CHECK constraint (Alembic does not compare check constraints) was added;
- the new NOT NULL column gets a temporary default so the migration also works on a table that
  already has rows.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-01
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "import_validation_errors",
        sa.Column("sequence_number", sa.Integer(), server_default="0", nullable=False),
    )
    op.alter_column("import_validation_errors", "sequence_number", server_default=None)
    op.drop_index(
        op.f("ix_import_validation_errors_job_id_row_number"), table_name="import_validation_errors"
    )
    op.create_index(
        "ix_import_validation_errors_job_id_sequence_number",
        "import_validation_errors",
        ["job_id", "sequence_number"],
        unique=False,
    )

    op.add_column("processing_jobs", sa.Column("total_row_count", sa.Integer(), nullable=True))
    op.add_column(
        "processing_jobs",
        sa.Column(
            "validation_errors_truncated",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
    )
    op.add_column(
        "processing_jobs",
        sa.Column(
            "processing_options",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
    )
    op.add_column("processing_jobs", sa.Column("resulting_graph_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        "fk_processing_jobs_resulting_graph_id_graphs",
        "processing_jobs",
        "graphs",
        ["resulting_graph_id"],
        ["graph_id"],
        ondelete="SET NULL",
    )
    op.create_check_constraint(
        op.f("ck_processing_jobs_total_row_count_non_negative"),
        "processing_jobs",
        "total_row_count IS NULL OR total_row_count >= 0",
    )


def downgrade() -> None:
    op.drop_constraint(
        op.f("ck_processing_jobs_total_row_count_non_negative"), "processing_jobs", type_="check"
    )
    op.drop_constraint(
        "fk_processing_jobs_resulting_graph_id_graphs", "processing_jobs", type_="foreignkey"
    )
    op.drop_column("processing_jobs", "resulting_graph_id")
    op.drop_column("processing_jobs", "processing_options")
    op.drop_column("processing_jobs", "validation_errors_truncated")
    op.drop_column("processing_jobs", "total_row_count")
    op.drop_index(
        "ix_import_validation_errors_job_id_sequence_number", table_name="import_validation_errors"
    )
    op.create_index(
        op.f("ix_import_validation_errors_job_id_row_number"),
        "import_validation_errors",
        ["job_id", "row_number"],
        unique=False,
    )
    op.drop_column("import_validation_errors", "sequence_number")
