from dataclasses import dataclass
from typing import Literal

# pending : reçu, en attente du worker ; processing : téléchargement, OCR,
# découpage et vectorisation en cours ; indexed : disponible pour le chat ;
# failed : échec (voir error) ; deleted : retiré de l'index ; unknown : jamais reçu.
IndexingState = Literal["pending", "processing", "indexed", "failed", "deleted", "unknown"]


@dataclass(frozen=True, slots=True)
class IndexingStatus:
    status: IndexingState
    version: int | None = None
    attempts: int = 0
    error: str | None = None
