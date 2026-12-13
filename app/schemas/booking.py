
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class BookingCreate(BaseModel):
    resource_id: int = Field(ge=1)
    starts_at: datetime
    ends_at: datetime
    comment: str | None = Field(default=None, max_length=500)


class BookingResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    resource_id: int
    user_id: int
    starts_at: datetime
    ends_at: datetime
    status: str
    comment: str | None
    created_at: datetime
    calendar_data_stale: bool = False


class BookingPagination(BaseModel):
    total: int
    limit: int
    offset: int
    has_more: bool


class BookingList(BaseModel):
    data: list[BookingResponse]
    pagination: BookingPagination
