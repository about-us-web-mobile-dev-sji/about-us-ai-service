import re
from uuid import UUID

from app.document.domain.entities.page_text import PageText
from app.document.domain.entities.passage import Passage
from app.document.domain.services.line_boxes import merge_into_lines

CHUNK_SIZE = 1000
CHUNK_OVERLAP = 150


def clean_text(text: str) -> str:
    # 1. Réduit les espaces et tabulations multiples (sans toucher aux \n)
    text = re.sub(r"[ \t]+", " ", text)
    # 2. Supprime les espaces inutiles autour des retours à la ligne
    text = re.sub(r" *\n *", "\n", text)
    # 3. Limite à deux retours à la ligne consécutifs maximum
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _spans(text: str) -> list[tuple[int, int]]:
    """Positions (début, fin) des passages dans un texte déjà nettoyé."""
    spans: list[tuple[int, int]] = []
    start = 0
    while start < len(text):
        end = min(start + CHUNK_SIZE, len(text))
        if end < len(text):
            # Cherche le dernier retour à la ligne ou espace pour ne pas couper un mot
            cut = max(text.rfind("\n", start, end), text.rfind(" ", start, end))
            if cut > start + CHUNK_OVERLAP:
                end = cut
        if text[start:end].strip():
            spans.append((start, end))
        if end == len(text):
            break
        start = end - CHUNK_OVERLAP  # chevauchement
    return spans


def to_passages(
    resource_id: UUID, espace_id: UUID, version: int, pages: list[PageText]
) -> list[Passage]:
    passages: list[Passage] = []
    for page in pages:  # une page vide ne donne aucun passage
        text = clean_text(page.text)
        # Les coordonnées ne sont fiables que si mots et texte correspondent.
        has_boxes = len(page.words) == len(text.split())
        for start, end in _spans(text):
            boxes = ()
            if has_boxes:
                first, last = _word_range(text, start, end)
                boxes = merge_into_lines([w.box for w in page.words[first:last]])
            passages.append(
                Passage(
                    resource_id, espace_id, version, page.page,
                    text[start:end].strip(), boxes,
                )
            )
    return passages


def _word_range(text: str, start: int, end: int) -> tuple[int, int]:
    """Indices (premier mot, fin exclue) des mots couverts par text[start:end]."""
    first = len(text[:start].split())
    # Un passage peut commencer au milieu d'un mot : ce mot en fait partie.
    if start > 0 and not text[start - 1].isspace() and not text[start].isspace():
        first -= 1
    return first, len(text[:end].split())
