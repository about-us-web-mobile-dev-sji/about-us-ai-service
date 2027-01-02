import os
import unittest
from dataclasses import replace
from unittest.mock import patch
from uuid import UUID

from fastapi.testclient import TestClient

from app.chat.application.use_cases.commands.send_message.send_message import (
    NO_CONTEXT_ANSWER,
    SendMessage,
)
from app.chat.domain.entities.chat_message import ChatMessage
from app.chat.domain.entities.chat_reference import ChatReference
from app.chat.infrastructure.api.dependencies import get_send_message
from app.chat.infrastructure.llm.chat_model_error import ChatModelError
from app.main import app
from app.shared.infrastructure.settings import get_settings

TOKEN = "test-internal-token-0123456789"
ALLOWED_ESPACE_ID = "b64a6339-82a9-4caa-a43f-7e369c209c82"
OTHER_ESPACE_ID = "d5c6dd9f-6bf9-4a1c-8df7-9b4d2e8ac123"
RESOURCE_ID = "3136fc2f-cbc4-40df-a13c-d9aab176f22b"


class FakeChatModel:
    async def reply(self, messages: list[ChatMessage]) -> str:
        return "Réponse de test"


class FailingChatModel:
    async def reply(self, messages: list[ChatMessage]) -> str:
        raise ChatModelError("provider unavailable")


class FixedAnswerChatModel:
    def __init__(self, answer: str) -> None:
        self.answer = answer

    async def reply(self, messages: list[ChatMessage]) -> str:
        return self.answer


class CapturingChatModel:
    def __init__(self) -> None:
        self.messages: list[ChatMessage] = []

    async def reply(self, messages: list[ChatMessage]) -> str:
        self.messages = messages
        return "Réponse contextualisée [1]."


class SequentialChatModel:
    def __init__(self, responses: list[str]) -> None:
        self.responses = responses
        self.messages: list[list[ChatMessage]] = []

    async def reply(self, messages: list[ChatMessage]) -> str:
        self.messages.append(messages)
        return self.responses[len(self.messages) - 1]


class FakeContextRetriever:
    def __init__(self) -> None:
        self.query = ""
        self.allowed_espace_ids = ()
        self.espace_id = None
        self.resource_ids = ()
        self.calls = 0

    async def retrieve(
        self,
        query: str,
        *,
        allowed_espace_ids=(),
        espace_id=None,
        resource_ids=(),
        limit=5,
    ):
        self.calls += 1
        self.query = query
        self.allowed_espace_ids = allowed_espace_ids
        self.espace_id = espace_id
        self.resource_ids = resource_ids
        return (
            ChatReference(
                resource_id=UUID(RESOURCE_ID),
                espace_id=UUID(ALLOWED_ESPACE_ID),
                version=2,
                page=3,
                text="Texte pertinent",
                boxes=((0.1, 0.2, 0.8, 0.3),),
                nom="Règlement.pdf",
            ),
        )


class EmptyContextRetriever(FakeContextRetriever):
    async def retrieve(self, *args, **kwargs):
        self.calls += 1
        return ()


class NamedChatModel(FakeChatModel):
    name = "gemini-test"

    async def reply(self, messages: list[ChatMessage]) -> str:
        return "Réponse [1]."


class TwoPassagesRetriever(FakeContextRetriever):
    async def retrieve(self, query: str, **kwargs):
        first, = await super().retrieve(query, **kwargs)
        return (first, replace(first, page=7, text="Horaires"))


