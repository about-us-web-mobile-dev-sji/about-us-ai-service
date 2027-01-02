from pydantic import BaseModel, ConfigDict

from app.chat.infrastructure.api.dto.response.chat_message_response import (
    ChatMessageResponse,
)
from app.chat.infrastructure.api.dto.response.chat_reference_response import (
    ChatReferenceResponse,
)


class ChatResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    message: ChatMessageResponse
    references: list[ChatReferenceResponse] | None = None
    title: str | None = None
    model: str | None = None
