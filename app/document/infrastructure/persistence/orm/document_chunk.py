from uuid import UUID, uuid4

from pgvector.sqlalchemy import Vector
from sqlalchemy import JSON, ForeignKey, Integer, Text, UniqueConstraint, Uuid
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.document.domain.ports.embedder import EMBEDDING_DIMENSIONS
from app.shared.infrastructure.database import Base


class DocumentChunk(Base):
    __tablename__ = "chunk"
    __table_args__ = (
        UniqueConstraint("document_id", "position", name="uq_chunk_document_position"),
    )

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid4
    )
    document_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("document.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    page_number: Mapped[int] = mapped_column(Integer, nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    # Zones du passage sur la page, pour le surlignage : liste de
    # [gauche, haut, droite, bas] en proportion de la page (0 à 1). NULL si inconnues.
    boxes: Mapped[list[list[float]] | None] = mapped_column(
        JSON().with_variant(JSONB(), "postgresql")  # JSONB sous PostgreSQL
    )
    # Vecteur du passage pour la recherche sémantique (distance cosinus).
    embedding: Mapped[list[float] | None] = mapped_column(
        Vector(EMBEDDING_DIMENSIONS).with_variant(JSON(), "sqlite")  # sqlite : tests
    )
