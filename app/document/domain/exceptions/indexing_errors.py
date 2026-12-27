class PermanentIndexingError(Exception):
    """Erreur qui se reproduira à l'identique : inutile de réessayer."""


class UnsupportedFileType(PermanentIndexingError):
    """Le type de fichier n'est pas pris en charge."""


class NoTextExtracted(PermanentIndexingError):
    """Aucun texte natif exploitable n'a été extrait du document."""


class InvalidSourceUrl(PermanentIndexingError):
    """Le lien du document n'est pas autorisé (hôte, protocole ou chemin)."""

