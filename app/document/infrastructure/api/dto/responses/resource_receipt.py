from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, PositiveInt


class ResourceReceipt(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    resource_id: UUID = Field(alias="resourceId")
    version: PositiveInt
    status: Literal["accepted", "duplicate"]
