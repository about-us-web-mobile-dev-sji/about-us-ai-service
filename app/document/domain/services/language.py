"""Détection de la langue d'un texte (cahier des charges §5.2, prétraitement).

Sans dépendance : on compte les mots-outils les plus fréquents de chaque langue
prise en charge. Suffit pour distinguer le français de l'anglais sur un document
entier ; « und » (indéterminée) quand le texte est trop court ou ambigu.
"""

import re
import unicodedata

STOPWORDS: dict[str, frozenset[str]] = {
    "fr": frozenset(
        "le la les un une des du de et est en que qui dans pour pas sur au aux avec "
        "ce cette ces il elle ils elles nous vous sont par plus ou mais son sa ses".split()
    ),
    "en": frozenset(
        "the a an and is are of to in that it for on with as was were be by this "
        "from at or not have has which but they their you we".split()
    ),
}
MIN_HITS = 5
UNDETERMINED = "und"


def detect_language(text: str) -> str:
    words = re.findall(r"[a-zà-ÿ']+", unicodedata.normalize("NFC", text.casefold()))
    scores = {lang: sum(1 for word in words if word in stops) for lang, stops in STOPWORDS.items()}
    best, best_score = max(scores.items(), key=lambda item: item[1])
    others = [score for lang, score in scores.items() if lang != best]
    if best_score < MIN_HITS or any(score * 1.5 > best_score for score in others):
        return UNDETERMINED
    return best
