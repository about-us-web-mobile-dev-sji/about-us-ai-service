from uuid import UUID

from app.document.domain.entities.indexing_status import IndexingStatus
from app.document.domain.repositories.indexing_status_reader import IndexingStatusReader

UNKNOWN = IndexingStatus(status="unknown")


class GetIndexingStatuses:
    """État de traitement des documents (cahier des charges §3.1), une entrée par ressource demandée."""

    def __init__(self, reader: IndexingStatusReader) -> None:
        self._reader = reader

    async def execute(self, resource_ids: tuple[UUID, ...]) -> dict[UUID, IndexingStatus]:
        if not resource_ids:
            return {}
        found = await self._reader.statuses(resource_ids)
        return {resource_id: found.get(resource_id, UNKNOWN) for resource_id in resource_ids}
