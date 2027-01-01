"""Index plein texte sur chunk.text pour la recherche hybride (lexicale + vectorielle)."""

from alembic import op

revision = "0008_chunk_fulltext_index"
down_revision = "0007_add_deleted_resource"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Expression identique à celle des requêtes : to_tsvector('french', text).
    op.execute(
        "CREATE INDEX ix_chunk_text_fts ON chunk "
        "USING gin (to_tsvector('french'::regconfig, text))"
    )


def downgrade() -> None:
    op.execute("DROP INDEX ix_chunk_text_fts")
