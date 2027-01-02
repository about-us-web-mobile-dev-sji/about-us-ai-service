from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.chat.domain.entities.chat_message import ChatMessage
from app.chat.infrastructure.api.dto.request.chat_message_request import (
    ChatMessageRequest,
)


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    messages: list[ChatMessageRequest] = Field(min_length=1, max_length=20)
    allowed_espace_ids: list[UUID] | None = Field(
        default=None, alias="allowedEspaceIds", max_length=1000
    )
    espace_id: UUID | None = Field(default=None, alias="espaceId")
    resource_ids: tuple[UUID, ...] = Field(
        default=(), alias="resourceIds", max_length=100
    )
    no_context: bool = Field(default=False, alias="noContext")
    generate_title: bool = Field(default=False, alias="generateTitle")

    @model_validator(mode="after")
    def validate_conversation(self) -> "ChatRequest":
        if self.messages[-1].role != "user":
            raise ValueError("The last message must be from the user")
        if sum(len(message.content) for message in self.messages) > 30000:
            raise ValueError("The conversation must not exceed 30000 characters")
        if not self.no_context and not self.allowed_espace_ids:
            raise ValueError(
                "allowedEspaceIds must not be empty unless noContext is true"
            )
        return self

    def to_entities(self) -> list[ChatMessage]:
        return [message.to_entity() for message in self.messages]
