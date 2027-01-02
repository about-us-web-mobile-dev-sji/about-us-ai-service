import re
import unicodedata
from uuid import UUID

from app.chat.domain.entities.chat_message import ChatMessage
from app.chat.domain.ports.chat_context import ChatContextRetriever
from app.chat.domain.ports.chat_model import ChatModel

NO_CONTEXT_ANSWER = "Le contexte ne permet pas de répondre à cette question."

_REFUSAL_PATTERNS = (
    r"contexte (?:ne permet pas|ne contient pas|ne fournit pas|est insuffisant|insuffisant)",
    r"(?:informations?|elements?|donnees?|preuves?)(?: [a-z']+){0,2} (?:insuffisants?|absents?|manquants?)",
    r"(?:contexte|elements?|informations?|donnees?)(?: [a-z']+){0,2} ne (?:permet|permettent|contient|contiennent|fournit|fournissent) pas",
    r"ne (?:peut|peux|saurait) pas repondre",
    r"aucune (?:information|donnee|reponse) (?:dans|en) (?:le|ce) (?:contexte|document)",
)


def _is_context_refusal(content: str) -> bool:
    normalized = unicodedata.normalize("NFKD", content)
    normalized = "".join(char for char in normalized if not unicodedata.combining(char))
    normalized = re.sub(r"['’‘`]", "'", normalized).casefold()
    normalized = re.sub(r"\s+", " ", normalized).strip()
    return any(re.search(pattern, normalized) for pattern in _REFUSAL_PATTERNS)


class SendMessage:
    def __init__(
        self,
        model: ChatModel,
        context_retriever: ChatContextRetriever | None = None,
    ) -> None:
        self._model = model
        self._context_retriever = context_retriever

    async def execute(
        self,
        messages: list[ChatMessage],
        *,
        allowed_espace_ids: tuple[UUID, ...] = (),
        espace_id: UUID | None = None,
        resource_ids: tuple[UUID, ...] = (),
        no_context: bool = False,
    ) -> ChatMessage:
        if no_context or self._context_retriever is None:
            return ChatMessage(role="model", content=NO_CONTEXT_ANSWER)

        if not allowed_espace_ids:
            raise ValueError("allowed_espace_ids must not be empty")

        references = ()
        latest_user_message = next(
            (message.content for message in reversed(messages) if message.role == "user"),
            "",
        )
        if latest_user_message:
            references = await self._context_retriever.retrieve(
                latest_user_message,
                allowed_espace_ids=allowed_espace_ids,
                espace_id=espace_id,
                resource_ids=resource_ids,
            )

        if not references:
            return ChatMessage(role="model", content=NO_CONTEXT_ANSWER)

        context = "\n\n".join(
            f"[Reference {index}] "
            f"(resourceId={reference.resource_id}, page={reference.page}"
            + (f", fichier={reference.nom}" if reference.nom else "")
            + ")\n"
            f"{reference.text}"
            for index, reference in enumerate(references, start=1)
        )
        model_messages = [
            ChatMessage(
                role="user",
                content=(
                    "Utilise uniquement le contexte suivant pour répondre. "
                    f"Si le contexte ne permet pas de répondre, réponds exactement par : "
                    f"« {NO_CONTEXT_ANSWER} » sans rien ajouter.\n\n"
                    "Pour chaque affirmation appuyée par une source, ajoute le marqueur exact "
                    "[Reference N] correspondant, au plus près de l’affirmation. "
                    "N’invente jamais de référence et utilise uniquement les marqueurs présents "
                    "dans le contexte. Structure la réponse avec un Markdown lisible : titres "
                    "courts, paragraphes et listes si elles sont utiles.\n\n"
                    f"CONTEXTE:\n{context}\n\n"
                    f"QUESTION: {latest_user_message}"
                ),
            )
        ]
        if len(messages) > 1:
            model_messages = [
                *messages[:-1],
                model_messages[0],
            ]

        response = await self._model.reply(model_messages)
        if references and _is_context_refusal(response):
            return ChatMessage(role="model", content=response, references=())
        return ChatMessage(role="model", content=response, references=references)

    async def generate_title(self, messages: list[ChatMessage]) -> str:
        first_user_message = next(
            (message.content for message in messages if message.role == "user"),
            "",
        )
        if not first_user_message:
            raise ValueError("A user message is required to generate a title")

        response = await self._model.reply(
            [
                ChatMessage(
                    role="user",
                    content=(
                        "Propose un titre court pour cette conversation, en français. "
                        "Réponds uniquement par le titre, en 3 à 7 mots, sans guillemets. "
                        "Base-toi uniquement sur la question ci-dessous et ne réponds pas "
                        f"à cette question.\n\nQUESTION: {first_user_message}"
                    ),
                )
            ]
        )
        title = re.sub(r"^\s*titre\s*:\s*", "", response, flags=re.IGNORECASE)
        title = " ".join(title.split()).strip(" \t\r\n\"'“”‘’")
        if not title:
            raise ChatModelError("The chat model returned an empty conversation title")
        return title[:60].rstrip()
