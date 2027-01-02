"""Ajoute document.langue : langue détectée du document (fr, en ou und)."""

from alembic import op

revision = "0009_add_document_language"
down_revision = "0008_chunk_fulltext_index"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE document ADD COLUMN langue VARCHAR(8)")


def downgrade() -> None:
    op.execute("ALTER TABLE document DROP COLUMN langue")
