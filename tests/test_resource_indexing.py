import unittest
from dataclasses import replace
from datetime import datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.document.application.use_cases.commands.index_resource.index_resource import (
    IndexResource,
)
from app.document.domain.entities.box import Box
from app.document.domain.entities.page_text import PageText
from app.document.domain.entities.passage import Passage
from app.document.domain.entities.indexing_request import IndexingRequest
from app.document.domain.exceptions.indexing_errors import (
    UnsupportedFileType,
)
from app.document.infrastructure.persistence.orm.deleted_resource import DeletedResource  # noqa: F401
from app.document.infrastructure.persistence.orm.document import Document
from app.document.infrastructure.persistence.orm.document_chunk import DocumentChunk
from app.document.infrastructure.persistence.orm.resource_event_inbox import (
    ResourceEventInbox,
)
from app.document.infrastructure.persistence.orm.sqlalchemy_indexing_request_repository import (
    SqlAlchemyIndexingRequestRepository,
)
from app.document.infrastructure.persistence.orm.sqlalchemy_passage_index import (
    SqlAlchemyPassageIndex,
)
from app.document.infrastructure.persistence.mappers.indexing_request_mapper import (
    IndexingRequestMapper,
)
from app.shared.infrastructure.database import Base


EVENT = IndexingRequest(
    id=UUID("b1d22663-f6c8-4f4f-9673-cabcff07f8d8"),
    resource_id=UUID("3136fc2f-cbc4-40df-a13c-d9aab176f22b"),
    espace_id=UUID("b64a6339-82a9-4caa-a43f-7e369c209c82"),
    source_url="https://example.supabase.co/storage/v1/object/sign/docs/document.pdf?token=secret",
    document_version=3,
    mime_type="application/pdf",
    nom="Document.pdf",
)


class FakeInbox:
    def __init__(self, event: IndexingRequest | None) -> None:
        self.event = event
        self.processed: list[UUID] = []
        self.failed: list[tuple[UUID, str]] = []
        self.retries: list[bool] = []

    async def claim_next_pending(self):
        event, self.event = self.event, None
        return event

    async def mark_processed(self, event_id: UUID) -> None:
        self.processed.append(event_id)

    async def mark_failed(
        self, event_id: UUID, error: str, *, retry: bool = True
    ) -> None:
        self.failed.append((event_id, error))
        self.retries.append(retry)


class FakeUnitOfWork:
    def __init__(self) -> None:
        self.commits = 0
        self.rollbacks = 0

    async def commit(self) -> None:
        self.commits += 1

    async def rollback(self) -> None:
        self.rollbacks += 1


class FakeStorage:
    def __init__(self) -> None:
        self.urls: list[str] = []

    async def download(self, url: str) -> bytes:
        self.urls.append(url)
        return b"pdf"


class FakeExtractor:
    def __init__(self, pages: list[PageText] | None = None) -> None:
        self.mime_types: list[str] = []
        self.pages = pages if pages is not None else [PageText(1, "Some extracted text.")]

    async def extract(self, content: bytes, mime_type: str) -> list[PageText]:
        if content != b"pdf":
            raise AssertionError("Unexpected content passed to extractor")
        self.mime_types.append(mime_type)
        if mime_type != "application/pdf":
            raise UnsupportedFileType(mime_type)
        return self.pages


class FakeEmbedder:
    def __init__(self, *, fail: bool = False) -> None:
        self.texts: list[str] = []
        self.fail = fail

    async def embed(self, texts: list[str]) -> list[list[float]]:
        if self.fail:
            raise RuntimeError("embedding service unavailable")
        self.texts = texts
        return [[float(len(text))] for text in texts]


