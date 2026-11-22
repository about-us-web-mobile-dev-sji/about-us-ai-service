from dataclasses import dataclass
from typing import Literal


ChatRole = Literal["user", "model"]


@dataclass(frozen=True, slots=True)
class ChatMessage:
    role: ChatRole
    content: str
