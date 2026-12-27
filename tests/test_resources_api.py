import os
import tempfile
import unittest
from types import SimpleNamespace
from pathlib import Path
from unittest.mock import patch
from uuid import UUID

from fastapi.testclient import TestClient

from app.document.domain.entities.indexing_request import IndexingRequest
from app.document.infrastructure.persistence.mappers.indexing_request_mapper import (
    IndexingRequestMapper,
)
from app.main import app
from app.shared.infrastructure.database import get_session
from app.shared.infrastructure.settings import get_settings

TOKEN = "test-internal-token-0123456789"
RESOURCE_ID = "3136fc2f-cbc4-40df-a13c-d9aab176f22b"
ESPACE_ID = "b64a6339-82a9-4caa-a43f-7e369c209c82"
URL = "https://example.supabase.co/storage/v1/object/sign/docs/a.pdf?token=abc"


def body(**overrides) -> dict[str, object]:
    data = {"resourceId": RESOURCE_ID, "espaceId": ESPACE_ID, "url": URL, "version": 2}
    data.update(overrides)
    return data


class FakeSession:
    def __init__(self, *, inserted: bool = True, existing_payload=None) -> None:
        self.inserted = inserted
        self.existing_payload = existing_payload
        self.committed = False
        self.inserted_payloads = []

    async def execute(self, statement):
        if statement.table.name != "resource_event_inbox":
            raise AssertionError("Unexpected table in inbox insert")
        payload = next(
            value
            for key, value in statement._values.items()
            if key.name == "payload"
        )
        self.inserted_payloads.append(
            payload.value if hasattr(payload, "value") else payload
        )
        request_id = UUID(int=1) if self.inserted else None
        return SimpleNamespace(scalar_one_or_none=lambda: request_id)

    async def scalar(self, statement):
        if statement.column_descriptions[0]["entity"].__tablename__ != (
            "resource_event_inbox"
        ):
            raise AssertionError("Unexpected table in inbox lookup")
        if self.existing_payload is None:
            return None
        return SimpleNamespace(payload=self.existing_payload)

    async def commit(self) -> None:
        self.committed = True


