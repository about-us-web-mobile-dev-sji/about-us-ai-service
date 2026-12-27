from dataclasses import dataclass
from urllib.parse import urlsplit
from uuid import UUID, uuid5

# Espace de noms fixe : le même (resource_id, version) donne toujours le même id.
_REQUEST_NAMESPACE = UUID("6f1c5b0e-2a7d-4c58-9d0e-3b8f4a1c7e92")


@dataclass(frozen=True, slots=True)
class IndexingRequest:
    """Demande d'indexation d'un document, avec le lien pour le télécharger."""

    id: UUID
    resource_id: UUID
    espace_id: UUID
    source_url: str  
    document_version: int = 1 
    mime_type: str | None = None
    nom: str | None = None

    @classmethod
    def create(
        cls,
        resource_id: UUID,
        espace_id: UUID,
        source_url: str,
        document_version: int = 1,
        mime_type: str | None = None,
        nom: str | None = None,
    ) -> "IndexingRequest":
        """L'id est déterministe : renvoyer le même document est un doublon."""
        request_id = uuid5(_REQUEST_NAMESPACE, f"{resource_id}:{document_version}")
        return cls(
            request_id,
            resource_id,
            espace_id,
            source_url,
            document_version,
            mime_type,
            nom,
        )

    @property
    def source_location(self) -> str:
        """Le lien sans paramètres ni fragment, donc sans jeton : conservable en base."""
        parts = urlsplit(self.source_url)
        return f"{parts.scheme}://{parts.netloc}{parts.path}"[:1024]
