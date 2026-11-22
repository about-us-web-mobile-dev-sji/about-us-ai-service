from typing import Protocol

from app.document.domain.entities.page_text import PageText


class TextExtractor(Protocol):
    async def extract(self, content: bytes, mime_type: str) -> list[PageText]:
        """Lève une PermanentIndexingError si le type ou le contenu est invalide."""
        ...