class FakeIndex:
    def __init__(self, *, fail: bool = False) -> None:
        self.embeddings = []
        self.event = None
        self.version = None
        self.page_count = None
        self.passages = []
        self.fail = fail

    async def replace(
        self,
        event: IndexingRequest,
        version: int,
        page_count: int,
        passages: list[Passage],
        embeddings: list[list[float]],
    ) -> None:
        if self.fail:
            raise RuntimeError("index unavailable")
        self.embeddings = embeddings
        self.event = event
        self.version = version
        self.page_count = page_count
        self.passages = passages


class IndexResourceTests(unittest.IsolatedAsyncioTestCase):
    async def test_indexes_pending_event_and_commits_it(self) -> None:
        inbox = FakeInbox(EVENT)
        unit_of_work = FakeUnitOfWork()
        index = FakeIndex()
        storage = FakeStorage()
        extractor = FakeExtractor()
        embedder = FakeEmbedder()
        use_case = IndexResource(
            inbox, unit_of_work, storage, extractor, index, embedder
        )

        processed = await use_case.execute()

        self.assertTrue(processed)
        self.assertEqual(inbox.processed, [EVENT.id])
        self.assertEqual(inbox.failed, [])
        self.assertEqual(unit_of_work.commits, 2)
        self.assertEqual(unit_of_work.rollbacks, 0)
        self.assertEqual(storage.urls, [EVENT.source_url])
        self.assertEqual(extractor.mime_types, ["application/pdf"])
        self.assertEqual(index.version, 3)  # version du document venue de NestJS
        self.assertEqual(index.passages[0].version, 3)
        self.assertEqual(index.page_count, 1)
        self.assertEqual(len(index.passages), 1)
        self.assertEqual(embedder.texts, [index.passages[0].text])
        self.assertEqual(index.embeddings, [[float(len(index.passages[0].text))]])

    async def test_rolls_back_and_records_failed_indexing(self) -> None:
        inbox = FakeInbox(EVENT)
        unit_of_work = FakeUnitOfWork()
        use_case = IndexResource(
            inbox, unit_of_work, FakeStorage(), FakeExtractor(), FakeIndex(fail=True),
            FakeEmbedder(),
        )

        processed = await use_case.execute()

        self.assertTrue(processed)
        self.assertEqual(inbox.processed, [])
        self.assertEqual(inbox.failed, [(EVENT.id, "index unavailable")])
        self.assertEqual(inbox.retries, [True])  # erreur temporaire : on réessaiera
        self.assertEqual(unit_of_work.rollbacks, 1)
        self.assertEqual(unit_of_work.commits, 2)

    async def test_embedding_failure_is_retried_and_nothing_is_indexed(self) -> None:
        inbox = FakeInbox(EVENT)
        index = FakeIndex()
        use_case = IndexResource(
            inbox, FakeUnitOfWork(), FakeStorage(), FakeExtractor(), index,
            FakeEmbedder(fail=True),
        )

        await use_case.execute()

        self.assertEqual(index.passages, [])
        self.assertEqual(inbox.retries, [True])  # service d'embeddings en panne : on réessaiera
        self.assertEqual(inbox.failed[0][1], "embedding service unavailable")

    async def test_unsupported_mime_type_fails_without_retry(self) -> None:
        inbox = FakeInbox(replace(EVENT, mime_type="image/png"))
        use_case = IndexResource(
            inbox, FakeUnitOfWork(), FakeStorage(), FakeExtractor(), FakeIndex(),
            FakeEmbedder(),
        )

        await use_case.execute()

        self.assertEqual(inbox.processed, [])
        self.assertEqual(inbox.retries, [False])

    async def test_mime_type_is_guessed_from_extension_when_missing(self) -> None:
        inbox = FakeInbox(replace(EVENT, mime_type=None))
        extractor = FakeExtractor()
        use_case = IndexResource(
            inbox, FakeUnitOfWork(), FakeStorage(), extractor, FakeIndex(),
            FakeEmbedder(),
        )

        await use_case.execute()

        self.assertEqual(extractor.mime_types, ["application/pdf"])
        self.assertEqual(inbox.processed, [EVENT.id])

    async def test_unknown_file_type_fails_without_retry(self) -> None:
        inbox = FakeInbox(replace(
                EVENT, mime_type=None,
                source_url="https://example.supabase.co/storage/v1/object/sign/docs/x?token=a.pdf",
            ))
        use_case = IndexResource(
            inbox, FakeUnitOfWork(), FakeStorage(), FakeExtractor(), FakeIndex(),
            FakeEmbedder(),
        )

        await use_case.execute()

        self.assertEqual(inbox.retries, [False])

    async def test_document_without_text_fails_without_retry(self) -> None:
        inbox = FakeInbox(EVENT)
        scanned = FakeExtractor(pages=[PageText(page=1, text="")])
        use_case = IndexResource(
            inbox, FakeUnitOfWork(), FakeStorage(), scanned, FakeIndex(),
            FakeEmbedder(),
        )

        await use_case.execute()

        self.assertEqual(inbox.retries, [False])
        self.assertIn("No text", inbox.failed[0][1])

    async def test_returns_false_when_inbox_is_empty(self) -> None:
        unit_of_work = FakeUnitOfWork()
        use_case = IndexResource(
            FakeInbox(None),
            unit_of_work,
            FakeStorage(),
            FakeExtractor(),
            FakeIndex(),
            FakeEmbedder(),
        )

        self.assertFalse(await use_case.execute())
        self.assertEqual(unit_of_work.commits, 1)


