from typing import Any

import httpx

from app.chat.domain.entities.chat_message import ChatMessage
from app.chat.infrastructure.llm.chat_model_error import ChatModelError
from app.document.infrastructure.embedding.gemini_embedder import GEMINI_BASE_URL


class GeminiChatModel:
    def __init__(
        self,
        api_key: str,
        model: str,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        if not model.strip():
            raise ValueError("Chat model must not be empty")
        self._model = model.strip()
        self._client = httpx.AsyncClient(
            base_url=GEMINI_BASE_URL,
            headers={"x-goog-api-key": api_key},
            timeout=httpx.Timeout(60.0, connect=10.0),
            transport=transport,
        )

    @property
    def name(self) -> str:
        return self._model

    async def reply(self, messages: list[ChatMessage]) -> str:
        body = {
            "contents": [
                {"role": message.role, "parts": [{"text": message.content}]}
                for message in messages
            ],
            "generationConfig": {"temperature": 0.7},
        }
        try:
            response = await self._client.post(
                f"/models/{self._model}:generateContent", json=body
            )
            response.raise_for_status()
            return _extract_text(response.json())
        except (httpx.HTTPError, KeyError, TypeError, ValueError) as error:
            raise ChatModelError(
                "The chat provider did not return a valid response"
            ) from error

    async def aclose(self) -> None:
        await self._client.aclose()


def _extract_text(data: Any) -> str:
    if not isinstance(data, dict):
        raise ChatModelError("The chat provider returned an invalid response")
    candidates = data.get("candidates")
    if not isinstance(candidates, list) or not candidates:
        raise ChatModelError("The chat provider returned no candidate")

    candidate = candidates[0]
    if not isinstance(candidate, dict):
        raise ChatModelError("The chat provider returned an invalid candidate")
    content = candidate.get("content")
    parts = content.get("parts") if isinstance(content, dict) else None
    if not isinstance(parts, list):
        raise ChatModelError("The chat provider returned no text")

    text = "".join(
        part.get("text", "")
        for part in parts
        if isinstance(part, dict) and isinstance(part.get("text"), str)
    ).strip()
    if not text:
        reason = candidate.get("finishReason", "empty response")
        raise ChatModelError(f"The chat provider returned no text ({reason})")
    return text
