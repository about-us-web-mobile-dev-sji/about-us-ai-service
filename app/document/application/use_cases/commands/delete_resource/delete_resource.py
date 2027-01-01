from uuid import UUID

from app.document.domain.repositories.resource_removal import ResourceRemoval
from app.document.domain.repositories.unit_of_work import UnitOfWork


class DeleteResource:
    """Retire une ressource de l'index : plus aucun de ses passages n'entre dans
    le contexte du chat (cahier des charges §9). Idempotent."""

    def __init__(self, removal: ResourceRemoval, unit_of_work: UnitOfWork) -> None:
        self._removal = removal
        self._unit_of_work = unit_of_work

    async def execute(self, resource_id: UUID) -> None:
        try:
            await self._removal.remove(resource_id)
            await self._unit_of_work.commit()
        except Exception:
            await self._unit_of_work.rollback()
            raise
