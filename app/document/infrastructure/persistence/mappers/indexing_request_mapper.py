from typing import Any
from uuid import UUID

from app.document.domain.entities.indexing_request import IndexingRequest


class IndexingRequestMapper:
    """Représentation stockée : indépendante du JSON du transport HTTP."""

    @staticmethod
    def to_payload(request: IndexingRequest) -> dict[str, Any]:
        return {
            "id": str(request.id),
            "resource_id": str(request.resource_id),
            "espace_id": str(request.espace_id),
            "source_url": request.source_url,
            "document_version": request.document_version,
            "mime_type": request.mime_type,
            "nom": request.nom,
        }

    @staticmethod
    def from_payload(payload: dict[str, Any]) -> IndexingRequest:
        # KeyError si la ligne date de l'ancien format (storage_key) : le worker
        # la marque alors 'failed' avec un message explicite.
        return IndexingRequest(
            id=UUID(payload["id"]),
            resource_id=UUID(payload["resource_id"]),
            espace_id=UUID(payload["espace_id"]),
            source_url=payload["source_url"],
            document_version=payload["document_version"],
            mime_type=payload.get("mime_type"),
            nom=payload.get("nom"),
        )
