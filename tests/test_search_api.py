import os
import unittest
from unittest.mock import patch
from uuid import UUID

from fastapi.testclient import TestClient

from app.chat.application.use_cases.queries.search_passages.search_passages import (
    SearchPassages,
)
from app.chat.domain.entities.chat_reference import ChatReference
from app.chat.infrastructure.api.routers.search_router import get_search_passages
from app.main import app
from app.shared.infrastructure.settings import get_settings

TOKEN = "test-internal-token-0123456789"
ESPACE = UUID("b64a6339-82a9-4caa-a43f-7e369c209c82")
RESOURCE = UUID("3136fc2f-cbc4-40df-a13c-d9aab176f22b")


class FakeRetriever:
    def __init__(self) -> None:
        self.calls = []

    async def retrieve(self, query, *, allowed_espace_ids, espace_id=None, resource_ids=(), limit=5):
        self.calls.append((query, allowed_espace_ids, espace_id, limit))
        return (
            ChatReference(
                resource_id=RESOURCE, espace_id=ESPACE, version=1, page=2,
                text="Horaires des cours", boxes=(), nom="Règlement.pdf",
            ),
        )


class SearchEndpointTests(unittest.TestCase):
    def setUp(self) -> None:
        self.environment = patch.dict(
            os.environ,
            {
                "APP_DATABASE_URL": "postgresql+asyncpg://user:pass@localhost/db",
                "APP_INTERNAL_API_TOKEN": TOKEN,
                "APP_GEMINI_API_KEY": "test-key",
                "APP_ALLOW_LOCAL_TEST_AUTH": "false",
            },
        )
        self.environment.start()
        get_settings.cache_clear()
        self.retriever = FakeRetriever()

        async def override():
            yield SearchPassages(self.retriever)

        app.dependency_overrides[get_search_passages] = override

    def tearDown(self) -> None:
        app.dependency_overrides.clear()
        self.environment.stop()
        get_settings.cache_clear()

    def post(self, body, token: str | None = TOKEN):
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        with TestClient(app, base_url="http://localhost") as client:
            return client.post("/search", json=body, headers=headers)

    def test_searches_within_the_allowed_scope(self) -> None:
        response = self.post(
            {"query": "  horaires  ", "allowedEspaceIds": [str(ESPACE)], "limit": 3}
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["results"][0]["nom"], "Règlement.pdf")
        self.assertEqual(self.retriever.calls, [("horaires", (ESPACE,), None, 3)])

    def test_requires_token_scope_and_bounded_limit(self) -> None:
        self.assertEqual(self.post({"query": "x", "allowedEspaceIds": [str(ESPACE)]}, token=None).status_code, 401)
        self.assertEqual(self.post({"query": "x", "allowedEspaceIds": []}).status_code, 422)
        self.assertEqual(self.post({"query": "x", "allowedEspaceIds": [str(ESPACE)], "limit": 50}).status_code, 422)


if __name__ == "__main__":
    unittest.main()
