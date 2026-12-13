"""
Фоновая отмена неподтверждённых броней.

Задача поднимается в lifespan приложения и там же корректно останавливается:
её отменяют и дожидаются завершения, поэтому в логах нет
"Task was destroyed but it is pending".
"""

import asyncio
import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import AsyncSessionLocal
from app.models.booking import BookingStatus
from app.repositories.booking import BookingRepository
from app.services.booking import PENDING_TTL_MINUTES


logger = logging.getLogger(__name__)

CHECK_INTERVAL_SECONDS = 30.0


class BookingCleanupService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.bookings = BookingRepository(session)

    async def cancel_expired(self) -> int:
        """Отменяет pending-брони старше PENDING_TTL_MINUTES."""
        deadline = datetime.now(timezone.utc) - timedelta(
            minutes=PENDING_TTL_MINUTES
        )

        expired = await self.bookings.get_expired_pending(deadline)

        for booking in expired:
            booking.status = BookingStatus.CANCELLED

        if expired:
            await self.session.commit()

        return len(expired)


async def booking_cleanup_worker(
    interval_seconds: float = CHECK_INTERVAL_SECONDS,
) -> None:
    while True:
        try:
            async with AsyncSessionLocal() as session:
                cancelled = await BookingCleanupService(
                    session
                ).cancel_expired()

                if cancelled:
                    logger.info(
                        "Автоматически отменено бронирований: %s", cancelled
                    )
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Ошибка фоновой очистки бронирований")

        await asyncio.sleep(interval_seconds)