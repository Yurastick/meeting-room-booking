
import asyncio
import logging

from app.db.session import AsyncSessionLocal
from app.services.booking import BookingService

logger = logging.getLogger(__name__)


async def booking_cleanup_worker():
    while True:
        try:
            async with AsyncSessionLocal() as session:
                service = BookingService(session)
                cancelled_count = await service.cancel_expired_bookings()

                if cancelled_count:
                    logger.info(
                        "Автоматически отменено бронирований: %s",
                        cancelled_count,
                    )

        except asyncio.CancelledError:
            raise

        except Exception:
            logger.exception(
                "Ошибка фоновой очистки бронирований"
            )

        await asyncio.sleep(60)
