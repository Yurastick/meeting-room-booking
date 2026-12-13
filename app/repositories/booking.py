
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.booking import Booking, BookingStatus


class BookingRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def get_by_id(self, booking_id: int) -> Booking | None:
        result = await self.session.execute(
            select(Booking).where(Booking.id == booking_id)
        )
        return result.scalar_one_or_none()

    async def get_by_idempotency_key(
        self,
        user_id: int,
        idempotency_key: str,
    ) -> Booking | None:
        result = await self.session.execute(
            select(Booking).where(
                Booking.user_id == user_id,
                Booking.idempotency_key == idempotency_key,
            )
        )
        return result.scalar_one_or_none()

    async def count_active_by_user(self, user_id: int) -> int:
        result = await self.session.execute(
            select(func.count(Booking.id)).where(
                Booking.user_id == user_id,
                Booking.status.in_([
                    BookingStatus.PENDING,
                    BookingStatus.CONFIRMED,
                ]),
            )
        )
        return result.scalar_one()

    async def create(self, booking: Booking) -> Booking:
        self.session.add(booking)
        await self.session.flush()
        await self.session.refresh(booking)
        return booking

    async def list_bookings(
        self,
        limit: int,
        offset: int,
        resource_id: int | None = None,
        booking_status: BookingStatus | None = None,
        date_from: datetime | None = None,
        date_to: datetime | None = None,
        sort: str = "starts_at",
    ) -> tuple[list[Booking], int]:
        query = select(Booking)
        count_query = select(func.count(Booking.id))

        if resource_id is not None:
            query = query.where(Booking.resource_id == resource_id)
            count_query = count_query.where(
                Booking.resource_id == resource_id
            )

        if booking_status is not None:
            query = query.where(Booking.status == booking_status)
            count_query = count_query.where(
                Booking.status == booking_status
            )

        if date_from is not None:
            query = query.where(Booking.starts_at >= date_from)
            count_query = count_query.where(
                Booking.starts_at >= date_from
            )

        if date_to is not None:
            query = query.where(Booking.starts_at < date_to)
            count_query = count_query.where(
                Booking.starts_at < date_to
            )

        sort_field = sort.lstrip("-")
        order_column = (
            Booking.created_at
            if sort_field == "created_at"
            else Booking.starts_at
        )

        query = query.order_by(
            order_column.desc()
            if sort.startswith("-")
            else order_column.asc()
        )

        result = await self.session.execute(
            query.offset(offset).limit(limit)
        )
        count_result = await self.session.execute(count_query)

        return list(result.scalars().all()), count_result.scalar_one()

    async def get_expired_pending(
        self,
        expiration_time: datetime,
    ) -> list[Booking]:
        result = await self.session.execute(
            select(Booking).where(
                Booking.status == BookingStatus.PENDING,
                Booking.created_at <= expiration_time,
            )
        )
        return list(result.scalars().all())
