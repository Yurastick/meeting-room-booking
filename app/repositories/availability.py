from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.booking import Booking, BookingStatus
from app.models.resource import Resource


class AvailabilityRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def get_resource(self, resource_id: int) -> Resource | None:
        result = await self.session.execute(
            select(Resource).where(Resource.id == resource_id)
        )
        return result.scalar_one_or_none()

    async def get_active_bookings(
        self,
        resource_id: int,
        day_start: datetime,
        day_end: datetime,
    ) -> list[Booking]:
        result = await self.session.execute(
            select(Booking)
            .where(
                Booking.resource_id == resource_id,
                Booking.status.in_(
                    [
                        BookingStatus.PENDING,
                        BookingStatus.CONFIRMED,
                    ]
                ),
                Booking.starts_at < day_end,
                Booking.ends_at > day_start,
            )
            .order_by(Booking.starts_at)
        )
        return list(result.scalars().all())
