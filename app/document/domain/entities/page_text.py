from dataclasses import dataclass

from app.document.domain.entities.box import Box


@dataclass(frozen=True, slots=True)
class Word:
    text: str
    box: Box


@dataclass(frozen=True, slots=True)
class PageText:
    """Texte extrait d'une page du document."""

    page: int
    text: str
    words: tuple[Word, ...] = ()
