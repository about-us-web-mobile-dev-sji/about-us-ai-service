from typing import Protocol
from uuid import UUID


class ResourceRemoval(Protocol):
    async def remove(self, resource_id: UUID) -> None:
        """Marque la ressource supprimée, annule ses indexations en attente et
        efface ses documents et passages."""
        ...