class IndexingInfrastructureTests(unittest.IsolatedAsyncioTestCase):
    def test_document_and_chunk_tables_are_registered(self) -> None:
        self.assertIs(Document.metadata, Base.metadata)
        self.assertIs(DocumentChunk.metadata, Base.metadata)
        self.assertIs(ResourceEventInbox.metadata, Base.metadata)
        self.assertEqual(
            set(Base.metadata.tables),
            {"chunk", "deleted_resource", "document", "resource_event_inbox"},
        )

    async def test_passage_index_replaces_existing_chunks(self) -> None:
        engine = create_async_engine("sqlite+aiosqlite://")
        async with engine.begin() as connection:
            await connection.run_sync(
                lambda sync_connection: Base.metadata.create_all(
                    sync_connection,
                    tables=[Document.__table__, DocumentChunk.__table__],
                )
            )
        session_factory = async_sessionmaker(engine, class_=AsyncSession)
        try:
            async with session_factory() as session:
                passage_index = SqlAlchemyPassageIndex(session)
                await passage_index.replace(
                    EVENT,
                    1,
                    1,
                    [Passage(EVENT.resource_id, EVENT.espace_id, 1, 1, "old text")],
                    [[0.0, 0.0]],
                )
                await session.commit()

            async with session_factory() as session:
                passage_index = SqlAlchemyPassageIndex(session)
                await passage_index.replace(
                    EVENT,
                    1,
                    1,
                    [
                        Passage(
                            EVENT.resource_id, EVENT.espace_id, 1, 1, "new text",
                            (Box(0.1, 0.2, 0.5, 0.25),),
                        ),
                        Passage(EVENT.resource_id, EVENT.espace_id, 1, 1, "no boxes"),
                    ],
                    [[0.5, 0.25], [1.0, 0.0]],
                )
                await session.commit()
                chunks = list((await session.scalars(select(DocumentChunk))).all())
                documents = list((await session.scalars(select(Document))).all())

            self.assertEqual(len(documents), 1)
            self.assertEqual(documents[0].storage_key, EVENT.source_location)
            self.assertEqual(documents[0].nom, "Document.pdf")
            self.assertNotIn("token", documents[0].storage_key)  # jamais de jeton en base
            self.assertEqual(len(chunks), 2)
            self.assertEqual(chunks[0].text, "new text")
            self.assertEqual(chunks[0].boxes, [[0.1, 0.2, 0.5, 0.25]])
            self.assertIsNone(chunks[1].boxes)
            self.assertEqual(chunks[0].embedding, [0.5, 0.25])
            self.assertEqual(chunks[1].embedding, [1.0, 0.0])
        finally:
            await engine.dispose()


