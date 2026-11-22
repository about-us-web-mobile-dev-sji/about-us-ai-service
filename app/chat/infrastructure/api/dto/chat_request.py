from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.chat.domain.entities.chat_message import ChatMessage, ChatRole


class ChatMessageRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: ChatRole
    content: str = Field(min_length=1, max_length=8000)

    def to_entity(self) -> ChatMessage:
        return ChatMessage(role=self.role, content=self.content)


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    messages: list[ChatMessageRequest] = Field(min_length=1, max_length=20)

    @model_validator(mode="after")
    def validate_conversation(self) -> "ChatRequest":
        if self.messages[-1].role != "user":
            raise ValueError("The last message must be from the user")
        if sum(len(message.content) for message in self.messages) > 30000:
            raise ValueError("The conversation must not exceed 30000 characters")
        return self

    def to_entities(self) -> list[ChatMessage]:
        return [message.to_entity() for message in self.messages]


class ChatMessageResponse(BaseModel):
    role: Literal["model"] = "model"
    content: str


class ChatResponse(BaseModel):
    message: ChatMessageResponse
