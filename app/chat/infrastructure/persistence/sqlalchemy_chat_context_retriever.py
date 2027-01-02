from uuid import UUID

import httpx
from sqlalchemy import exists, func, literal_column, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.chat.domain.entities.chat_reference import ChatReference
from app.chat.infrastructure.llm.chat_model_error import ChatModelError
from app.document.domain.exceptions.indexing_errors import PermanentIndexingError
from app.document.infrastructure.embedding.gemini_embedder import GeminiEmbedder
from app.document.infrastructure.persistence.orm.deleted_resource import (
    DeletedResource,
)
from app.document.infrastructure.persistence.orm.document import Document
from app.document.infrastructure.persistence.orm.document_chunk import DocumentChunk


# Candidats pris dans chaque recherche avant fusion ; constante RRF usuelle.
CANDIDATES = 20
RRF_K = 60
# Distance cosinus maximale d'un passage retenu par la recherche vectorielle.
# Au-delà, le passage est jugé hors sujet (ex. « pokemon » sans document qui en parle).
# Valeur réglée par APP_SEARCH_MAX_DISTANCE ; None désactive le seuil.
DEFAULT_MAX_DISTANCE = 0.38
FRENCH = literal_column("'french'::regconfig")


def _chunk_tsvector():
    """Même expression que l'index GIN ix_chunk_text_fts (migration 0008)."""
    return func.to_tsvector(FRENCH, DocumentChunk.text)


def _latest_version():
    """Seule la dernière version indexée d'un document est interrogée (§5.2) :
    tant que la nouvelle version n'est pas indexée, l'ancienne reste utilisée."""
    newer = aliased(Document)
    return Document.version == (
        select(func.max(newer.version))
        .where(newer.resource_id == Document.resource_id)
        .correlate(Document)
        .scalar_subquery()
    )


def _not_deleted():
    """Exclut les ressources supprimées, même si une indexation tardive les a réécrites."""
    return ~exists().where(DeletedResource.resource_id == Document.resource_id).correlate(Document)


class SqlAlchemyChatContextRetriever:
    def __init__(
        self,
        session: AsyncSession,
        embedder: GeminiEmbedder,
        max_distance: float | None = DEFAULT_MAX_DISTANCE,
    ) -> None:
        self._session = session
        self._embedder = embedder
        self._max_distance = max_distance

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

        distance = DocumentChunk.embedding.cosine_distance(query_embedding)
        vector_query = self._candidates(allowed_espace_ids, espace_id, resource_ids).where(
            DocumentChunk.embedding.is_not(None)
        )
        # Le seuil ne vaut que pour une recherche dans tout le périmètre. Quand le chat
        # porte sur des documents choisis (« résume ce document »), la question est
        # souvent loin du texte en distance alors que ces passages sont bien voulus.
        if self._max_distance is not None and not resource_ids:
            vector_query = vector_query.where(distance <= self._max_distance)
        vector_rows = (
            await self._session.execute(
                vector_query.order_by(distance).limit(max(limit, CANDIDATES))
            )
        ).all()
        lexical_query = func.websearch_to_tsquery(FRENCH, query)
        lexical_rows = (
            await self._session.execute(
                self._candidates(allowed_espace_ids, espace_id, resource_ids)
                .where(_chunk_tsvector().op("@@")(lexical_query))
                .order_by(func.ts_rank_cd(_chunk_tsvector(), lexical_query).desc())
                .limit(max(limit, CANDIDATES))
            )
        ).all()

        rows = reciprocal_rank_fusion(vector_rows, lexical_rows)[:limit]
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

    @staticmethod
    def _candidates(
        allowed_espace_ids: tuple[UUID, ...],
        espace_id: UUID | None,
        resource_ids: tuple[UUID, ...],
    ):
        """Passages du périmètre autorisé : le filtre d'accès précède toute recherche (§4.7)."""
        statement = (
            select(
                DocumentChunk.id,
                Document.resource_id,
                Document.espace_id,
                Document.version,
                Document.nom,
                DocumentChunk.page_number,
                DocumentChunk.text,
                DocumentChunk.boxes,
            )
            .join(DocumentChunk, DocumentChunk.document_id == Document.id)
            .where(Document.espace_id.in_(allowed_espace_ids))
            .where(_not_deleted())
            .where(_latest_version())
        )
        if espace_id is not None:
            statement = statement.where(Document.espace_id == espace_id)
        if resource_ids:
            statement = statement.where(Document.resource_id.in_(resource_ids))
        return statement


def reciprocal_rank_fusion(*rankings, k: int = RRF_K) -> list:
    """Fusionne des classements (recherche vectorielle et lexicale) par Reciprocal
    Rank Fusion : score = somme de 1 / (k + rang). Un passage trouvé par les deux
    recherches remonte devant un passage trouvé par une seule (§4.4, §5.2)."""
    scores: dict = {}
    rows: dict = {}
    for ranking in rankings:
        for rank, row in enumerate(ranking, start=1):
            key = getattr(row, "id", None) or (row.resource_id, row.page_number, row.text)
            scores[key] = scores.get(key, 0.0) + 1.0 / (k + rank)
            rows.setdefault(key, row)
    ordered = sorted(scores, key=lambda key: scores[key], reverse=True)
    return [rows[key] for key in ordered]
