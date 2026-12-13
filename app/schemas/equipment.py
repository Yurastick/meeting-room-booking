from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.common import Pagination


class EquipmentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=80)


class EquipmentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    created_at: datetime


class EquipmentList(BaseModel):
    data: list[EquipmentResponse]
    pagination: Pagination


class AttachEquipmentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    equipment_id: int = Field(ge=1)
