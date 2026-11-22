from typing import Protocol
from uuid import UUID

from app.document.domain.entities.indexing_request import IndexingRequest
from app.document.domain.enums.indexing_request_registration import (
    IndexingRequestRegistration,
)


class IndexingRequestRepository(Protocol):
    async def register(
        self, request: IndexingRequest
    ) -> IndexingRequestRegistration:
        """Enregistre la demande (sans commit) et indique si elle est nouvelle, déjà
        reçue (même ressource et version), ou en conflit (autre espace)."""
        ...

    async def claim_next_pending(self) -> IndexingRequest | None:
        """Prend la plus ancienne demande 'pending' et la passe à 'processing' (sans commit)."""
        ...

    async def mark_processed(self, request_id: UUID) -> None: ...

    async def mark_failed(
        self, request_id: UUID, error: str, *, retry: bool = True
    ) -> None:
        """retry=False : erreur définitive, la demande passe directement à 'failed'."""
        ...
