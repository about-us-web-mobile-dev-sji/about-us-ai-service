"""Add chunk.embedding (pgvector) et son index de recherche."""

from alembic import op

revision = "0005_chunk_embedding"
down_revision = "0004_chunk_boxes"
branch_labels = None
depends_on = None

# 1536 = dimensions de text-embedding-3-small. Une migration reste figée :
# si le modèle change de dimension, on écrit une nouvelle migration.


def upgrade() -> None:
    # Sur Supabase, l'extension "vector" est disponible ; ailleurs, installer pgvector.
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.execute("ALTER TABLE chunk ADD COLUMN embedding vector(1536)")
    op.execute(
        "CREATE INDEX ix_chunk_embedding_hnsw ON chunk "
        "USING hnsw (embedding vector_cosine_ops)"
    )


def downgrade() -> None:
    op.execute("DROP INDEX ix_chunk_embedding_hnsw")
    op.execute("ALTER TABLE chunk DROP COLUMN embedding")
