"""Ajoute document.nom pour conserver le nom du fichier importé dans les références."""

from alembic import op

revision = "0006_add_document_name"
down_revision = "0005_chunk_embedding"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE document ADD COLUMN nom VARCHAR(255)")


def downgrade() -> None:
    op.execute("ALTER TABLE document DROP COLUMN nom")
