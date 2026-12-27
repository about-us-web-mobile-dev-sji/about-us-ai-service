from dataclasses import dataclass
from uuid import UUID


@dataclass(frozen=True, slots=True)
class ChatReference:
    resource_id: UUID
    espace_id: UUID
    version: int
    page: int
    text: str
    boxes: tuple[list[float], ...] = ()
    nom: str | None = None
