import unittest
from types import SimpleNamespace
from uuid import UUID

from sqlalchemy.dialects import postgresql

from app.chat.infrastructure.persistence.sqlalchemy_chat_context_retriever import (
    SqlAlchemyChatContextRetriever,
    reciprocal_rank_fusion,
)
from app.document.infrastructure.persistence.orm.document import Document

ALLOWED_A = UUID("b64a6339-82a9-4caa-a43f-7e369c209c82")
ALLOWED_B = UUID("c7f3d2a1-4b5e-4c6d-8a9f-0e1d2c3b4a5e")
OUTSIDE = UUID("d5c6dd9f-6bf9-4a1c-8df7-9b4d2e8ac123")
RESOURCE_IN = UUID("3136fc2f-cbc4-40df-a13c-d9aab176f22b")
RESOURCE_OUT = UUID("6f0e3c9a-2d4b-4e1f-9a3c-7b8d0e1f2a3b")


def where_sql(statement) -> str:
    return str(
        statement.whereclause.compile(
            dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}
        )
    )


class FakeResult:
    def __init__(self, rows=()):
        self._rows = rows

    def all(self):
        return self._rows

    def scalars(self):
        return self


class FakeSession:
    def __init__(self, *, allowed_resource_ids=(), chunk_rows=()):
        self.statements = []
        self.allowed_resource_ids = allowed_resource_ids
        self.chunk_rows = chunk_rows

    async def execute(self, statement):
        self.statements.append(statement)
        if len(statement.selected_columns) == 1:
            return FakeResult(self.allowed_resource_ids)
        return FakeResult(self.chunk_rows)


class FakeEmbedder:
    def __init__(self):
        self.calls = 0

    async def embed_query(self, query: str):
        self.calls += 1
        return [0.1, 0.2]


