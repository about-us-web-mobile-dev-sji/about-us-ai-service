from collections.abc import AsyncGenerator
from typing import Annotated

from fastapi import Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.chat.application.use_cases.commands.send_message.send_message import (
    SendMessage,
)
from app.chat.infrastructure.persistence.sqlalchemy_chat_context_retriever import (
    SqlAlchemyChatContextRetriever,
)
from app.chat.infrastructure.llm.gemini_chat_model import GeminiChatModel
from app.document.infrastructure.embedding.gemini_embedder import GeminiEmbedder
from app.shared.infrastructure.database import get_session
from app.shared.infrastructure.settings import Settings, get_settings


async def get_send_message(
    settings: Annotated[Settings, Depends(get_settings)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> AsyncGenerator[SendMessage, None]:
    if settings.gemini_api_key is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Chat is not configured",
        )

    model = GeminiChatModel(
        settings.gemini_api_key.get_secret_value(), settings.chat_model
    )
    embedder = GeminiEmbedder(
        settings.gemini_api_key.get_secret_value(),
        settings.embedding_model,
    )
    retriever = SqlAlchemyChatContextRetriever(
        session, embedder, max_distance=settings.search_max_distance
    )
    try:
        yield SendMessage(model, retriever)
    finally:
        await model.aclose()
        await embedder.aclose()
