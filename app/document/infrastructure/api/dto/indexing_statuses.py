from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.document.domain.entities.indexing_status import IndexingState, IndexingStatus
from app.document.infrastructure.api.dto.resource_index_request import to_camel


class IndexingStatusesRequest(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)

    resource_ids: list[UUID] = Field(min_length=1, max_length=200)


class IndexingStatusResponse(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)

    status: IndexingState
    version: int | None = None
    attempts: int = 0
    error: str | None = None

    @classmethod
    def from_entity(cls, status: IndexingStatus) -> "IndexingStatusResponse":
        return cls(
            status=status.status,
            version=status.version,
            attempts=status.attempts,
            error=status.error,
        )


class IndexingStatusesResponse(BaseModel):
    statuses: dict[UUID, IndexingStatusResponse]
