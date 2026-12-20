"""
Фоновая отмена неподтверждённых броней.

Задача поднимается в lifespan приложения и там же корректно останавливается:
её отменяют и дожидаются завершения, поэтому в логах нет
"Task was destroyed but it is pending".
"""

import asyncio
import logging
from datetime import UTC, datetime, timedelta

from app.db.session import AsyncSessionLocal
from app.repositories.unit_of_work import UnitOfWork
from app.services.booking import PENDING_TTL_MINUTES

logger = logging.getLogger(__name__)

CHECK_INTERVAL_SECONDS = 5.0


class BookingCleanupService:
    def __init__(self, uow: UnitOfWork) -> None:
        self.uow = uow
        self.bookings = uow.bookings

    async def cancel_expired(self) -> int:
        """Отменяет pending-брони старше PENDING_TTL_MINUTES."""
        deadline = datetime.now(UTC) - timedelta(minutes=PENDING_TTL_MINUTES)

        cancelled = await self.bookings.cancel_expired_pending(deadline)
        await self.uow.commit()
        return cancelled


async def booking_cleanup_worker(
    interval_seconds: float = CHECK_INTERVAL_SECONDS,
) -> None:
    while True:
        try:
            async with AsyncSessionLocal() as session:
                cancelled = await BookingCleanupService(
                    UnitOfWork(session)
                ).cancel_expired()

                if cancelled:
                    logger.info("Автоматически отменено бронирований: %s", cancelled)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Ошибка фоновой очистки бронирований")

        await asyncio.sleep(interval_seconds)