class InboxRetryTests(unittest.IsolatedAsyncioTestCase):
    class FakeSession:
        def __init__(self, row: ResourceEventInbox) -> None:
            self.row = row
            self.statement = None
            self.loaded_identity = None

        async def scalar(self, statement):
            self.statement = statement
            return self.row

        async def get(self, model, event_id):
            self.loaded_identity = (model, event_id)
            return self.row

    def create_row(self, *, attempt_count: int = 0) -> ResourceEventInbox:
        return ResourceEventInbox(
            event_id=EVENT.id,
            event_type="indexing.requested",
            event_version=1,
            payload=IndexingRequestMapper.to_payload(EVENT),
            processing_status="pending",
            attempt_count=attempt_count,
            available_at=datetime.now().astimezone(),
        )

    async def test_claim_increments_attempt_and_marks_processing(self) -> None:
        row = self.create_row()
        repository = SqlAlchemyIndexingRequestRepository(self.FakeSession(row))

        event = await repository.claim_next_pending()

        self.assertEqual(event, EVENT)
        self.assertEqual(row.processing_status, "processing")
        self.assertEqual(row.attempt_count, 1)
        self.assertIsNotNone(row.processing_started_at)

    async def test_failed_attempt_is_rescheduled(self) -> None:
        row = self.create_row(attempt_count=1)
        row.processing_status = "processing"
        repository = SqlAlchemyIndexingRequestRepository(self.FakeSession(row))

        await repository.mark_failed(EVENT.id, "temporary failure")

        self.assertEqual(row.processing_status, "pending")
        self.assertEqual(row.last_error, "temporary failure")
        self.assertIsNone(row.processing_started_at)
        self.assertGreater(row.available_at, datetime.now().astimezone())

    async def test_final_failed_attempt_is_not_retried(self) -> None:
        row = self.create_row(attempt_count=5)
        row.processing_status = "processing"
        repository = SqlAlchemyIndexingRequestRepository(self.FakeSession(row))

        await repository.mark_failed(EVENT.id, "permanent failure")

        self.assertEqual(row.processing_status, "failed")
        self.assertEqual(row.last_error, "permanent failure")

    async def test_permanent_failure_is_not_rescheduled(self) -> None:
        row = self.create_row(attempt_count=1)
        row.processing_status = "processing"
        repository = SqlAlchemyIndexingRequestRepository(self.FakeSession(row))

        await repository.mark_failed(EVENT.id, "unsupported", retry=False)

        self.assertEqual(row.processing_status, "failed")
        self.assertEqual(row.last_error, "unsupported")

    async def test_payload_without_mime_type_still_loads(self) -> None:
        payload = IndexingRequestMapper.to_payload(EVENT)
        del payload["mime_type"]

        request = IndexingRequestMapper.from_payload(payload)

        self.assertIsNone(request.mime_type)

    async def test_legacy_event_payload_is_marked_failed(self) -> None:
        row = self.create_row()
        row.payload = {"id": str(EVENT.id), "storage_key": "resources/a.pdf"}
        repository = SqlAlchemyIndexingRequestRepository(self.FakeSession(row))

        self.assertIsNone(await repository.claim_next_pending())
        self.assertEqual(row.processing_status, "failed")

    async def test_malformed_inbox_payload_is_marked_failed(self) -> None:
        row = self.create_row()
        row.payload = {"invalid": "payload"}
        repository = SqlAlchemyIndexingRequestRepository(self.FakeSession(row))

        event = await repository.claim_next_pending()

        self.assertIsNone(event)
        self.assertEqual(row.processing_status, "failed")
        self.assertIn("Invalid inbox payload", row.last_error)


if __name__ == "__main__":
    unittest.main()
