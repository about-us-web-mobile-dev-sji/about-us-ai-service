from dataclasses import dataclass
from uuid import UUID


@dataclass(frozen=True, slots=True)
class RegisterIndexingRequestInput:
    resource_id: UUID
    espace_id: UUID
    source_url: str
    document_version: int = 1
    mime_type: str | None = None
    nom: str | None = None
