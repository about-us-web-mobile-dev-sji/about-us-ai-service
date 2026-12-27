from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.chat.domain.entities.chat_reference import ChatReference


class ChatReferenceResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    resource_id: UUID = Field(alias="resourceId")
    espace_id: UUID = Field(alias="espaceId")
    version: int
    page: int
    text: str
    boxes: list[list[float]] = Field(default_factory=list)
    nom: str | None = None

    @classmethod
    def from_entity(cls, reference: ChatReference) -> "ChatReferenceResponse":
        return cls(
            resourceId=reference.resource_id,
            espaceId=reference.espace_id,
            version=reference.version,
            page=reference.page,
            text=reference.text,
            boxes=[list(box) for box in reference.boxes],
            nom=reference.nom,
        )
