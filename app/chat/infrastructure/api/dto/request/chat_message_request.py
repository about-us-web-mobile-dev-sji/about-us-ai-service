from pydantic import BaseModel, ConfigDict, Field

from app.chat.domain.entities.chat_message import ChatMessage, ChatRole


class ChatMessageRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: ChatRole
    content: str = Field(min_length=1, max_length=8000)

    def to_entity(self) -> ChatMessage:
        return ChatMessage(role=self.role, content=self.content)
