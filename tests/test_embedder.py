import json
import unittest

import httpx

from app.document.domain.exceptions.indexing_errors import PermanentIndexingError
from app.document.domain.ports.embedder import EMBEDDING_DIMENSIONS
from app.document.infrastructure.embedding.gemini_embedder import (
    BATCH_SIZE,
    DEFAULT_WAIT_SECONDS,
    MAX_RATE_LIMIT_RETRIES,
    GeminiEmbedder,
)


def vector(seed: float, size: int = EMBEDDING_DIMENSIONS) -> list[float]:
    return [seed] + [0.0] * (size - 1)


def ok(count: int, size: int = EMBEDDING_DIMENSIONS, seed: float = 1.0) -> httpx.Response:
    return httpx.Response(200, json={"embeddings": [{"values": vector(seed, size)} for _ in range(count)]})


class Sleeps:
    """Remplace asyncio.sleep : enregistre les attentes sans attendre."""

    def __init__(self) -> None:
        self.durations: list[float] = []

    async def __call__(self, seconds: float) -> None:
        self.durations.append(seconds)


def embedder_with(handler, sleeps: Sleeps | None = None) -> GeminiEmbedder:
    return GeminiEmbedder(
        "test-key",
        "gemini-embedding-001",
        transport=httpx.MockTransport(handler),
        sleep=sleeps or Sleeps(),
    )


class GeminiEmbedderTests(unittest.IsolatedAsyncioTestCase):
    async def test_request_follows_the_gemini_batch_format(self) -> None:
        requests: list[httpx.Request] = []

        def handler(request: httpx.Request) -> httpx.Response:
            requests.append(request)
            texts = [
                r["content"]["parts"][0]["text"] for r in json.loads(request.content)["requests"]
            ]
            return httpx.Response(
                200,
                json={"embeddings": [{"values": vector(float(len(t)))} for t in texts]},
            )

        embedder = embedder_with(handler)
        try:
            vectors = await embedder.embed(["a", "bb", "ccc"])
        finally:
            await embedder.aclose()

        self.assertEqual([v[0] for v in vectors], [1.0, 2.0, 3.0])  # même ordre que les textes
        request = requests[0]
        self.assertEqual(
            str(request.url),
            "https://generativelanguage.googleapis.com/v1beta/models/"
            "gemini-embedding-001:batchEmbedContents",
        )
        self.assertEqual(request.headers["x-goog-api-key"], "test-key")
        self.assertNotIn("test-key", str(request.url))  # la clé n'est jamais dans l'URL
        sent = json.loads(request.content)["requests"]
        self.assertEqual([r["content"]["parts"][0]["text"] for r in sent], ["a", "bb", "ccc"])
        self.assertEqual(sent[0]["model"], "models/gemini-embedding-001")
        self.assertEqual(sent[0]["taskType"], "RETRIEVAL_DOCUMENT")
        self.assertEqual(sent[0]["outputDimensionality"], EMBEDDING_DIMENSIONS)
        self.assertNotIn("embedContentConfig", sent[0])

    async def test_large_inputs_are_split_into_batches(self) -> None:
        sizes: list[int] = []

        def handler(request: httpx.Request) -> httpx.Response:
            count = len(json.loads(request.content)["requests"])
            sizes.append(count)
            return ok(count)

        embedder = embedder_with(handler)
        try:
            vectors = await embedder.embed(["x"] * (BATCH_SIZE * 2 + 3))
        finally:
            await embedder.aclose()

        self.assertEqual(sizes, [BATCH_SIZE, BATCH_SIZE, 3])
        self.assertEqual(len(vectors), BATCH_SIZE * 2 + 3)

    async def test_rate_limit_waits_then_retries_the_same_batch(self) -> None:
        answers = iter(
            [
                httpx.Response(429, headers={"Retry-After": "7"}),
                httpx.Response(429),  # sans Retry-After : attente par défaut
                ok(1),
            ]
        )
        sleeps = Sleeps()
        embedder = embedder_with(lambda request: next(answers), sleeps)
        try:
            vectors = await embedder.embed(["texte"])
        finally:
            await embedder.aclose()

        self.assertEqual(len(vectors), 1)
        self.assertEqual(sleeps.durations, [7.0, DEFAULT_WAIT_SECONDS])

    async def test_persistent_rate_limit_is_left_to_the_worker_retry(self) -> None:
        sleeps = Sleeps()
        embedder = embedder_with(lambda request: httpx.Response(429), sleeps)
        try:
            with self.assertRaises(httpx.HTTPStatusError):
                await embedder.embed(["texte"])
        finally:
            await embedder.aclose()

        self.assertEqual(len(sleeps.durations), MAX_RATE_LIMIT_RETRIES)

    async def test_wrong_dimension_is_a_permanent_error(self) -> None:
        embedder = embedder_with(lambda request: ok(1, size=3072))
        try:
            with self.assertRaisesRegex(PermanentIndexingError, "1536"):
                await embedder.embed(["texte"])
        finally:
            await embedder.aclose()

    async def test_rejected_request_is_a_permanent_error(self) -> None:
        embedder = embedder_with(lambda request: httpx.Response(400, text="API key not valid"))
        try:
            with self.assertRaisesRegex(PermanentIndexingError, "API key not valid"):
                await embedder.embed(["texte"])
        finally:
            await embedder.aclose()

    async def test_server_errors_are_not_permanent(self) -> None:
        for status in (403, 500, 503):
            with self.subTest(status=status):
                embedder = embedder_with(lambda request, s=status: httpx.Response(s))
                try:
                    with self.assertRaises(httpx.HTTPStatusError):
                        await embedder.embed(["texte"])
                finally:
                    await embedder.aclose()

    async def test_vector_count_must_match_text_count(self) -> None:
        embedder = embedder_with(lambda request: ok(0))
        try:
            with self.assertRaisesRegex(ValueError, "0 vectors for 1 texts"):
                await embedder.embed(["texte"])
        finally:
            await embedder.aclose()

    def test_empty_model_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            GeminiEmbedder("key", " ")


if __name__ == "__main__":
    unittest.main()
