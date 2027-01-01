from dataclasses import dataclass
from typing import Literal

from app.chat.domain.entities.chat_reference import ChatReference


ChatRole = Literal["user", "model"]


@dataclass(frozen=True, slots=True)
class ChatMessage:
    role: ChatRole
    content: str
    references: tuple[ChatReference, ...] = ()
    # Modèle qui a généré la réponse ; None quand aucun modèle n'a été appelé.
    model: str | None = None
