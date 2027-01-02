import re
import unicodedata
from uuid import UUID

from app.chat.domain.entities.chat_message import ChatMessage
from app.chat.domain.entities.chat_reference import ChatReference
from app.chat.domain.ports.chat_context import ChatContextRetriever
from app.chat.domain.ports.chat_model import ChatModel
from app.chat.infrastructure.llm.chat_model_error import ChatModelError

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


_CITATION = re.compile(r"\[(\d{1,3})\]")


def apply_citations(
    response: str, references: tuple[ChatReference, ...]
) -> tuple[str, tuple[ChatReference, ...]] | None:
    """Post-traitement des citations (cahier des charges §4.2, §5.2) :
    garde seulement les références réellement citées par un marqueur [n] valide,
    les renumérote dans l'ordre de première citation, et retire les marqueurs
    qui ne renvoient à aucun passage fourni. None si aucune citation valide."""
    order: list[int] = []
    for match in _CITATION.finditer(response):
        number = int(match.group(1))
        if 1 <= number <= len(references) and number not in order:
            order.append(number)
    if not order:
        return None

    renumber = {old: new for new, old in enumerate(order, start=1)}

    def rewrite(match: re.Match[str]) -> str:
        number = int(match.group(1))
        return f"[{renumber[number]}]" if number in renumber else ""

    text = _CITATION.sub(rewrite, response)
    text = re.sub(r"[ \t]+([.,;:!?])", r"\1", text)
    text = re.sub(r"[ \t]{2,}", " ", text).strip()
    return text, tuple(references[number - 1] for number in order)


def _no_evidence_answer() -> ChatMessage:
    return ChatMessage(role="model", content=NO_CONTEXT_ANSWER, references=())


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
            return _no_evidence_answer()

        context = "\n\n".join(
            f"[{index}] "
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
                    "Après chaque affirmation, indique entre crochets le numéro du ou "
                    "des passages qui la justifient, par exemple [1] ou [1][3], en "
                    "n'utilisant que les numéros du contexte. "
                    "Structure la réponse avec un Markdown lisible : titres courts, "
                    "paragraphes et listes si elles sont utiles.\n\n"
                    f"CONTEXTE:\n{context}\n\n"
                    f"QUESTION: {latest_user_message}"
                ),
            )
        ]
        if len(messages) > 1:
            model_messages = [*messages[:-1], model_messages[0]]

        response = await self._model.reply(model_messages)
        model_name = getattr(self._model, "name", None)
        if _is_context_refusal(response):
            return ChatMessage(role="model", content=response, references=(), model=model_name)
        cited = apply_citations(response, references)
        if cited is None:
            return ChatMessage(
                role="model",
                content=NO_CONTEXT_ANSWER,
                references=(),
                model=model_name,
            )
        content, cited_references = cited
        return ChatMessage(
            role="model",
            content=content,
            references=cited_references,
            model=model_name,
        )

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
