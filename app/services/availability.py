from datetime import date, datetime, time, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import service_tz
from app.core.errors import ResourceNotFoundError
from app.repositories.availability import AvailabilityRepository


class AvailabilityService:
    """
    Свободные интервалы переговорки на дату.

    Сутки трактуются в часовом поясе сервиса (``settings.timezone``) — в том же,
    в котором проверяется день календаря при создании брони. Так «2026-12-21
    01:00+03:00» относится к 21 декабря и для календаря, и для availability.
    """

    def __init__(self, session: AsyncSession) -> None:
        self.repository = AvailabilityRepository(session)

    async def get_availability(
        self,
        resource_id: int,
        selected_date: date,
    ) -> dict:
        resource = await self.repository.get_resource(resource_id)

        if resource is None:
            raise ResourceNotFoundError("Переговорка не найдена")

        tz = service_tz()
        day_start = datetime.combine(selected_date, time.min, tzinfo=tz)
        day_end = day_start + timedelta(days=1)

        bookings = await self.repository.get_active_bookings(
            resource_id,
            day_start,
            day_end,
        )

        slots = []
        current_start = day_start

        for booking in bookings:
            booking_start = max(booking.starts_at, day_start)
            booking_end = min(booking.ends_at, day_end)

            if booking_start > current_start:
                slots.append({"starts_at": current_start, "ends_at": booking_start})

            if booking_end > current_start:
                current_start = booking_end

        if current_start < day_end:
            slots.append({"starts_at": current_start, "ends_at": day_end})

        return {
            "resource_id": resource_id,
            "date": selected_date,
            "slots": slots,
        }