class SqlAlchemyChatContextRetrieverTests(unittest.TestCase):
    def test_applies_allowed_espace_ids_to_the_query(self):
        session = FakeSession(
            chunk_rows=[
                SimpleNamespace(
                    resource_id=RESOURCE_IN,
                    espace_id=ALLOWED_A,
                    version=2,
                    nom="Règlement.pdf",
                    page_number=3,
                    text="Texte autorisé",
                    boxes=[[0.1, 0.2, 0.8, 0.3]],
                )
            ]
        )
        embedder = FakeEmbedder()
        retriever = SqlAlchemyChatContextRetriever(session, embedder)

        references = await_result(
            retriever.retrieve(
                "Question", allowed_espace_ids=(ALLOWED_A, ALLOWED_B)
            )
        )

        self.assertEqual(len(references), 1)
        self.assertEqual(references[0].espace_id, ALLOWED_A)
        self.assertEqual(references[0].nom, "Règlement.pdf")
        self.assertEqual(references[0].text, "Texte autorisé")
        self.assertEqual(embedder.calls, 1)
        # Recherche vectorielle puis lexicale, chacune filtrée par le périmètre.
        self.assertEqual(len(session.statements), 2)
        for statement in session.statements:
            self.assertIn(
                f"document.espace_id IN ('{ALLOWED_A}', '{ALLOWED_B}')",
                where_sql(statement),
            )
        lexical = " ".join(
            str(session.statements[1].compile(dialect=postgresql.dialect())).split()
        )
        self.assertIn("to_tsvector('french'::regconfig, chunk.text) @@ websearch_to_tsquery", lexical)
        self.assertIn("ORDER BY ts_rank_cd(", lexical)
        self.assertIn(
            "document.version = (SELECT max(document_1.version) AS max_1 FROM document AS document_1 "
            "WHERE document_1.resource_id = document.resource_id)",
            lexical,
        )
        full_sql = " ".join(
            str(session.statements[0].compile(dialect=postgresql.dialect())).split()
        )
        # Une ressource supprimée n'est jamais récupérée (sous-requête corrélée).
        self.assertIn(
            "NOT (EXISTS (SELECT * FROM deleted_resource "
            "WHERE deleted_resource.resource_id = document.resource_id))",
            full_sql,
        )

    def test_returns_no_context_when_espace_id_is_outside_scope(self):
        session = FakeSession()
        embedder = FakeEmbedder()
        retriever = SqlAlchemyChatContextRetriever(session, embedder)

        references = await_result(
            retriever.retrieve(
                "Question", allowed_espace_ids=(ALLOWED_A,), espace_id=OUTSIDE
            )
        )

        self.assertEqual(references, ())
        self.assertEqual(embedder.calls, 0)
        self.assertEqual(session.statements, [])

    def test_returns_no_context_when_any_resource_id_is_outside_scope(self):
        session = FakeSession(allowed_resource_ids=[RESOURCE_IN])
        embedder = FakeEmbedder()
        retriever = SqlAlchemyChatContextRetriever(session, embedder)

        references = await_result(
            retriever.retrieve(
                "Question",
                allowed_espace_ids=(ALLOWED_A,),
                resource_ids=(RESOURCE_IN, RESOURCE_OUT),
            )
        )

        self.assertEqual(references, ())
        self.assertEqual(embedder.calls, 0)
        self.assertEqual(len(session.statements), 1)
        self.assertIn(
            f"document.espace_id IN ('{ALLOWED_A}')",
            where_sql(session.statements[0]),
        )
        self.assertIn(str(Document.resource_id.name), where_sql(session.statements[0]))

    def test_intersects_allowed_espaces_espace_id_and_resource_ids(self):
        session = FakeSession(allowed_resource_ids=[RESOURCE_IN])
        embedder = FakeEmbedder()
        retriever = SqlAlchemyChatContextRetriever(session, embedder)

        await_result(
            retriever.retrieve(
                "Question",
                allowed_espace_ids=(ALLOWED_A, ALLOWED_B),
                espace_id=ALLOWED_A,
                resource_ids=(RESOURCE_IN,),
            )
        )

        self.assertEqual(embedder.calls, 1)
        self.assertEqual(len(session.statements), 3)
        for statement in session.statements[1:]:
            main_where = where_sql(statement)
            self.assertIn(
                f"document.espace_id IN ('{ALLOWED_A}', '{ALLOWED_B}')", main_where
            )
            self.assertIn(f"document.espace_id = '{ALLOWED_A}'", main_where)
            self.assertIn(f"document.resource_id IN ('{RESOURCE_IN}')", main_where)

    def test_vector_search_keeps_only_passages_under_the_max_distance(self):
        session = FakeSession()
        retriever = SqlAlchemyChatContextRetriever(session, FakeEmbedder(), max_distance=0.4)

        await_result(retriever.retrieve("pokemon", allowed_espace_ids=(ALLOWED_A,)))

        vector, lexical = (where_sql(statement) for statement in session.statements)
        self.assertIn("chunk.embedding <=> '[0.1,0.2]') <= 0.4", vector)
        # La recherche plein texte n'a pas de seuil : un mot exact reste trouvé.
        self.assertNotIn("<=>", lexical)

    def test_no_max_distance_when_documents_are_chosen(self):
        session = FakeSession(allowed_resource_ids=[RESOURCE_IN])
        retriever = SqlAlchemyChatContextRetriever(session, FakeEmbedder(), max_distance=0.4)

        await_result(
            retriever.retrieve(
                "Résume ce document",
                allowed_espace_ids=(ALLOWED_A,),
                resource_ids=(RESOURCE_IN,),
            )
        )

        self.assertNotIn("<= 0.4", where_sql(session.statements[1]))

    def test_max_distance_none_disables_the_threshold(self):
        session = FakeSession()
        retriever = SqlAlchemyChatContextRetriever(session, FakeEmbedder(), max_distance=None)

        await_result(retriever.retrieve("pokemon", allowed_espace_ids=(ALLOWED_A,)))

        self.assertNotIn("<=>", where_sql(session.statements[0]))

    def test_fails_closed_on_empty_scope(self):
        retriever = SqlAlchemyChatContextRetriever(FakeSession(), FakeEmbedder())

        with self.assertRaises(ValueError):
            await_result(retriever.retrieve("Question", allowed_espace_ids=()))


class ReciprocalRankFusionTests(unittest.TestCase):
    def passage(self, name: str):
        return SimpleNamespace(id=name, resource_id=RESOURCE_IN, page_number=1, text=name)

    def test_a_passage_found_by_both_searches_comes_first(self):
        a, b, c, d = (self.passage(name) for name in "abcd")

        fused = reciprocal_rank_fusion([a, b, c], [d, c])

        self.assertEqual([row.id for row in fused], ["c", "a", "d", "b"])

    def test_keeps_a_single_ranking_in_order(self):
        rows = [self.passage(name) for name in "xyz"]

        self.assertEqual(reciprocal_rank_fusion(rows, []), rows)


def await_result(coroutine):
    import asyncio

    return asyncio.run(coroutine)


if __name__ == "__main__":
    unittest.main()
