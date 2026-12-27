"""Add chunk.boxes (coordonnées des passages pour le surlignage)."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0004_chunk_boxes"
down_revision = "0003_chunks_worker_state"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "chunk", sa.Column("boxes", postgresql.JSONB(), nullable=True)
    )


def downgrade() -> None:
    op.drop_column("chunk", "boxes")
