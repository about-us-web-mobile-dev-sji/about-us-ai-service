from uuid import UUID

from sqlalchemy import delete, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.document.domain.repositories.resource_removal import ResourceRemoval
from app.document.infrastructure.persistence.orm.deleted_resource import (
    DeletedResource,
)
from app.document.infrastructure.persistence.orm.document import Document
from app.document.infrastructure.persistence.orm.resource_event_inbox import (
    ResourceEventInbox,
)

DELETED_ERROR = "Resource deleted before indexing"


class SqlAlchemyResourceRemoval(ResourceRemoval):
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def remove(self, resource_id: UUID) -> None:
        await self._session.execute(
            insert(DeletedResource)
            .values(resource_id=resource_id)
            .on_conflict_do_nothing(index_elements=[DeletedResource.resource_id])
        )
        await self._session.execute(
            update(ResourceEventInbox)
            .where(
                ResourceEventInbox.payload["resource_id"].astext == str(resource_id),
                ResourceEventInbox.processing_status == "pending",
            )
            .values(processing_status="failed", last_error=DELETED_ERROR)
        )
        # Les passages (chunk) suivent par ON DELETE CASCADE.
        await self._session.execute(
            delete(Document).where(Document.resource_id == resource_id)
        )
