import json
import unittest

import httpx

from app.chat.domain.entities.chat_message import ChatMessage
from app.chat.infrastructure.llm.chat_model_error import ChatModelError
from app.chat.infrastructure.llm.gemini_chat_model import GeminiChatModel


class GeminiChatModelTests(unittest.IsolatedAsyncioTestCase):
    async def test_sends_conversation_and_returns_model_text(self) -> None:
        requests: list[httpx.Request] = []

        def handler(request: httpx.Request) -> httpx.Response:
            requests.append(request)
            return httpx.Response(
                200,
                json={
                    "candidates": [
                        {"content": {"parts": [{"text": "Bonjour !"}]}}
                    ]
                },
            )

        model = GeminiChatModel(
            "test-key", "gemini-test", transport=httpx.MockTransport(handler)
        )
        try:
            response = await model.reply(
                [
                    ChatMessage(role="user", content="Bonjour"),
                    ChatMessage(role="model", content="Bonjour !"),
                    ChatMessage(role="user", content="Comment vas-tu ?"),
                ]
            )
        finally:
            await model.aclose()

        self.assertEqual(response, "Bonjour !")
        request = requests[0]
        self.assertEqual(
            str(request.url),
            "https://generativelanguage.googleapis.com/v1beta/"
            "models/gemini-test:generateContent",
        )
        self.assertEqual(request.headers["x-goog-api-key"], "test-key")
        body = json.loads(request.content)
        self.assertEqual(
            body["contents"],
            [
                {"role": "user", "parts": [{"text": "Bonjour"}]},
                {"role": "model", "parts": [{"text": "Bonjour !"}]},
                {"role": "user", "parts": [{"text": "Comment vas-tu ?"}]},
            ],
        )

    async def test_provider_http_error_is_wrapped(self) -> None:
        model = GeminiChatModel(
            "test-key",
            "gemini-test",
            transport=httpx.MockTransport(
                lambda request: httpx.Response(503, text="unavailable")
            ),
        )
        try:
            with self.assertRaises(ChatModelError):
                await model.reply([ChatMessage(role="user", content="Bonjour")])
        finally:
            await model.aclose()

    async def test_empty_model_response_is_rejected(self) -> None:
        model = GeminiChatModel(
            "test-key",
            "gemini-test",
            transport=httpx.MockTransport(
                lambda request: httpx.Response(200, json={"candidates": []})
            ),
        )
        try:
            with self.assertRaisesRegex(ChatModelError, "no candidate"):
                await model.reply([ChatMessage(role="user", content="Bonjour")])
        finally:
            await model.aclose()


if __name__ == "__main__":
    unittest.main()
