from uuid import UUID

import httpx
from sqlalchemy import exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.chat.domain.entities.chat_reference import ChatReference
from app.chat.infrastructure.llm.chat_model_error import ChatModelError
from app.document.domain.exceptions.indexing_errors import PermanentIndexingError
from app.document.infrastructure.embedding.gemini_embedder import GeminiEmbedder
from app.document.infrastructure.persistence.orm.deleted_resource import (
    DeletedResource,
)
from app.document.infrastructure.persistence.orm.document import Document
from app.document.infrastructure.persistence.orm.document_chunk import DocumentChunk


def _not_deleted():
    """Exclut les ressources supprimées, même si une indexation tardive les a réécrites."""
    return ~exists().where(DeletedResource.resource_id == Document.resource_id).correlate(Document)


class SqlAlchemyChatContextRetriever:
    def __init__(
        self,
        session: AsyncSession,
        embedder: GeminiEmbedder,
    ) -> None:
        self._session = session
        self._embedder = embedder

    async def retrieve(
        self,
        query: str,
        *,
        allowed_espace_ids: tuple[UUID, ...],
        espace_id: UUID | None = None,
        resource_ids: tuple[UUID, ...] = (),
        limit: int = 5,
    ) -> tuple[ChatReference, ...]:
        if not allowed_espace_ids:
            raise ValueError("allowed_espace_ids must not be empty")
        if espace_id is not None and espace_id not in allowed_espace_ids:
            return ()
        if resource_ids:
            allowed_resources = set(
                (
                    await self._session.execute(
                        select(Document.resource_id).where(
                            Document.resource_id.in_(resource_ids),
                            Document.espace_id.in_(allowed_espace_ids),
                            _not_deleted(),
                        )
                    )
                )
                .scalars()
                .all()
            )
            if allowed_resources != set(resource_ids):
                return ()

        try:
            query_embedding = await self._embedder.embed_query(query)
        except (PermanentIndexingError, httpx.HTTPError, KeyError, TypeError, ValueError) as error:
            raise ChatModelError(
                "The chat context provider could not create a query embedding"
            ) from error

        statement = (
            select(
                Document.resource_id,
                Document.espace_id,
                Document.version,
                Document.nom,
                DocumentChunk.page_number,
                DocumentChunk.text,
                DocumentChunk.boxes,
            )
            .join(DocumentChunk, DocumentChunk.document_id == Document.id)
            .where(DocumentChunk.embedding.is_not(None))
            .where(Document.espace_id.in_(allowed_espace_ids))
            .where(_not_deleted())
        )
        if espace_id is not None:
            statement = statement.where(Document.espace_id == espace_id)
        if resource_ids:
            statement = statement.where(Document.resource_id.in_(resource_ids))

        statement = (
            statement.order_by(DocumentChunk.embedding.cosine_distance(query_embedding))
            .limit(limit)
        )
        rows = (await self._session.execute(statement)).all()
        return tuple(
            ChatReference(
                resource_id=row.resource_id,
                espace_id=row.espace_id,
                version=row.version,
                page=row.page_number,
                text=row.text,
                boxes=tuple(tuple(box) for box in (row.boxes or [])),
                nom=getattr(row, "nom", None),
            )
            for row in rows
        )
