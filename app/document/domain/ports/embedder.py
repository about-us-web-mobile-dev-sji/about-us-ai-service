from typing import Protocol

# Doit correspondre à la colonne chunk.embedding (migration 0005_chunk_embedding).
# Le modèle Gemini est réduit à 1536 dimensions (outputDimensionality). Changer cette
# valeur demande une nouvelle migration et la réindexation des documents.
EMBEDDING_DIMENSIONS = 1536


class Embedder(Protocol):
    async def embed(self, texts: list[str]) -> list[list[float]]:
        """Un vecteur de EMBEDDING_DIMENSIONS nombres par texte, dans le même ordre."""
        ...

    async def embed_query(self, text: str) -> list[float]:
        """Vectorise une question avec le type de tâche RETRIEVAL_QUERY."""
        ...
