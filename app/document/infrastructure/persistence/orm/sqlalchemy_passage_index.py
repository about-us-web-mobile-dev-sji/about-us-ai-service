from datetime import datetime, timezone

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.document.domain.entities.passage import Passage
from app.document.domain.services.language import detect_language
from app.document.domain.entities.indexing_request import IndexingRequest
from app.document.domain.ports.passage_index import PassageIndex
from app.document.infrastructure.persistence.orm.document import Document
from app.document.infrastructure.persistence.orm.document_chunk import (
    DocumentChunk,
)


class SqlAlchemyPassageIndex(PassageIndex):
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def replace(
        self,
        request: IndexingRequest,
        version: int,
        page_count: int,
        passages: list[Passage],
        embeddings: list[list[float]],
    ) -> None:
        langue = detect_language(" ".join(passage.text for passage in passages[:50]))
        document = await self._session.scalar(
            select(Document).where(
                Document.resource_id == request.resource_id,
                Document.version == version,
            )
        )
        if document is None:
            document = Document(
                resource_id=request.resource_id,
                espace_id=request.espace_id,
                source_event_id=request.id,
                storage_key=request.source_location,
                nom=request.nom,
                version=version,
                page_count=page_count,
                langue=langue,
            )
            self._session.add(document)
            await self._session.flush()
        else:
            document.espace_id = request.espace_id
            document.source_event_id = request.id
            document.storage_key = request.source_location
            document.nom = request.nom
            document.page_count = page_count
            document.langue = langue
            document.indexed_at = datetime.now(timezone.utc)

        await self._session.execute(
            delete(DocumentChunk).where(DocumentChunk.document_id == document.id)
        )
        self._session.add_all(
            [
                DocumentChunk(
                    document_id=document.id,
                    position=position,
                    page_number=passage.page,
                    text=passage.text,
                    boxes=[
                        [box.left, box.top, box.right, box.bottom]
                        for box in passage.boxes
                    ]
                    or None,
                    embedding=embedding,
                )
                for position, (passage, embedding) in enumerate(
                    zip(passages, embeddings, strict=True)
                )
            ]
        )
