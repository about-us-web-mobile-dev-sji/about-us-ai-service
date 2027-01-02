from collections.abc import AsyncGenerator
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.chat.application.use_cases.queries.search_passages.search_passages import (
    SearchPassages,
)
from app.chat.infrastructure.api.dto.response.chat_reference_response import (
    ChatReferenceResponse,
)
from app.chat.infrastructure.llm.chat_model_error import ChatModelError
from app.chat.infrastructure.persistence.sqlalchemy_chat_context_retriever import (
    SqlAlchemyChatContextRetriever,
)
from app.document.infrastructure.embedding.gemini_embedder import GeminiEmbedder
from app.shared.infrastructure.database import get_session
from app.shared.infrastructure.security import authenticate_internal_service
from app.shared.infrastructure.settings import Settings, get_settings

router = APIRouter()


class SearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    query: str = Field(min_length=1, max_length=1000)
    allowed_espace_ids: list[UUID] = Field(alias="allowedEspaceIds", min_length=1, max_length=1000)
    espace_id: UUID | None = Field(default=None, alias="espaceId")
    limit: int = Field(default=10, ge=1, le=20)


class SearchResponse(BaseModel):
    results: list[ChatReferenceResponse]


async def get_search_passages(
    settings: Annotated[Settings, Depends(get_settings)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> AsyncGenerator[SearchPassages, None]:
    if settings.gemini_api_key is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Search is not configured",
        )
    embedder = GeminiEmbedder(
        settings.gemini_api_key.get_secret_value(), settings.embedding_model
    )
    try:
        retriever = SqlAlchemyChatContextRetriever(
            session, embedder, max_distance=settings.search_max_distance
        )
        yield SearchPassages(retriever)
    finally:
        await embedder.aclose()


@router.post(
    "/search",
    response_model=SearchResponse,
    responses={
        401: {"description": "Jeton interne absent ou invalide"},
        422: {"description": "Requête ou périmètre invalide"},
        502: {"description": "La vectorisation de la requête a échoué"},
    },
)
async def search(
    request: SearchRequest,
    _: Annotated[None, Depends(authenticate_internal_service)],
    use_case: Annotated[SearchPassages, Depends(get_search_passages)],
) -> SearchResponse:
    """Passages les plus pertinents du périmètre, classés par recherche hybride."""
    try:
        results = await use_case.execute(
            request.query,
            allowed_espace_ids=tuple(request.allowed_espace_ids),
            espace_id=request.espace_id,
            limit=request.limit,
        )
    except ChatModelError as error:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="The search query could not be processed",
        ) from error
    return SearchResponse(results=[ChatReferenceResponse.from_entity(r) for r in results])
