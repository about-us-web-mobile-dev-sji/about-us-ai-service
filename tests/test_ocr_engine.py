import base64
import json
import unittest

import httpx

from app.document.domain.exceptions.indexing_errors import PermanentIndexingError
from app.document.infrastructure.embedding.gemini_embedder import (
    DEFAULT_WAIT_SECONDS,
    MAX_RATE_LIMIT_RETRIES,
)
from app.document.infrastructure.ocr.gemini_ocr_engine import (
    NO_TEXT_MARKER,
    GeminiOcrEngine,
    clean_ocr_text,
)


def answer(text: str, finish_reason: str = "STOP") -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "candidates": [
                {"content": {"parts": [{"text": text}]}, "finishReason": finish_reason}
            ]
        },
    )


class Sleeps:
    def __init__(self) -> None:
        self.durations: list[float] = []

    async def __call__(self, seconds: float) -> None:
        self.durations.append(seconds)


def engine_with(handler, sleeps: Sleeps | None = None) -> GeminiOcrEngine:
    return GeminiOcrEngine(
        "test-key",
        "gemini-test",
        transport=httpx.MockTransport(handler),
        sleep=sleeps or Sleeps(),
    )


class CleanOcrTextTests(unittest.TestCase):
    def test_strips_whitespace_and_code_fence(self) -> None:
        self.assertEqual(clean_ocr_text("  Bonjour\nmonde \n"), "Bonjour\nmonde")
        self.assertEqual(clean_ocr_text("```text\nBonjour\nmonde\n```"), "Bonjour\nmonde")

    def test_no_text_marker_gives_empty_string(self) -> None:
        self.assertEqual(clean_ocr_text(f" {NO_TEXT_MARKER}\n"), "")


class GeminiOcrEngineTests(unittest.IsolatedAsyncioTestCase):
    async def test_request_follows_the_gemini_format(self) -> None:
        requests: list[httpx.Request] = []

        def handler(request: httpx.Request) -> httpx.Response:
            requests.append(request)
            return answer("Texte lu")

        text = await engine_with(handler).read_text(b"%PDF-bytes", "application/pdf")

        self.assertEqual(text, "Texte lu")
        request = requests[0]
        self.assertTrue(request.url.path.endswith("/models/gemini-test:generateContent"))
        self.assertEqual(request.headers["x-goog-api-key"], "test-key")
        self.assertNotIn("key", request.url.params)
        parts = json.loads(request.content)["contents"][0]["parts"]
        self.assertEqual(parts[0]["inline_data"]["mime_type"], "application/pdf")
        self.assertEqual(
            base64.b64decode(parts[0]["inline_data"]["data"]), b"%PDF-bytes"
        )
        self.assertIn(NO_TEXT_MARKER, parts[1]["text"])

    async def test_no_text_marker_gives_empty_string(self) -> None:
        engine = engine_with(lambda request: answer(NO_TEXT_MARKER))
        self.assertEqual(await engine.read_text(b"x", "image/png"), "")

    async def test_waits_and_retries_on_rate_limit(self) -> None:
        sleeps = Sleeps()
        responses = [
            httpx.Response(429, headers={"Retry-After": "7"}),
            httpx.Response(429),
            answer("Texte lu"),
        ]
        engine = engine_with(lambda request: responses.pop(0), sleeps)

        self.assertEqual(await engine.read_text(b"x", "image/png"), "Texte lu")
        self.assertEqual(sleeps.durations, [7.0, DEFAULT_WAIT_SECONDS])

    async def test_persistent_rate_limit_is_retried_later_by_the_worker(self) -> None:
        engine = engine_with(lambda request: httpx.Response(429))
        with self.assertRaises(httpx.HTTPStatusError):
            await engine.read_text(b"x", "image/png")
        self.assertEqual(MAX_RATE_LIMIT_RETRIES, 6)

    async def test_rejected_request_is_permanent(self) -> None:
        engine = engine_with(lambda request: httpx.Response(400, text="bad request"))
        with self.assertRaises(PermanentIndexingError):
            await engine.read_text(b"x", "image/png")

    async def test_blocked_or_empty_answers_are_permanent(self) -> None:
        for response in (
            httpx.Response(200, json={"promptFeedback": {"blockReason": "SAFETY"}}),
            answer("", finish_reason="SAFETY"),
        ):
            with self.subTest(response=response.json()):
                engine = engine_with(lambda request, r=response: r)
                with self.assertRaises(PermanentIndexingError):
                    await engine.read_text(b"x", "image/png")

    async def test_server_error_is_retryable(self) -> None:
        engine = engine_with(lambda request: httpx.Response(500))
        with self.assertRaises(httpx.HTTPStatusError):
            await engine.read_text(b"x", "image/png")


if __name__ == "__main__":
    unittest.main()
