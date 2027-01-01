from typing import Protocol
from uuid import UUID

from app.document.domain.entities.indexing_status import IndexingStatus


class IndexingStatusReader(Protocol):
    async def statuses(self, resource_ids: tuple[UUID, ...]) -> dict[UUID, IndexingStatus]:
        """État de la dernière demande d'indexation de chaque ressource connue."""
        ...
