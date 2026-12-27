from dataclasses import dataclass
from uuid import UUID

from app.document.domain.entities.box import Box


@dataclass(frozen=True, slots=True)
class Passage:
    """Un morceau de texte indexable, avec sa provenance pour les citations."""

    resource_id: UUID
    espace_id: UUID
    version: int
    page: int
    text: str
    boxes: tuple[Box, ...] = ()  # une boîte par ligne, pour le surlignage
