import unittest
from uuid import UUID, uuid4

from app.document.domain.entities.indexing_request import IndexingRequest
from app.document.domain.exceptions.indexing_errors import InvalidSourceUrl
from app.document.domain.services.source_url_policy import SourceUrlPolicy

RESOURCE, ESPACE = uuid4(), uuid4()
HOST = "example.supabase.co"
GOOD = f"https://{HOST}/storage/v1/object/sign/docs/a.pdf?token=secret"


class IndexingRequestTests(unittest.TestCase):
    def test_id_depends_only_on_resource_and_version(self) -> None:
        first = IndexingRequest.create(RESOURCE, ESPACE, GOOD, 1)
        again = IndexingRequest.create(RESOURCE, ESPACE, GOOD + "2", 1)
        next_version = IndexingRequest.create(RESOURCE, ESPACE, GOOD, 2)
        other_resource = IndexingRequest.create(uuid4(), ESPACE, GOOD, 1)

        self.assertIsInstance(first.id, UUID)
        self.assertEqual(first.id, again.id)  # nouveau lien, même demande
        self.assertNotEqual(first.id, next_version.id)
        self.assertNotEqual(first.id, other_resource.id)

    def test_source_location_drops_token_and_fragment(self) -> None:
        request = IndexingRequest.create(RESOURCE, ESPACE, GOOD + "#frag")
        self.assertEqual(
            request.source_location,
            f"https://{HOST}/storage/v1/object/sign/docs/a.pdf",
        )


class SourceUrlPolicyTests(unittest.TestCase):
    policy = SourceUrlPolicy(frozenset({HOST}))

    def test_accepts_supabase_object_links(self) -> None:
        for path in ("sign/docs/a.pdf?token=x", "public/docs/a.pdf"):
            self.policy.validate(f"https://{HOST}/storage/v1/object/{path}")
        self.policy.validate(f"https://{HOST.upper()}:443/storage/v1/object/public/a.pdf")

    def test_rejects_everything_else(self) -> None:
        for url in (
            f"http://{HOST}/storage/v1/object/public/a.pdf",  # pas HTTPS
            "https://evil.example.com/storage/v1/object/public/a.pdf",  # autre hôte
            f"https://{HOST}.evil.com/storage/v1/object/public/a.pdf",
            f"https://user:pw@{HOST}/storage/v1/object/public/a.pdf",
            f"https://{HOST}:8443/storage/v1/object/public/a.pdf",
            f"https://{HOST}/rest/v1/table",  # pas un objet de stockage
            f"https://{HOST}/storage/v1/object/../../admin",
            "https://169.254.169.254/storage/v1/object/public/a.pdf",
            f"https://{HOST}:notaport/storage/v1/object/public/a.pdf",
            "not a url",
            "",
        ):
            with self.subTest(url=url), self.assertRaises(InvalidSourceUrl):
                self.policy.validate(url)

    def test_empty_allow_list_refuses_everything(self) -> None:
        with self.assertRaises(InvalidSourceUrl):
            SourceUrlPolicy(frozenset()).validate(GOOD)

    def test_local_upload_urls_require_explicit_permission(self) -> None:
        url = f"local:///{uuid4()}"
        with self.assertRaises(InvalidSourceUrl):
            SourceUrlPolicy(frozenset()).validate(url)

        SourceUrlPolicy(frozenset(), allow_local_uploads=True).validate(url)


if __name__ == "__main__":
    unittest.main()
