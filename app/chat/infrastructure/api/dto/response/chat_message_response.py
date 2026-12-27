from typing import Literal

from pydantic import BaseModel


class ChatMessageResponse(BaseModel):
    role: Literal["model"] = "model"
    content: str
