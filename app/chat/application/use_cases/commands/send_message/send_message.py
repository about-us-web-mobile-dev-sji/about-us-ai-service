from app.chat.domain.entities.chat_message import ChatMessage
from app.chat.domain.ports.chat_model import ChatModel


class SendMessage:
    def __init__(self, model: ChatModel) -> None:
        self._model = model

    async def execute(self, messages: list[ChatMessage]) -> ChatMessage:
        response = await self._model.reply(messages)
        return ChatMessage(role="model", content=response)
