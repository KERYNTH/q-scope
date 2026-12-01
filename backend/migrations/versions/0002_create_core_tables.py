"""Create core tables and make audit_logs append-only.

Generated from the ORM models (alembic autogenerate) and then extended by hand with the
audit_logs triggers, which Alembic cannot generate. See docs/data_model.md and ADR-0008.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-01
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column(
            "user_id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False
        ),
        sa.Column("email", postgresql.CITEXT(), nullable=False),
        sa.Column("password_hash", sa.Text(), nullable=False),
        sa.Column("role", sa.Text(), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "role IN ('admin', 'researcher', 'viewer')", name=op.f("ck_users_role_allowed_values")
        ),
        sa.PrimaryKeyConstraint("user_id", name=op.f("pk_users")),
        sa.UniqueConstraint("email", name="uq_users_email"),
    )
    op.create_table(
        "audit_logs",
        sa.Column(
            "audit_log_id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False
        ),
        sa.Column("actor_user_id", sa.Uuid(), nullable=True),
        sa.Column("action", sa.Text(), nullable=False),
        sa.Column("resource_type", sa.Text(), nullable=True),
        sa.Column("resource_id", sa.Text(), nullable=True),
        sa.Column("outcome", sa.Text(), nullable=False),
        sa.Column("ip_address", postgresql.INET(), nullable=True),
        sa.Column("details", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "outcome IN ('success', 'denied', 'failure')",
            name=op.f("ck_audit_logs_outcome_allowed_values"),
        ),
        sa.ForeignKeyConstraint(
            ["actor_user_id"], ["users.user_id"], name="fk_audit_logs_actor_user_id_users"
        ),
        sa.PrimaryKeyConstraint("audit_log_id", name=op.f("pk_audit_logs")),
    )
    op.create_index(
        "ix_audit_logs_action_outcome_created_at",
        "audit_logs",
        ["action", "outcome", "created_at"],
        unique=False,
    )
    op.create_index(
        "ix_audit_logs_actor_user_id_created_at",
        "audit_logs",
        ["actor_user_id", "created_at"],
        unique=False,
    )
    op.create_table(
        "datasets",
        sa.Column(
            "dataset_id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False
        ),
        sa.Column("owner_user_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("status", sa.Text(), server_default="created", nullable=False),
        sa.Column("source_file_sha256", sa.Text(), nullable=True),
        sa.Column("source_file_storage_key", sa.Text(), nullable=True),
        sa.Column("original_file_name", sa.Text(), nullable=True),
        sa.Column("column_mapping", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "source_file_sha256 IS NULL OR source_file_sha256 ~ '^[0-9a-f]{64}$'",
            name=op.f("ck_datasets_source_file_sha256_format"),
        ),
        sa.CheckConstraint(
            "status IN ('created', 'uploaded', 'processing', 'ready', 'failed')",
            name=op.f("ck_datasets_status_allowed_values"),
        ),
        sa.CheckConstraint("version_number >= 1", name=op.f("ck_datasets_version_number_positive")),
        sa.ForeignKeyConstraint(
            ["owner_user_id"], ["users.user_id"], name="fk_datasets_owner_user_id_users"
        ),
        sa.PrimaryKeyConstraint("dataset_id", name=op.f("pk_datasets")),
        sa.UniqueConstraint(
            "owner_user_id",
            "name",
            "version_number",
            name="uq_datasets_owner_user_id_name_version_number",
        ),
    )
    op.create_index("ix_datasets_owner_user_id", "datasets", ["owner_user_id"], unique=False)
    op.create_table(
        "accounts",
        sa.Column(
            "account_id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False
        ),
        sa.Column("dataset_id", sa.Uuid(), nullable=False),
        sa.Column("external_account_id", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["dataset_id"],
            ["datasets.dataset_id"],
            name="fk_accounts_dataset_id_datasets",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("account_id", name=op.f("pk_accounts")),
        sa.UniqueConstraint("dataset_id", "account_id", name="uq_accounts_dataset_id_account_id"),
        sa.UniqueConstraint(
            "dataset_id", "external_account_id", name="uq_accounts_dataset_id_external_account_id"
        ),
    )
    op.create_table(
        "processing_jobs",
        sa.Column("job_id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("dataset_id", sa.Uuid(), nullable=False),
        sa.Column("requested_by_user_id", sa.Uuid(), nullable=False),
        sa.Column("job_type", sa.Text(), server_default="import_and_build_graph", nullable=False),
        sa.Column("status", sa.Text(), server_default="queued", nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("failure_message", sa.Text(), nullable=True),
        sa.Column("accepted_transaction_count", sa.Integer(), nullable=True),
        sa.Column("rejected_row_count", sa.Integer(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "job_type IN ('import_and_build_graph')",
            name=op.f("ck_processing_jobs_job_type_allowed_values"),
        ),
        sa.CheckConstraint(
            "status IN ('queued', 'running', 'succeeded', 'failed')",
            name=op.f("ck_processing_jobs_status_allowed_values"),
        ),
        sa.CheckConstraint(
            "accepted_transaction_count IS NULL OR accepted_transaction_count >= 0",
            name=op.f("ck_processing_jobs_accepted_transaction_count_non_negative"),
        ),
        sa.CheckConstraint(
            "rejected_row_count IS NULL OR rejected_row_count >= 0",
            name=op.f("ck_processing_jobs_rejected_row_count_non_negative"),
        ),
        sa.ForeignKeyConstraint(
            ["dataset_id"],
            ["datasets.dataset_id"],
            name="fk_processing_jobs_dataset_id_datasets",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["requested_by_user_id"],
            ["users.user_id"],
            name="fk_processing_jobs_requested_by_user_id_users",
        ),
        sa.PrimaryKeyConstraint("job_id", name=op.f("pk_processing_jobs")),
    )
    op.create_index(
        "ix_processing_jobs_status_created_at",
        "processing_jobs",
        ["status", "created_at"],
        unique=False,
    )
    op.create_index(
        "uq_processing_jobs_dataset_id_active",
        "processing_jobs",
        ["dataset_id"],
        unique=True,
        postgresql_where=sa.text("status IN ('queued', 'running')"),
    )
    op.create_table(
        "graphs",
        sa.Column(
            "graph_id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False
        ),
        sa.Column("dataset_id", sa.Uuid(), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("construction_config", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("node_count", sa.Integer(), nullable=False),
        sa.Column("edge_count", sa.Integer(), nullable=False),
        sa.Column("built_by_job_id", sa.Uuid(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("edge_count >= 0", name=op.f("ck_graphs_edge_count_non_negative")),
        sa.CheckConstraint("node_count >= 0", name=op.f("ck_graphs_node_count_non_negative")),
        sa.CheckConstraint("version_number >= 1", name=op.f("ck_graphs_version_number_positive")),
        sa.ForeignKeyConstraint(
            ["built_by_job_id"],
            ["processing_jobs.job_id"],
            name="fk_graphs_built_by_job_id_processing_jobs",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["dataset_id"],
            ["datasets.dataset_id"],
            name="fk_graphs_dataset_id_datasets",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("graph_id", name=op.f("pk_graphs")),
        sa.UniqueConstraint(
            "dataset_id", "version_number", name="uq_graphs_dataset_id_version_number"
        ),
    )
    op.create_table(
        "import_validation_errors",
        sa.Column(
            "error_id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False
        ),
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("row_number", sa.Integer(), nullable=False),
        sa.Column("field_name", sa.Text(), nullable=False),
        sa.Column("error_code", sa.Text(), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("offending_value", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "error_code IN ('MISSING_COLUMN', 'MISSING_VALUE', 'INVALID_DECIMAL', 'NEGATIVE_AMOUNT', 'INVALID_TIMESTAMP', 'INVALID_CURRENCY', 'DUPLICATE_TRANSACTION_ID', 'SELF_TRANSFER')",
            name=op.f("ck_import_validation_errors_error_code_allowed_values"),
        ),
        sa.CheckConstraint(
            "offending_value IS NULL OR char_length(offending_value) <= 200",
            name=op.f("ck_import_validation_errors_offending_value_length"),
        ),
        sa.CheckConstraint(
            "row_number >= 0", name=op.f("ck_import_validation_errors_row_number_non_negative")
        ),
        sa.ForeignKeyConstraint(
            ["job_id"],
            ["processing_jobs.job_id"],
            name="fk_import_validation_errors_job_id_processing_jobs",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("error_id", name=op.f("pk_import_validation_errors")),
    )
    op.create_index(
        "ix_import_validation_errors_job_id_row_number",
        "import_validation_errors",
        ["job_id", "row_number"],
        unique=False,
    )
    op.create_table(
        "transactions",
        sa.Column(
            "transaction_id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False
        ),
        sa.Column("dataset_id", sa.Uuid(), nullable=False),
        sa.Column("source_transaction_id", sa.Text(), nullable=False),
        sa.Column("source_account_id", sa.Uuid(), nullable=False),
        sa.Column("destination_account_id", sa.Uuid(), nullable=False),
        sa.Column("amount", sa.Numeric(precision=20, scale=4), nullable=False),
        sa.Column("currency", sa.Text(), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("original_timestamp_text", sa.Text(), nullable=False),
        sa.Column("transaction_type", sa.Text(), nullable=True),
        sa.Column("extra_attributes", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("currency ~ '^[A-Z]{3}$'", name=op.f("ck_transactions_currency_format")),
        sa.CheckConstraint("amount >= 0", name=op.f("ck_transactions_amount_non_negative")),
        sa.ForeignKeyConstraint(
            ["dataset_id", "destination_account_id"],
            ["accounts.dataset_id", "accounts.account_id"],
            name="fk_transactions_dataset_id_destination_account_id_accounts",
        ),
        sa.ForeignKeyConstraint(
            ["dataset_id", "source_account_id"],
            ["accounts.dataset_id", "accounts.account_id"],
            name="fk_transactions_dataset_id_source_account_id_accounts",
        ),
        sa.ForeignKeyConstraint(
            ["dataset_id"],
            ["datasets.dataset_id"],
            name="fk_transactions_dataset_id_datasets",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("transaction_id", name=op.f("pk_transactions")),
        sa.UniqueConstraint(
            "dataset_id",
            "source_transaction_id",
            name="uq_transactions_dataset_id_source_transaction_id",
        ),
    )
    op.create_index(
        "ix_transactions_dataset_id_destination_account_id",
        "transactions",
        ["dataset_id", "destination_account_id"],
        unique=False,
    )
    op.create_index(
        "ix_transactions_dataset_id_occurred_at",
        "transactions",
        ["dataset_id", "occurred_at"],
        unique=False,
    )
    op.create_index(
        "ix_transactions_dataset_id_source_account_id",
        "transactions",
        ["dataset_id", "source_account_id"],
        unique=False,
    )

    # audit_logs is append-only: reject UPDATE, DELETE and TRUNCATE for every database user.
    op.execute(
        """
        CREATE FUNCTION audit_logs_reject_modification() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'audit_logs is append-only: % is not allowed', TG_OP
                USING ERRCODE = 'restrict_violation';
        END;
        $$
        """
    )
    op.execute(
        """
        CREATE TRIGGER audit_logs_block_update_delete
        BEFORE UPDATE OR DELETE ON audit_logs
        FOR EACH ROW EXECUTE FUNCTION audit_logs_reject_modification()
        """
    )
    op.execute(
        """
        CREATE TRIGGER audit_logs_block_truncate
        BEFORE TRUNCATE ON audit_logs
        FOR EACH STATEMENT EXECUTE FUNCTION audit_logs_reject_modification()
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER audit_logs_block_truncate ON audit_logs")
    op.execute("DROP TRIGGER audit_logs_block_update_delete ON audit_logs")
    op.execute("DROP FUNCTION audit_logs_reject_modification()")
    op.drop_index("ix_transactions_dataset_id_source_account_id", table_name="transactions")
    op.drop_index("ix_transactions_dataset_id_occurred_at", table_name="transactions")
    op.drop_index("ix_transactions_dataset_id_destination_account_id", table_name="transactions")
    op.drop_table("transactions")
    op.drop_index(
        "ix_import_validation_errors_job_id_row_number", table_name="import_validation_errors"
    )
    op.drop_table("import_validation_errors")
    op.drop_table("graphs")
    op.drop_index(
        "uq_processing_jobs_dataset_id_active",
        table_name="processing_jobs",
        postgresql_where=sa.text("status IN ('queued', 'running')"),
    )
    op.drop_index("ix_processing_jobs_status_created_at", table_name="processing_jobs")
    op.drop_table("processing_jobs")
    op.drop_table("accounts")
    op.drop_index("ix_datasets_owner_user_id", table_name="datasets")
    op.drop_table("datasets")
    op.drop_index("ix_audit_logs_actor_user_id_created_at", table_name="audit_logs")
    op.drop_index("ix_audit_logs_action_outcome_created_at", table_name="audit_logs")
    op.drop_table("audit_logs")
    op.drop_table("users")
