from typing import Protocol


class OcrEngine(Protocol):
    async def read_text(self, content: bytes, mime_type: str) -> str:
        """Transcrit le texte d'une image ou d'un PDF d'une seule page.

        Renvoie une chaîne vide si le document ne contient aucun texte. Lève une
        PermanentIndexingError si le contenu est refusé (réessayer serait inutile).
        """
        ...
