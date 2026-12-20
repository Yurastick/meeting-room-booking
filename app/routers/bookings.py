from datetime import datetime
from uuid import UUID

from fastapi import (
    APIRouter,
    Depends,
    Header,
    Query,
    Response,
    status,
)

from app.core.errors import BadRequestError
from app.models.booking import BookingStatus
from app.models.user import User
from app.routers.dependencies import (
    get_booking_service,
    get_current_user,
)
from app.schemas.booking import BookingCreate, BookingList, BookingResponse
from app.services.booking import BookingService

router = APIRouter(prefix="/bookings", tags=["bookings"])

ALLOWED_SORT_FIELDS = {"starts_at", "created_at"}


@router.post(
    "",
    response_model=BookingResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_booking(
    data: BookingCreate,
    response: Response,
    idempotency_key: UUID = Header(..., alias="Idempotency-Key"),
    current_user: User = Depends(get_current_user),
    service: BookingService = Depends(get_booking_service),
):
    booking = await service.create_booking(
        user_id=current_user.id,
        resource_id=data.resource_id,
        starts_at=data.starts_at,
        ends_at=data.ends_at,
        idempotency_key=str(idempotency_key),
        comment=data.comment,
    )

    response.headers["Location"] = f"/api/v1/bookings/{booking.id}"
    return booking


@router.get("", response_model=BookingList)
async def list_bookings(
    limit: int = Query(default=20, ge=1),
    offset: int = Query(default=0, ge=0),
    resource_id: int | None = None,
    booking_status: BookingStatus | None = Query(
        default=None,
        alias="status",
    ),
    date_from: datetime | None = Query(default=None, alias="from"),
    date_to: datetime | None = Query(default=None, alias="to"),
    sort: str = "starts_at",
    current_user: User = Depends(get_current_user),
    service: BookingService = Depends(get_booking_service),
):
    if sort not in ALLOWED_SORT_FIELDS | {f"-{field}" for field in ALLOWED_SORT_FIELDS}:
        raise BadRequestError(
            "Недопустимое значение параметра sort",
            field="sort",
            issue="enum",
        )

    if any(
        value is not None and value.utcoffset() is None
        for value in (date_from, date_to)
    ):
        raise BadRequestError("Укажите часовой пояс в from и to", field="from")

    if date_from is not None and date_to is not None and date_from >= date_to:
        raise BadRequestError(
            "Параметр from должен быть раньше to",
            field="from",
        )

    limit = min(limit, 100)

    # Одно правило для всех ролей: в списке только свои брони.
    items, total = await service.list_bookings(
        limit=limit,
        offset=offset,
        owner_id=current_user.id,
        resource_id=resource_id,
        booking_status=booking_status,
        date_from=date_from,
        date_to=date_to,
        sort=sort,
    )

    return {
        "data": items,
        "pagination": {
            "total": total,
            "limit": limit,
            "offset": offset,
            "has_more": offset + len(items) < total,
        },
    }


@router.get("/{booking_id}", response_model=BookingResponse)
async def get_booking(
    booking_id: int,
    current_user: User = Depends(get_current_user),
    service: BookingService = Depends(get_booking_service),
):
    return await service.get_by_id(booking_id, current_user.id)


@router.post("/{booking_id}/confirm", response_model=BookingResponse)
async def confirm_booking(
    booking_id: int,
    current_user: User = Depends(get_current_user),
    service: BookingService = Depends(get_booking_service),
):
    return await service.confirm_booking(booking_id, current_user.id)


@router.post("/{booking_id}/cancel", response_model=BookingResponse)
async def cancel_booking(
    booking_id: int,
    current_user: User = Depends(get_current_user),
    service: BookingService = Depends(get_booking_service),
):
    return await service.cancel_booking(booking_id, current_user.id)
