from typing import Protocol
from uuid import UUID

from app.chat.domain.entities.chat_reference import ChatReference


class ChatContextRetriever(Protocol):
    async def retrieve(
        self,
        query: str,
        *,
        allowed_espace_ids: tuple[UUID, ...],
        espace_id: UUID | None = None,
        resource_ids: tuple[UUID, ...] = (),
        limit: int = 5,
    ) -> tuple[ChatReference, ...]:
        """Retrieve relevant document passages for a chat query."""
        ...
