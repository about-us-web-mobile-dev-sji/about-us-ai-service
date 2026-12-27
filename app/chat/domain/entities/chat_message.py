from dataclasses import dataclass
from typing import Literal

from app.chat.domain.entities.chat_reference import ChatReference


ChatRole = Literal["user", "model"]


@dataclass(frozen=True, slots=True)
class ChatMessage:
    role: ChatRole
    content: str
    references: tuple[ChatReference, ...] = ()
