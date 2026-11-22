import os
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.chat.application.use_cases.commands.send_message.send_message import (
    SendMessage,
)
from app.chat.domain.entities.chat_message import ChatMessage
from app.chat.infrastructure.api.dependencies import get_send_message
from app.chat.infrastructure.llm.chat_model_error import ChatModelError
from app.main import app
from app.shared.infrastructure.settings import get_settings

TOKEN = "test-internal-token-0123456789"


class FakeChatModel:
    async def reply(self, messages: list[ChatMessage]) -> str:
        return "Réponse de test"


class FailingChatModel:
    async def reply(self, messages: list[ChatMessage]) -> str:
        raise ChatModelError("provider unavailable")


class ChatEndpointTests(unittest.TestCase):
    def setUp(self) -> None:
        self.environment = patch.dict(
            os.environ,
            {
                "APP_DATABASE_URL": "postgresql+asyncpg://user:password@localhost/db",
                "APP_INTERNAL_API_TOKEN": TOKEN,
                "APP_GEMINI_API_KEY": "test-key",
                "APP_ALLOW_LOCAL_TEST_AUTH": "false",
            },
        )
        self.environment.start()
        get_settings.cache_clear()

    def tearDown(self) -> None:
        app.dependency_overrides.clear()
        self.environment.stop()
        get_settings.cache_clear()

    def post(self, payload: dict, *, token: str | None = TOKEN):
        async def override_send_message():
            yield SendMessage(FakeChatModel())

        app.dependency_overrides[get_send_message] = override_send_message
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        with TestClient(app, base_url="http://localhost") as client:
            return client.post("/chat", json=payload, headers=headers)

    def test_returns_chat_response(self) -> None:
        response = self.post(
            {"messages": [{"role": "user", "content": "Bonjour"}]}
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {"message": {"role": "model", "content": "Réponse de test"}},
        )

    def test_requires_internal_authentication(self) -> None:
        response = self.post(
            {"messages": [{"role": "user", "content": "Bonjour"}]},
            token=None,
        )

        self.assertEqual(response.status_code, 401)

    def test_requires_last_message_from_user(self) -> None:
        response = self.post(
            {"messages": [{"role": "model", "content": "Bonjour"}]}
        )

        self.assertEqual(response.status_code, 422)

    def test_maps_provider_errors_to_bad_gateway(self) -> None:
        async def override_send_message():
            yield SendMessage(FailingChatModel())

        app.dependency_overrides[get_send_message] = override_send_message
        with TestClient(app, base_url="http://localhost") as client:
            response = client.post(
                "/chat",
                json={"messages": [{"role": "user", "content": "Bonjour"}]},
                headers={"Authorization": f"Bearer {TOKEN}"},
            )

        self.assertEqual(response.status_code, 502)
        self.assertEqual(
            response.json()["detail"],
            "The chat model could not generate a response",
        )


if __name__ == "__main__":
    unittest.main()
