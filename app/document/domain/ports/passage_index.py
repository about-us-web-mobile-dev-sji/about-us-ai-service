from typing import Protocol

from app.document.domain.entities.indexing_request import IndexingRequest
from app.document.domain.entities.passage import Passage


class PassageIndex(Protocol):
    async def replace(
        self,
        request: IndexingRequest,
        version: int,
        page_count: int,
        passages: list[Passage],
        embeddings: list[list[float]],
    ) -> None:
        """Supprime les passages existants de cette ressource/version puis insère
        les nouveaux, chacun avec son vecteur (embeddings[i] <-> passages[i])."""
        ...