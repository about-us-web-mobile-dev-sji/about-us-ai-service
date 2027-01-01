"""Ajoute deleted_resource : une ressource supprimée côté NestJS ne doit plus être récupérée."""

from alembic import op

revision = "0007_add_deleted_resource"
down_revision = "0006_add_document_name"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE deleted_resource (
            resource_id UUID PRIMARY KEY,
            deleted_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE deleted_resource")
