from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    DateTime,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.shared.infrastructure.database import Base


class Document(Base):
    __tablename__ = "document"
    __table_args__ = (
        UniqueConstraint(
            "resource_id", "version", name="uq_document_resource_version"
        ),
    )

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid4
    )
    resource_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    espace_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    source_event_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("resource_event_inbox.event_id"),
        nullable=False,
        unique=True,
    )
    storage_key: Mapped[str] = mapped_column(String(1024), nullable=False)
    nom: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # Langue détectée du texte : fr, en ou und (indéterminée).
    langue: Mapped[str | None] = mapped_column(String(8), nullable=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    page_count: Mapped[int] = mapped_column(Integer, nullable=False)
    indexed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
