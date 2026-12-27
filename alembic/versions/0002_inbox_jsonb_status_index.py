"""Inbox : payload JSONB, contrainte sur le statut, index de lecture du worker."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0002_inbox_jsonb_status_index"
down_revision = "0001_resource_event_inbox"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column(
        "resource_event_inbox",
        "payload",
        existing_type=sa.JSON(),
        type_=postgresql.JSONB(),
        postgresql_using="payload::jsonb",
        existing_nullable=False,
    )
    op.create_check_constraint(
        "ck_resource_event_inbox_status",
        "resource_event_inbox",
        "processing_status IN ('pending', 'processing', 'processed', 'failed')",
    )
    op.create_index(
        "ix_resource_event_inbox_status_received",
        "resource_event_inbox",
        ["processing_status", "received_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_resource_event_inbox_status_received", "resource_event_inbox")
    op.drop_constraint("ck_resource_event_inbox_status", "resource_event_inbox")
    op.alter_column(
        "resource_event_inbox",
        "payload",
        existing_type=postgresql.JSONB(),
        type_=sa.JSON(),
        postgresql_using="payload::json",
        existing_nullable=False,
    )
