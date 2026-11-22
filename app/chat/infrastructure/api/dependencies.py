from collections.abc import AsyncGenerator
from typing import Annotated

from fastapi import Depends, HTTPException, status

from app.chat.application.use_cases.commands.send_message.send_message import (
    SendMessage,
)
from app.chat.infrastructure.llm.gemini_chat_model import GeminiChatModel
from app.shared.infrastructure.settings import Settings, get_settings


async def get_send_message(
    settings: Annotated[Settings, Depends(get_settings)],
) -> AsyncGenerator[SendMessage, None]:
    if settings.gemini_api_key is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Chat is not configured",
        )

    model = GeminiChatModel(
        settings.gemini_api_key.get_secret_value(), settings.chat_model
    )
    try:
        yield SendMessage(model)
    finally:
        await model.aclose()