class ResourcesEndpointTests(unittest.TestCase):
    def setUp(self) -> None:
        self.upload_directory = tempfile.TemporaryDirectory()
        self.environment = patch.dict(
            os.environ,
            {
                "APP_DATABASE_URL": "postgresql+asyncpg://user:pass@localhost/db",
                "APP_INTERNAL_API_TOKEN": TOKEN,
                "APP_SUPABASE_URL": "https://example.supabase.co",
                "APP_ALLOW_LOCAL_TEST_AUTH": "false",
                "APP_LOCAL_TEST_UPLOAD_DIR": self.upload_directory.name,
            },
        )
        self.environment.start()
        get_settings.cache_clear()

    def tearDown(self) -> None:
        app.dependency_overrides.clear()
        self.environment.stop()
        self.upload_directory.cleanup()
        get_settings.cache_clear()

    def post(
        self,
        session: FakeSession,
        payload=None,
        *,
        token: str | None = TOKEN,
        client: tuple[str, int] = ("127.0.0.1", 12345),
    ):
        async def override_session():
            yield session

        app.dependency_overrides[get_session] = override_session
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        with TestClient(
            app, base_url="http://localhost", client=client
        ) as test_client:
            return test_client.post(
                "/internal/resources",
                json=body() if payload is None else payload,
                headers=headers,
            )

    def stored_payload(self, espace_id: str = ESPACE_ID) -> dict:
        request = IndexingRequest.create(
            UUID(RESOURCE_ID), UUID(espace_id), URL, 2
        )
        return IndexingRequestMapper.to_payload(request)

    def post_local_upload(
        self,
        session: FakeSession,
        *,
        client: tuple[str, int] = ("127.0.0.1", 12345),
        token: str | None = None,
    ):
        async def override_session():
            yield session

        app.dependency_overrides[get_session] = override_session
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        with TestClient(
            app, base_url="http://localhost", client=client
        ) as test_client:
            return test_client.post(
                "/internal/resources/local",
                data={
                    "resourceId": RESOURCE_ID,
                    "espaceId": ESPACE_ID,
                    "version": "2",
                },
                files={"file": ("sample.pdf", b"%PDF local test", "application/pdf")},
                headers=headers,
            )

    def test_serves_html_test_page(self) -> None:
        with TestClient(app) as client:
            response = client.get("/test")

        self.assertEqual(response.status_code, 200)
        self.assertIn("text/html", response.headers["content-type"])
        self.assertIn('fetch("/internal/resources"', response.text)
        self.assertNotIn("Jeton interne", response.text)

    def test_serves_local_upload_test_page(self) -> None:
        with TestClient(app) as client:
            response = client.get("/test2")

        self.assertEqual(response.status_code, 200)
        self.assertIn("text/html", response.headers["content-type"])
        self.assertIn('fetch("/internal/resources/local"', response.text)
        self.assertIn('type="file"', response.text)

    def test_accepts_and_commits_new_request(self) -> None:
        session = FakeSession()

        response = self.post(session)

        self.assertEqual(response.status_code, 202)
        self.assertEqual(
            response.json(),
            {"resourceId": RESOURCE_ID, "version": 2, "status": "accepted"},
        )
        self.assertTrue(session.committed)

    def test_stores_the_file_name_for_chat_references(self) -> None:
        session = FakeSession()

        response = self.post(session, body(nom="Règlement.pdf"))

        self.assertEqual(response.status_code, 202)
        self.assertEqual(session.inserted_payloads[0]["nom"], "Règlement.pdf")

    def test_same_resource_and_version_is_a_duplicate_even_with_a_new_link(self) -> None:
        session = FakeSession(inserted=False, existing_payload=self.stored_payload())

        response = self.post(session, body(url=URL.replace("token=abc", "token=new")))

        self.assertEqual(response.status_code, 202)
        self.assertEqual(response.json()["status"], "duplicate")
        self.assertTrue(session.committed)

    def test_same_resource_and_version_for_another_espace_is_a_conflict(self) -> None:
        other = "11111111-1111-4111-8111-111111111111"
        session = FakeSession(inserted=False, existing_payload=self.stored_payload(other))

        response = self.post(session)

        self.assertEqual(response.status_code, 409)
        self.assertFalse(session.committed)

    def test_rejects_links_that_are_not_allowed(self) -> None:
        for url in (
            "https://evil.example.com/storage/v1/object/sign/a.pdf",
            "http://example.supabase.co/storage/v1/object/sign/a.pdf",
            "https://169.254.169.254/latest/meta-data",
        ):
            with self.subTest(url=url):
                session = FakeSession()
                response = self.post(session, body(url=url))
                self.assertEqual(response.status_code, 422)
                self.assertFalse(session.committed)

    def test_rejects_missing_or_invalid_bearer_token(self) -> None:
        self.assertEqual(self.post(FakeSession(), token=None).status_code, 401)
        self.assertEqual(self.post(FakeSession(), token="wrong-token").status_code, 401)

    def test_allows_unauthenticated_local_test_request_when_enabled(self) -> None:
        with patch.dict(os.environ, {"APP_ALLOW_LOCAL_TEST_AUTH": "true"}):
            get_settings.cache_clear()
            try:
                response = self.post(FakeSession(), token=None)
            finally:
                get_settings.cache_clear()

        self.assertEqual(response.status_code, 202)

    def test_local_test_auth_does_not_allow_remote_clients(self) -> None:
        with patch.dict(os.environ, {"APP_ALLOW_LOCAL_TEST_AUTH": "true"}):
            get_settings.cache_clear()
            try:
                response = self.post(
                    FakeSession(), token=None, client=("192.0.2.1", 12345)
                )
            finally:
                get_settings.cache_clear()

        self.assertEqual(response.status_code, 401)

    def test_accepts_local_file_upload_without_token_when_enabled(self) -> None:
        session = FakeSession()
        with patch.dict(os.environ, {"APP_ALLOW_LOCAL_TEST_AUTH": "true"}):
            get_settings.cache_clear()
            try:
                response = self.post_local_upload(session)
            finally:
                get_settings.cache_clear()

        self.assertEqual(response.status_code, 202)
        self.assertEqual(response.json()["status"], "accepted")
        stored_files = list(Path(self.upload_directory.name).iterdir())
        self.assertEqual(len(stored_files), 1)
        self.assertEqual(stored_files[0].read_bytes(), b"%PDF local test")

    def test_duplicate_local_upload_does_not_leave_an_unused_file(self) -> None:
        session = FakeSession(
            inserted=False,
            existing_payload={"espace_id": ESPACE_ID},
        )
        with patch.dict(os.environ, {"APP_ALLOW_LOCAL_TEST_AUTH": "true"}):
            get_settings.cache_clear()
            try:
                response = self.post_local_upload(session)
            finally:
                get_settings.cache_clear()

        self.assertEqual(response.status_code, 202)
        self.assertEqual(response.json()["status"], "duplicate")
        self.assertEqual(list(Path(self.upload_directory.name).iterdir()), [])

    def test_local_upload_is_disabled_by_default(self) -> None:
        response = self.post_local_upload(FakeSession(), token=TOKEN)

        self.assertEqual(response.status_code, 404)
        self.assertEqual(list(Path(self.upload_directory.name).iterdir()), [])

    def test_local_upload_endpoint_rejects_remote_clients(self) -> None:
        with patch.dict(os.environ, {"APP_ALLOW_LOCAL_TEST_AUTH": "true"}):
            get_settings.cache_clear()
            try:
                response = self.post_local_upload(
                    FakeSession(),
                    client=("192.0.2.1", 12345),
                    token=TOKEN,
                )
            finally:
                get_settings.cache_clear()

        self.assertEqual(response.status_code, 404)

    def test_rejects_invalid_body(self) -> None:
        self.assertEqual(self.post(FakeSession(), {"resourceId": "x"}).status_code, 422)


if __name__ == "__main__":
    unittest.main()
