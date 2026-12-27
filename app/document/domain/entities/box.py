from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Box:
    """Rectangle en proportion de la page (0 à 1), origine en haut à gauche.

    Exprimé en proportion, il se dessine sur n'importe quelle taille d'affichage :
    x = left * largeur_affichée, y = top * hauteur_affichée.
    """

    left: float
    top: float
    right: float
    bottom: float

    def union(self, other: "Box") -> "Box":
        return Box(
            min(self.left, other.left),
            min(self.top, other.top),
            max(self.right, other.right),
            max(self.bottom, other.bottom),
        )
