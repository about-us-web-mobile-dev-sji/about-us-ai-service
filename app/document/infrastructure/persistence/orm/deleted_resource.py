from datetime import datetime
from uuid import UUID

from sqlalchemy import DateTime, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column

from app.shared.infrastructure.database import Base


class DeletedResource(Base):
    """Trace d'une ressource supprimée : ses passages ne sont plus jamais récupérés,
    même si une indexation en cours les réécrit après la suppression."""

    __tablename__ = "deleted_resource"

    resource_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    deleted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
