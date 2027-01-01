from dataclasses import dataclass
from typing import Protocol

from app.document.domain.entities.box import Box


@dataclass(frozen=True, slots=True)
class OcrLine:
    """Une ligne lue par l'OCR et sa zone sur la page (None si inconnue)."""

    text: str
    box: Box | None = None


class OcrEngine(Protocol):
    async def read_text(self, content: bytes, mime_type: str) -> str:
        """Transcrit le texte d'une image ou d'un PDF d'une seule page.

        Renvoie une chaîne vide si le document ne contient aucun texte. Lève une
        PermanentIndexingError si le contenu est refusé (réessayer serait inutile).
        """
        ...


class LineOcrEngine(OcrEngine, Protocol):
    async def read_lines(self, content: bytes, mime_type: str) -> list[OcrLine]:
        """Comme read_text, mais ligne par ligne avec la zone de chaque ligne, pour
        surligner les citations sur les pages scannées (cahier des charges §4.1)."""
        ...
