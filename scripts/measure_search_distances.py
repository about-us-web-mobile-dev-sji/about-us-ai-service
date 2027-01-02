"""Mesure les distances cosinus de la recherche vectorielle pour régler
APP_SEARCH_MAX_DISTANCE. Lecture seule : aucune écriture en base.

Utilise le .env du service (APP_DATABASE_URL ou APP_DB_*, APP_GEMINI_API_KEY) :

    python -m scripts.measure_search_distances \\
        --relevant "Quelles sont les dates des examens ?" "Règlement intérieur absences" \\
        [--off-topic "pokemon" ...]

Pour chaque requête, affiche la distance du passage le plus proche (sur toute la base)
et les 3 premiers fichiers, puis propose un seuil : juste sous la plus petite distance
atteinte par une requête hors sujet, à condition que les requêtes pertinentes passent.
"""

import argparse
import asyncio

from sqlalchemy import select
from sqlalchemy.ext.asyncio import create_async_engine

from app.document.infrastructure.embedding.gemini_embedder import GeminiEmbedder
from app.document.infrastructure.persistence.orm.document import Document
from app.document.infrastructure.persistence.orm.document_chunk import DocumentChunk
from app.shared.infrastructure.settings import get_settings

OFF_TOPIC = [
    "pokemon",
    "recette de la pâte à crêpes",
    "résultats de la Ligue des champions",
    "comment réparer une moto",
    "meilleurs films de science-fiction",
    "prix du bitcoin",
    "minecraft",
    "horoscope du jour",
]
MARGIN = 0.02


async def nearest(connection, embedding, top: int):
    distance = DocumentChunk.embedding.cosine_distance(embedding).label("distance")
    statement = (
        select(distance, Document.nom, DocumentChunk.page_number)
        .join(Document, Document.id == DocumentChunk.document_id)
        .where(DocumentChunk.embedding.is_not(None))
        .order_by(distance)
        .limit(top)
    )
    return (await connection.execute(statement)).all()


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--relevant", nargs="+", required=True)
    parser.add_argument("--off-topic", nargs="*", default=OFF_TOPIC)
    parser.add_argument("--top", type=int, default=3)
    args = parser.parse_args()

    settings = get_settings()
    if settings.gemini_api_key is None:
        raise SystemExit("APP_GEMINI_API_KEY manquante")
    embedder = GeminiEmbedder(settings.gemini_api_key.get_secret_value(), settings.embedding_model)
    engine = create_async_engine(settings.sqlalchemy_database_url)
    results: dict[str, list[tuple[str, float]]] = {"pertinente": [], "hors sujet": []}
    try:
        async with engine.connect() as connection:
            for kind, queries in (("pertinente", args.relevant), ("hors sujet", args.off_topic)):
                for query in queries:
                    rows = await nearest(connection, await embedder.embed_query(query), args.top)
                    if not rows:
                        raise SystemExit("Aucun passage indexé en base")
                    results[kind].append((query, rows[0].distance))
                    files = ", ".join(f"{row.nom or '?'} p.{row.page_number} ({row.distance:.3f})" for row in rows)
                    print(f"[{kind:10}] {rows[0].distance:.3f}  {query!r:45}  {files}")
    finally:
        await embedder.aclose()
        await engine.dispose()

    worst_relevant = max(distance for _, distance in results["pertinente"])
    noise_floor = min(distance for _, distance in results["hors sujet"])
    print(f"\nPertinentes : plus grande distance du meilleur passage = {worst_relevant:.3f}")
    print(f"Hors sujet  : plus petite distance du meilleur passage = {noise_floor:.3f}")
    if worst_relevant < noise_floor:
        suggested = max(worst_relevant + MARGIN, (worst_relevant + noise_floor) / 2)
        print(f"Seuil proposé : APP_SEARCH_MAX_DISTANCE={min(suggested, noise_floor - 0.005):.2f}")
    else:
        print(
            "Les deux groupes se chevauchent : aucun seuil ne sépare tout. "
            "La recherche plein texte reste la seule défense pour ces requêtes."
        )


if __name__ == "__main__":
    asyncio.run(main())
