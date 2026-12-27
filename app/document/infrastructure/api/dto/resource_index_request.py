import re
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, PositiveInt, field_validator

from app.document.application.use_cases.commands.register_indexing_request.register_indexing_request_input import (
    RegisterIndexingRequestInput,
)

MIME_TYPE_PATTERN = re.compile(r"^[a-z0-9][a-z0-9.+-]*/[a-z0-9][a-z0-9.+-]*$")


def to_camel(value: str) -> str:
    first, *rest = value.split("_")
    return first + "".join(part.capitalize() for part in rest)


class ResourceIndexRequest(BaseModel):
    """Corps du POST de NestJS : le document à indexer, avec son lien Supabase."""

    # "ignore" : un champ ajouté plus tard par NestJS ne doit pas faire échouer l'envoi.
    model_config = ConfigDict(
        alias_generator=to_camel, extra="ignore", populate_by_name=True
    )

    resource_id: UUID
    espace_id: UUID
    url: str = Field(min_length=1, max_length=2048) 
    # Version du DOCUMENT (gérée par NestJS). Avec resourceId, elle identifie la demande.
    version: PositiveInt = 1
    mime_type: str | None = Field(default=None, max_length=100)
    nom: str | None = Field(default=None, max_length=255)

    @field_validator("mime_type")
    @classmethod
    def mime_type_must_look_like_a_mime_type(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.split(";")[0].strip().lower()  # "Application/PDF; x=y" -> "application/pdf"
        if not MIME_TYPE_PATTERN.match(value):
            raise ValueError("mimeType must look like 'type/subtype'")
        return value

    def to_input(self) -> RegisterIndexingRequestInput:
        return RegisterIndexingRequestInput(
            resource_id=self.resource_id,
            espace_id=self.espace_id,
            source_url=self.url,
            document_version=self.version,
            mime_type=self.mime_type,
            nom=self.nom.strip() if self.nom else None,
        )
