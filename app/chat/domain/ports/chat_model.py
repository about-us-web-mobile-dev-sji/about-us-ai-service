from typing import Protocol

from app.chat.domain.entities.chat_message import ChatMessage


class ChatModel(Protocol):
    async def reply(self, messages: list[ChatMessage]) -> str:
        """Return a model response for the supplied conversation."""
        ...
