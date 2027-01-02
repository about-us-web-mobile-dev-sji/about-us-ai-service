import os
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy.dialects import postgresql

from app.main import app
from app.shared.infrastructure.database import get_session
from app.shared.infrastructure.settings import get_settings

TOKEN = "test-internal-token-0123456789"
RESOURCE_ID = "3136fc2f-cbc4-40df-a13c-d9aab176f22b"


class RecordingSession:
    def __init__(self) -> None:
        self.statements = []
        self.committed = False
        self.rolled_back = False

    async def execute(self, statement):
        self.statements.append(statement)

    async def commit(self) -> None:
        self.committed = True

    async def rollback(self) -> None:
        self.rolled_back = True

    def sql(self) -> list[str]:
        return [
            str(statement.compile(dialect=postgresql.dialect()))
            for statement in self.statements
        ]


class DeleteResourceEndpointTests(unittest.TestCase):
    def setUp(self) -> None:
        self.environment = patch.dict(
            os.environ,
            {
                "APP_DATABASE_URL": "postgresql+asyncpg://user:pass@localhost/db",
                "APP_INTERNAL_API_TOKEN": TOKEN,
                "APP_SUPABASE_URL": "https://example.supabase.co",
                "APP_ALLOW_LOCAL_TEST_AUTH": "false",
            },
        )
        self.environment.start()
        get_settings.cache_clear()

    def tearDown(self) -> None:
        app.dependency_overrides.clear()
        self.environment.stop()
        get_settings.cache_clear()

    def delete(self, session: RecordingSession, *, token: str | None = TOKEN, resource_id=RESOURCE_ID):
        async def override_session():
            yield session

        app.dependency_overrides[get_session] = override_session
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        with TestClient(app, base_url="http://localhost") as client:
            return client.delete(f"/internal/resources/{resource_id}", headers=headers)

    def test_marks_the_resource_deleted_and_removes_its_documents(self) -> None:
        session = RecordingSession()

        response = self.delete(session)

        self.assertEqual(response.status_code, 204)
        self.assertTrue(session.committed)
        sql = session.sql()
        self.assertEqual(len(sql), 3)
        self.assertIn("INSERT INTO deleted_resource", sql[0])
        self.assertIn("ON CONFLICT (resource_id) DO NOTHING", sql[0])
        self.assertIn("UPDATE resource_event_inbox", sql[1])
        self.assertIn("processing_status", sql[1])
        self.assertIn("DELETE FROM document", sql[2])

    def test_requires_the_internal_token(self) -> None:
        session = RecordingSession()

        response = self.delete(session, token=None)

        self.assertEqual(response.status_code, 401)
        self.assertEqual(session.statements, [])

    def test_rejects_an_invalid_resource_id(self) -> None:
        response = self.delete(RecordingSession(), resource_id="not-a-uuid")

        self.assertEqual(response.status_code, 422)


if __name__ == "__main__":
    unittest.main()
