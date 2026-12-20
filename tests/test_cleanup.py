"""
Интеграционный тест фоновой отмены: pending-бронь старше 15 минут
отменяется тем же сервисом, который запускает воркер.

Нужен доступ к базе того же сервиса (DATABASE_URL из .env/окружения).
Если его нет — тест пропускается, остальные тесты не страдают.
"""

from datetime import UTC, datetime, timedelta

import pytest

from tests.conftest import idem, slot

try:
    from sqlalchemy import text

    from app.db.session import AsyncSessionLocal
    from app.services.booking_cleanup import BookingCleanupService
except Exception:  # нет DATABASE_URL / .env
    AsyncSessionLocal = None

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(
        AsyncSessionLocal is None,
        reason="нужен DATABASE_URL или .env для интеграционного теста",
    ),
]


async def test_expired_pending_booking_is_cancelled(alice, resource):
    created = await alice.post("/bookings", json=slot(resource["id"]), headers=idem())
    assert created.status_code == 201, created.text
    booking_id = created.json()["id"]

    async with AsyncSessionLocal() as session:
        # состариваем бронь на 16 минут — как будто она ждёт подтверждения
        await session.execute(
            text("UPDATE bookings SET created_at = :moment WHERE id = :booking_id"),
            {
                "moment": datetime.now(UTC) - timedelta(minutes=16),
                "booking_id": booking_id,
            },
        )
        await session.commit()

        cancelled = await BookingCleanupService(session).cancel_expired()

    assert cancelled >= 1

    fetched = await alice.get(f"/bookings/{booking_id}")
    assert fetched.status_code == 200
    assert fetched.json()["status"] == "cancelled"
