import unittest
from uuid import UUID

from pydantic import ValidationError

from app.document.infrastructure.api.dto.resource_index_request import (
    ResourceIndexRequest,
)

URL = "https://example.supabase.co/storage/v1/object/sign/docs/a.pdf?token=abc"


def body(**overrides) -> dict:
    data = {
        "resourceId": "3136fc2f-cbc4-40df-a13c-d9aab176f22b",
        "espaceId": "b64a6339-82a9-4caa-a43f-7e369c209c82",
        "url": URL,
    }
    data.update(overrides)
    return data


class ResourceIndexRequestTests(unittest.TestCase):
    def test_maps_to_use_case_input(self) -> None:
        data = ResourceIndexRequest.model_validate(body()).to_input()
        self.assertEqual(data.resource_id, UUID("3136fc2f-cbc4-40df-a13c-d9aab176f22b"))
        self.assertEqual(data.source_url, URL)

    def test_version_and_mime_type_are_optional(self) -> None:
        data = ResourceIndexRequest.model_validate(body()).to_input()
        self.assertEqual(data.document_version, 1)
        self.assertIsNone(data.mime_type)

    def test_version_and_mime_type_are_read(self) -> None:
        data = ResourceIndexRequest.model_validate(
            body(version=3, mimeType="Application/PDF; charset=binary")
        ).to_input()
        self.assertEqual(data.document_version, 3)
        self.assertEqual(data.mime_type, "application/pdf")

    def test_reads_file_name_for_references(self) -> None:
        data = ResourceIndexRequest.model_validate(
            body(nom="  Règlement.pdf  ")
        ).to_input()
        self.assertEqual(data.nom, "Règlement.pdf")

    def test_ignores_unknown_fields(self) -> None:
        ResourceIndexRequest.model_validate(body(nom="Règlement", taille=12))

    def test_rejects_invalid_values(self) -> None:
        for overrides in (
            {"mimeType": "pdf"},
            {"mimeType": ""},
            {"version": 0},
            {"url": ""},
            {"url": "x" * 2049},
            {"resourceId": "not-a-uuid"},
        ):
            with self.subTest(overrides=overrides), self.assertRaises(ValidationError):
                ResourceIndexRequest.model_validate(body(**overrides))

    def test_rejects_missing_url(self) -> None:
        data = body()
        del data["url"]
        with self.assertRaises(ValidationError):
            ResourceIndexRequest.model_validate(data)


if __name__ == "__main__":
    unittest.main()
