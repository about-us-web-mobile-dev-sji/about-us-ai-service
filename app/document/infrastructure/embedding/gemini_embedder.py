import asyncio
from collections.abc import Awaitable, Callable

import httpx

from app.document.domain.exceptions.indexing_errors import PermanentIndexingError
from app.document.domain.ports.embedder import EMBEDDING_DIMENSIONS, Embedder

GEMINI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta"
BATCH_SIZE = 20  # passages par requête : reste sous les limites du palier gratuit
REJECTED_STATUSES = {400, 413, 422}  # requête refusée : la renvoyer ne servirait à rien
MAX_RATE_LIMIT_RETRIES = 6  # attentes successives quand Google répond 429
DEFAULT_WAIT_SECONDS = 20.0


class GeminiEmbedder(Embedder):
    """Embeddings via l'API Gemini (gemini-embedding-001), appel REST direct.

    Les passages sont des documents à retrouver (RETRIEVAL_DOCUMENT) et les vecteurs
    sont réduits à EMBEDDING_DIMENSIONS dimensions pour correspondre à la base.
    """

    def __init__(
        self,
        api_key: str,
        model: str = "gemini-embedding-001",
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        if not model.strip():
            raise ValueError("Embedding model must not be empty")
        self._model = model.strip()
        self._sleep = sleep
        self._client = httpx.AsyncClient(
            base_url=GEMINI_BASE_URL,
            headers={"x-goog-api-key": api_key}, 
            timeout=httpx.Timeout(60.0, connect=10.0),
            transport=transport,
        )

    async def embed(self, texts: list[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for start in range(0, len(texts), BATCH_SIZE):
            vectors.extend(await self._embed_batch(texts[start : start + BATCH_SIZE]))
        return vectors

    async def embed_query(self, text: str) -> list[float]:
        if not text.strip():
            raise ValueError("Query must not be empty")
        response = await self._embed_query(text.strip())
        return response

    async def _embed_query(self, text: str) -> list[float]:
        body = {
            "model": f"models/{self._model}",
            "content": {"parts": [{"text": text}]},
            "taskType": "RETRIEVAL_QUERY",
            "outputDimensionality": EMBEDDING_DIMENSIONS,
        }
        path = f"/models/{self._model}:embedContent"
        response = await self._client.post(path, json=body)

        for _ in range(MAX_RATE_LIMIT_RETRIES):
            if response.status_code != 429:
                break
            await self._sleep(wait_seconds(response, DEFAULT_WAIT_SECONDS))
            response = await self._client.post(path, json=body)

        if response.status_code in REJECTED_STATUSES:
            raise PermanentIndexingError(
                f"Embedding request rejected ({response.status_code}): {response.text[:200]}"
            )
        response.raise_for_status()
        try:
            vector = response.json()["embedding"]["values"]
        except (KeyError, TypeError) as error:
            raise PermanentIndexingError("Embedding provider returned an invalid query embedding") from error
        if len(vector) != EMBEDDING_DIMENSIONS:
            raise PermanentIndexingError(
                f"Model {self._model} did not return {EMBEDDING_DIMENSIONS} dimensions"
            )
        return vector

    async def _embed_batch(self, batch: list[str]) -> list[list[float]]:
        body = {
            "requests": [
                {
                    "model": f"models/{self._model}",
                    "content": {"parts": [{"text": text}]},
                    "taskType": "RETRIEVAL_DOCUMENT",
                    "outputDimensionality": EMBEDDING_DIMENSIONS,
                }
                for text in batch
            ]
        }
        path = f"/models/{self._model}:batchEmbedContents"

        response = await self._client.post(path, json=body)
        for _ in range(MAX_RATE_LIMIT_RETRIES):  # palier gratuit : limites par minute
            if response.status_code != 429:
                break
            await self._sleep(wait_seconds(response, DEFAULT_WAIT_SECONDS))
            response = await self._client.post(path, json=body)

        if response.status_code in REJECTED_STATUSES:
            raise PermanentIndexingError(
                f"Embedding request rejected ({response.status_code}): {response.text[:200]}"
            )
        response.raise_for_status()  # 403, 429 persistant, 5xx... : réessayés par le worker

        vectors = [item["values"] for item in response.json()["embeddings"]]
        if len(vectors) != len(batch):
            raise ValueError(
                f"Embedding service returned {len(vectors)} vectors for {len(batch)} texts"
            )
        if any(len(vector) != EMBEDDING_DIMENSIONS for vector in vectors):
            raise PermanentIndexingError(
                f"Model {self._model} does not return {EMBEDDING_DIMENSIONS} dimensions, "
                "which is what the chunk.embedding column expects"
            )
        return vectors

    async def aclose(self) -> None:
        await self._client.aclose()


def wait_seconds(response: httpx.Response, default: float) -> float:
    """Attente demandée par Google (en-tête Retry-After), sinon `default`."""
    try:
        return max(float(response.headers["Retry-After"]), 1.0)
    except (KeyError, ValueError):
        return default
