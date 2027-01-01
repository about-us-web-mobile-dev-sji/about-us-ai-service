from uuid import UUID

from sqlalchemy import String, func, literal_column, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.document.domain.entities.indexing_status import IndexingStatus
from app.document.domain.repositories.indexing_status_reader import IndexingStatusReader
from app.document.infrastructure.persistence.orm.deleted_resource import DeletedResource
from app.document.infrastructure.persistence.orm.resource_event_inbox import (
    ResourceEventInbox,
)

ERROR_LENGTH = 300
_STATES = {
    "pending": "pending",
    "processing": "processing",
    "processed": "indexed",
    "failed": "failed",
}


class SqlAlchemyIndexingStatusReader(IndexingStatusReader):
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def statuses(self, resource_ids: tuple[UUID, ...]) -> dict[UUID, IndexingStatus]:
        keys = [str(resource_id) for resource_id in resource_ids]
        resource_key = ResourceEventInbox.payload["resource_id"].astext
        rows = (
            await self._session.execute(
                select(
                    resource_key.label("resource_id"),
                    ResourceEventInbox.payload["document_version"].astext.label("version"),
                    ResourceEventInbox.processing_status,
                    ResourceEventInbox.attempt_count,
                    ResourceEventInbox.last_error,
                )
                .where(resource_key.in_(keys))
                # La plus récente en dernier : elle écrase les précédentes ci-dessous.
                .order_by(ResourceEventInbox.received_at)
            )
        ).all()

        statuses: dict[UUID, IndexingStatus] = {}
        for row in rows:
            statuses[UUID(row.resource_id)] = IndexingStatus(
                status=_STATES.get(row.processing_status, "failed"),
                version=int(row.version) if row.version and row.version.isdigit() else None,
                attempts=row.attempt_count,
                error=(row.last_error or None) and row.last_error[:ERROR_LENGTH],
            )

        deleted = (
            await self._session.execute(
                select(DeletedResource.resource_id).where(
                    DeletedResource.resource_id.in_(resource_ids)
                )
            )
        ).scalars()
        for resource_id in deleted:
            statuses[resource_id] = IndexingStatus(status="deleted")
        return statuses


async def indexing_counts(session: AsyncSession) -> dict[str, int]:
    """Nombre de ressources par état de leur dernière demande ; les supprimées à part."""
    # Expression littérale : DISTINCT ON exige la même expression que l'ORDER BY,
    # sans paramètre lié qui pourrait être numéroté deux fois.
    resource_key = literal_column("resource_event_inbox.payload ->> 'resource_id'")
    latest = (
        select(resource_key.label("resource_id"), ResourceEventInbox.processing_status)
        .distinct(resource_key)
        .order_by(resource_key, ResourceEventInbox.received_at.desc())
        .subquery()
    )
    deleted_ids = select(DeletedResource.resource_id.cast(String))
    rows = (
        await session.execute(
            select(latest.c.processing_status, func.count())
            .where(latest.c.resource_id.not_in(deleted_ids))
            .group_by(latest.c.processing_status)
        )
    ).all()
    counts = {state: 0 for state in ("pending", "processing", "indexed", "failed")}
    for status, count in rows:
        counts[_STATES.get(status, "failed")] += count
    counts["deleted"] = (
        await session.execute(select(func.count()).select_from(DeletedResource))
    ).scalar_one()
    return counts
