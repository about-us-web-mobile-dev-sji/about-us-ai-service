from typing import Protocol


class FileDownloader(Protocol):
    async def download(self, url: str) -> bytes:
        """Télécharge le fichier. Lève une PermanentIndexingError si le lien est refusé,
        expiré ou introuvable ; toute autre erreur est temporaire (nouvel essai)."""
        ...
