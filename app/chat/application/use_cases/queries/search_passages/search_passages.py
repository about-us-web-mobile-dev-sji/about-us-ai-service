from uuid import UUID

from app.chat.domain.entities.chat_reference import ChatReference
from app.chat.domain.ports.chat_context import ChatContextRetriever


class SearchPassages:
    """Recherche directe dans le corpus, indépendante du chat (cahier des charges §4.4) :
    même recherche hybride et même filtre d'accès que le contexte du chat."""

    def __init__(self, retriever: ChatContextRetriever) -> None:
        self._retriever = retriever

    async def execute(
        self,
        query: str,
        *,
        allowed_espace_ids: tuple[UUID, ...],
        espace_id: UUID | None = None,
        limit: int = 10,
    ) -> tuple[ChatReference, ...]:
        if not query.strip():
            return ()
        return await self._retriever.retrieve(
            query.strip(),
            allowed_espace_ids=allowed_espace_ids,
            espace_id=espace_id,
            limit=limit,
        )
