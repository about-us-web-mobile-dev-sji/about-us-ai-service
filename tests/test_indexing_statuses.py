import asyncio
import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from uuid import UUID

from fastapi.testclient import TestClient
from sqlalchemy.dialects import postgresql

from app.document.application.use_cases.queries.get_indexing_statuses.get_indexing_statuses import (
    GetIndexingStatuses,
)
from app.document.domain.entities.indexing_status import IndexingStatus
from app.document.infrastructure.api.dependencies import get_indexing_statuses
from app.document.infrastructure.persistence.orm.sqlalchemy_indexing_status_reader import (
    SqlAlchemyIndexingStatusReader,
    indexing_counts,
)
from app.main import app
from app.shared.infrastructure.settings import get_settings

TOKEN = "test-internal-token-0123456789"
INDEXED = UUID("3136fc2f-cbc4-40df-a13c-d9aab176f22b")
FAILED = UUID("6f0e3c9a-2d4b-4e1f-9a3c-7b8d0e1f2a3b")
DELETED = UUID("b64a6339-82a9-4caa-a43f-7e369c209c82")
UNKNOWN = UUID("c7f3d2a1-4b5e-4c6d-8a9f-0e1d2c3b4a5e")


class FakeReader:
    async def statuses(self, resource_ids):
        return {
            INDEXED: IndexingStatus(status="indexed", version=2, attempts=1),
            FAILED: IndexingStatus(status="failed", version=1, attempts=5, error="PDF chiffré"),
        }


class FakeResult:
    def __init__(self, rows=None, scalars=None) -> None:
        self._rows = rows or []
        self._scalars = scalars or []

    def all(self):
        return self._rows

    def scalars(self):
        return iter(self._scalars)


class FakeSession:
    def __init__(self) -> None:
        self.calls = 0

    async def execute(self, statement):
        self.calls += 1
        if self.calls == 1:
            row = lambda rid, version, status, attempts, error: SimpleNamespace(  # noqa: E731
                resource_id=str(rid), version=version, processing_status=status,
                attempt_count=attempts, last_error=error,
            )
            return FakeResult(rows=[
                row(INDEXED, "1", "failed", 5, "ancienne erreur"),
                row(INDEXED, "2", "processed", 1, None),
                row(FAILED, "1", "failed", 5, "x" * 500),
                row(DELETED, "1", "processed", 1, None),
            ])
        return FakeResult(scalars=[DELETED])


class IndexingStatusesTests(unittest.TestCase):
    def test_reader_keeps_the_latest_request_and_marks_deleted_resources(self) -> None:
        statuses = asyncio.run(
            SqlAlchemyIndexingStatusReader(FakeSession()).statuses((INDEXED, FAILED, DELETED))
        )

        self.assertEqual(statuses[INDEXED], IndexingStatus(status="indexed", version=2, attempts=1))
        self.assertEqual(statuses[FAILED].status, "failed")
        self.assertEqual(len(statuses[FAILED].error), 300)
        self.assertEqual(statuses[DELETED].status, "deleted")

    def test_use_case_answers_unknown_for_a_resource_never_received(self) -> None:
        statuses = asyncio.run(GetIndexingStatuses(FakeReader()).execute((INDEXED, UNKNOWN)))

        self.assertEqual(statuses[UNKNOWN].status, "unknown")
        self.assertEqual(statuses[INDEXED].status, "indexed")


class CountingSession:
    def __init__(self) -> None:
        self.statements = []

    async def execute(self, statement):
        self.statements.append(statement)
        if len(self.statements) == 1:
            return SimpleNamespace(all=lambda: [("processed", 3), ("failed", 1), ("pending", 2)])
        return SimpleNamespace(scalar_one=lambda: 4)


class IndexingCountsTests(unittest.TestCase):
    def test_counts_resources_by_latest_state_and_deleted_apart(self) -> None:
        session = CountingSession()

        counts = asyncio.run(indexing_counts(session))

        self.assertEqual(
            counts,
            {"pending": 2, "processing": 0, "indexed": 3, "failed": 1, "deleted": 4},
        )
        sql = str(session.statements[0].compile(dialect=postgresql.dialect()))
        self.assertIn("DISTINCT ON (resource_event_inbox.payload ->> 'resource_id')", sql)
        self.assertIn("NOT IN", sql)


class IndexingStatusesEndpointTests(unittest.TestCase):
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
        app.dependency_overrides[get_indexing_statuses] = lambda: GetIndexingStatuses(FakeReader())

    def tearDown(self) -> None:
        app.dependency_overrides.clear()
        self.environment.stop()
        get_settings.cache_clear()

    def post(self, body, token: str | None = TOKEN):
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        with TestClient(app, base_url="http://localhost") as client:
            return client.post("/internal/resources/statuses", json=body, headers=headers)

    def test_returns_one_status_per_resource(self) -> None:
        response = self.post({"resourceIds": [str(INDEXED), str(FAILED), str(UNKNOWN)]})

        self.assertEqual(response.status_code, 200)
        statuses = response.json()["statuses"]
        self.assertEqual(statuses[str(INDEXED)], {"status": "indexed", "version": 2, "attempts": 1, "error": None})
        self.assertEqual(statuses[str(FAILED)]["error"], "PDF chiffré")
        self.assertEqual(statuses[str(UNKNOWN)]["status"], "unknown")

    def test_requires_the_internal_token_and_a_bounded_list(self) -> None:
        self.assertEqual(self.post({"resourceIds": [str(INDEXED)]}, token=None).status_code, 401)
        self.assertEqual(self.post({"resourceIds": []}).status_code, 422)


if __name__ == "__main__":
    unittest.main()
