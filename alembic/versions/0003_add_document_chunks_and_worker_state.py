"""Add document chunks and resource worker retry state."""

from alembic import op
import sqlalchemy as sa

revision = "0003_chunks_worker_state"
down_revision = "0002_inbox_jsonb_status_index"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "resource_event_inbox",
        sa.Column("attempt_count", sa.Integer(), server_default="0", nullable=False),
    )
    op.add_column(
        "resource_event_inbox",
        sa.Column(
            "available_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.add_column(
        "resource_event_inbox",
        sa.Column("processing_started_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "resource_event_inbox",
        sa.Column("last_error", sa.String(length=4000), nullable=True),
    )
    op.create_index(
        "ix_resource_event_inbox_status_available",
        "resource_event_inbox",
        ["processing_status", "available_at"],
    )

    op.create_table(
        "document",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("resource_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("espace_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("source_event_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("storage_key", sa.String(length=1024), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("page_count", sa.Integer(), nullable=False),
        sa.Column(
            "indexed_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["source_event_id"], ["resource_event_inbox.event_id"]
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "resource_id", "version", name="uq_document_resource_version"
        ),
        sa.UniqueConstraint("source_event_id"),
    )
    op.create_table(
        "chunk",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("document_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("page_number", sa.Integer(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(
            ["document_id"], ["document.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "document_id", "position", name="uq_chunk_document_position"
        ),
    )
    op.create_index("ix_chunk_document_id", "chunk", ["document_id"])


def downgrade() -> None:
    op.drop_index("ix_chunk_document_id", table_name="chunk")
    op.drop_table("chunk")
    op.drop_table("document")
    op.drop_index(
        "ix_resource_event_inbox_status_available",
        table_name="resource_event_inbox",
    )
    op.drop_column("resource_event_inbox", "last_error")
    op.drop_column("resource_event_inbox", "processing_started_at")
    op.drop_column("resource_event_inbox", "available_at")
    op.drop_column("resource_event_inbox", "attempt_count")