class ChatEndpointTests(unittest.TestCase):
    def setUp(self) -> None:
        self.environment = patch.dict(
            os.environ,
            {
                "APP_DATABASE_URL": "postgresql+asyncpg://user:password@localhost/db",
                "APP_INTERNAL_API_TOKEN": TOKEN,
                "APP_GEMINI_API_KEY": "test-key",
                "APP_ALLOW_LOCAL_TEST_AUTH": "false",
            },
        )
        self.environment.start()
        get_settings.cache_clear()

    def tearDown(self) -> None:
        app.dependency_overrides.clear()
        self.environment.stop()
        get_settings.cache_clear()

    def post(
        self,
        payload: dict,
        *,
        token: str | None = TOKEN,
        model=FakeChatModel(),
        retriever=None,
    ):
        async def override_send_message():
            yield SendMessage(model, retriever)

        app.dependency_overrides[get_send_message] = override_send_message
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        with TestClient(app, base_url="http://localhost") as client:
            return client.post("/chat", json=payload, headers=headers)

    def test_health_endpoint(self) -> None:
        with TestClient(app, base_url="http://localhost") as client:
            response = client.get("/health")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})

    def test_openai_models_probe_returns_empty_list(self) -> None:
        with TestClient(app, base_url="http://localhost") as client:
            response = client.get("/v1/models")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"object": "list", "data": []})

    def test_returns_chat_response(self) -> None:
        response = self.post(
            {
                "messages": [{"role": "user", "content": "Bonjour"}],
                "allowedEspaceIds": [ALLOWED_ESPACE_ID],
            }
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {"message": {"role": "model", "content": NO_CONTEXT_ANSWER}},
        )

    def test_returns_fallback_without_context_and_does_not_call_model(self) -> None:
        model = CapturingChatModel()
        response = self.post(
            {
                "messages": [{"role": "user", "content": "Question sans source"}],
                "allowedEspaceIds": [ALLOWED_ESPACE_ID],
            },
            model=model,
            retriever=EmptyContextRetriever(),
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {"message": {"role": "model", "content": NO_CONTEXT_ANSWER}},
        )
        self.assertEqual(model.messages, [])

    def test_reports_the_model_that_generated_the_answer(self) -> None:
        response = self.post(
            {
                "messages": [{"role": "user", "content": "Question"}],
                "allowedEspaceIds": [ALLOWED_ESPACE_ID],
            },
            model=NamedChatModel(),
            retriever=FakeContextRetriever(),
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["model"], "gemini-test")

    def test_requires_internal_authentication(self) -> None:
        response = self.post(
            {
                "messages": [{"role": "user", "content": "Bonjour"}],
                "allowedEspaceIds": [ALLOWED_ESPACE_ID],
            },
            token=None,
        )

        self.assertEqual(response.status_code, 401)

    def test_requires_allowed_espace_ids_or_no_context(self) -> None:
        response = self.post(
            {"messages": [{"role": "user", "content": "Bonjour"}]}
        )

        self.assertEqual(response.status_code, 422)

        empty_scope = self.post(
            {
                "messages": [{"role": "user", "content": "Bonjour"}],
                "allowedEspaceIds": [],
            }
        )
        self.assertEqual(empty_scope.status_code, 422)

    def test_no_context_returns_fallback_without_calling_model(self) -> None:
        retriever = FakeContextRetriever()
        model = CapturingChatModel()
        response = self.post(
            {
                "messages": [{"role": "user", "content": "Quelle est la capitale du Pérou ?"}],
                "noContext": True,
            },
            model=model,
            retriever=retriever,
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(retriever.calls, 0)
        self.assertEqual(model.messages, [])
        self.assertEqual(
            response.json(),
            {"message": {"role": "model", "content": NO_CONTEXT_ANSWER}},
        )

    def test_no_passage_found_answers_with_uncertainty_without_calling_the_model(self) -> None:
        retriever = EmptyContextRetriever()
        model = CapturingChatModel()
        response = self.post(
            {
                "messages": [{"role": "user", "content": "Question hors corpus"}],
                "allowedEspaceIds": [ALLOWED_ESPACE_ID],
            },
            model=model,
            retriever=retriever,
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(model.messages, [])
        self.assertEqual(
            response.json(),
            {"message": {"role": "model", "content": NO_CONTEXT_ANSWER}},
        )
        self.assertEqual(model.messages, [])

    def test_requires_last_message_from_user(self) -> None:
        response = self.post(
            {
                "messages": [{"role": "model", "content": "Bonjour"}],
                "allowedEspaceIds": [ALLOWED_ESPACE_ID],
            }
        )

        self.assertEqual(response.status_code, 422)

    def test_maps_provider_errors_to_bad_gateway(self) -> None:
        async def override_send_message():
            yield SendMessage(FailingChatModel(), FakeContextRetriever())

        app.dependency_overrides[get_send_message] = override_send_message
        with TestClient(app, base_url="http://localhost") as client:
            response = client.post(
                "/chat",
                json={
                    "messages": [{"role": "user", "content": "Bonjour"}],
                    "allowedEspaceIds": [ALLOWED_ESPACE_ID],
                    "resourceIds": [RESOURCE_ID],
                },
                headers={"Authorization": f"Bearer {TOKEN}"},
            )

        self.assertEqual(response.status_code, 502)
        self.assertEqual(
            response.json()["detail"],
            "The chat model could not generate a response",
        )

    def test_retrieves_context_and_returns_references(self) -> None:
        model = CapturingChatModel()
        retriever = FakeContextRetriever()
        payload = {
            "messages": [{"role": "user", "content": "Quelle est la règle ?"}],
            "allowedEspaceIds": [ALLOWED_ESPACE_ID, OTHER_ESPACE_ID],
            "espaceId": ALLOWED_ESPACE_ID,
            "resourceIds": [RESOURCE_ID],
        }
        response = self.post(payload, model=model, retriever=retriever)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(retriever.query, "Quelle est la règle ?")
        self.assertEqual(
            retriever.allowed_espace_ids,
            (UUID(ALLOWED_ESPACE_ID), UUID(OTHER_ESPACE_ID)),
        )
        self.assertEqual(retriever.espace_id, UUID(ALLOWED_ESPACE_ID))
        self.assertEqual(retriever.resource_ids, (UUID(RESOURCE_ID),))
        self.assertIn("Texte pertinent", model.messages[-1].content)
        self.assertIn("fichier=Règlement.pdf", model.messages[-1].content)
        self.assertIn("par exemple [1] ou [1][3]", model.messages[-1].content)
        self.assertIn("n'utilisant que les numéros du contexte", model.messages[-1].content)
        self.assertEqual(
            response.json()["references"][0]["resourceId"],
            RESOURCE_ID,
        )
        self.assertEqual(response.json()["references"][0]["page"], 3)
        self.assertEqual(response.json()["references"][0]["nom"], "Règlement.pdf")

    def test_generates_an_optional_title_from_first_question(self) -> None:
        model = SequentialChatModel(["Réponse contextualisée", "Titre proposé"])
        response = self.post(
            {
                "messages": [
                    {"role": "user", "content": "Quelles sont les règles de stage ?"}
                ],
                "allowedEspaceIds": [ALLOWED_ESPACE_ID],
                "generateTitle": True,
            },
            model=model,
            retriever=FakeContextRetriever(),
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["title"], "Titre proposé")
        self.assertIn(
            "Quelles sont les règles de stage ?",
            model.messages[1][0].content,
        )
        self.assertIn("Réponds uniquement par le titre", model.messages[1][0].content)

    def test_keeps_only_cited_references_in_citation_order(self) -> None:
        retriever = TwoPassagesRetriever()
        response = self.post(
            {
                "messages": [{"role": "user", "content": "Question"}],
                "allowedEspaceIds": [ALLOWED_ESPACE_ID],
            },
            model=FixedAnswerChatModel("Les cours commencent à 8 h [2]. Fin à 17 h [2][9]."),
            retriever=retriever,
        )

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["message"]["content"], "Les cours commencent à 8 h [1]. Fin à 17 h [1].")
        self.assertEqual([r["page"] for r in body["references"]], [7])

    def test_an_answer_without_any_valid_citation_is_not_delivered(self) -> None:
        response = self.post(
            {
                "messages": [{"role": "user", "content": "Question"}],
                "allowedEspaceIds": [ALLOWED_ESPACE_ID],
            },
            model=FixedAnswerChatModel("Réponse inventée sans source [4]."),
            retriever=FakeContextRetriever(),
        )

        self.assertEqual(
            response.json(),
            {"message": {"role": "model", "content": NO_CONTEXT_ANSWER}},
        )

    def test_context_refusal_omits_references(self) -> None:
        for answer in (
            "Le contexte ne permet pas de répondre à cette question.",
            "Le contexte ne contient pas les informations nécessaires.",
            "Les données disponibles sont insuffisantes pour répondre.",
            "Je ne peux pas répondre avec les éléments fournis.",
            "Aucune information dans le contexte ne traite de ce sujet.",
            "Les éléments fournis ne permettent pas de répondre.",
        ):
            with self.subTest(answer=answer):
                response = self.post(
                    {
                        "messages": [{"role": "user", "content": "Question sans réponse ?"}],
                        "allowedEspaceIds": [ALLOWED_ESPACE_ID],
                    },
                    model=FixedAnswerChatModel(answer),
                    retriever=FakeContextRetriever(),
                )

                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json()["message"]["content"], answer)
                self.assertNotIn("references", response.json())


if __name__ == "__main__":
    unittest.main()
