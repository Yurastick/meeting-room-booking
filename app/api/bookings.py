
from datetime import datetime
from uuid import UUID

from fastapi import (
    APIRouter,
    Depends,
    Header,
    HTTPException,
    Query,
    Response,
    status,
)
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_current_user, get_db
from app.models.user import User
from app.models.booking import BookingStatus
from app.schemas.booking import BookingCreate, BookingResponse, BookingList
from app.services.booking import (
    BookingService,
    BookingNotFoundError,
    BookingForbiddenError,
    InvalidBookingStateError,
    ResourceNotFoundError,
    ResourceInactiveError,
    BookingValidationError,
    BookingLimitError,
    IdempotencyMismatchError,
    SlotTakenError,
)

router = APIRouter(prefix="/bookings", tags=["bookings"])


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
    session: AsyncSession = Depends(get_db),
):
    service = BookingService(session)

    try:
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

    except ResourceNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ResourceInactiveError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except BookingValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    except BookingLimitError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except IdempotencyMismatchError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except SlotTakenError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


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
    session: AsyncSession = Depends(get_db),
):
    limit = min(limit, 100)

    if sort.lstrip("-") not in {"starts_at", "created_at"}:
        raise HTTPException(
            status_code=400,
            detail="Недопустимое значение sort",
        )

    if date_from and date_to and date_from >= date_to:
        raise HTTPException(
            status_code=400,
            detail="from должен быть раньше to",
        )

    service = BookingService(session)

    items, total = await service.bookings.list_bookings(
        limit=limit,
        offset=offset,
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
    session: AsyncSession = Depends(get_db),
):
    service = BookingService(session)

    try:
        return await service.get_by_id(booking_id, current_user.id)
    except BookingNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except BookingForbiddenError as exc:
        raise HTTPException(status_code=403, detail=str(exc))


@router.post(
    "/{booking_id}/confirm",
    response_model=BookingResponse,
)
async def confirm_booking(
    booking_id: int,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    service = BookingService(session)

    try:
        return await service.confirm_booking(booking_id, current_user.id)
    except BookingNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except BookingForbiddenError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except InvalidBookingStateError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@router.post(
    "/{booking_id}/cancel",
    response_model=BookingResponse,
)
async def cancel_booking(
    booking_id: int,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    service = BookingService(session)

    try:
        return await service.cancel_booking(booking_id, current_user.id)
    except BookingNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except BookingForbiddenError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except InvalidBookingStateError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
