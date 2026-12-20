"""Проверка реально запущенного фонового воркера через HTTP и тестовую БД."""

import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.config import settings
from tests.conftest import idem, slot

pytestmark = pytest.mark.asyncio


async def test_expired_pending_booking_is_cancelled(alice, resource):
    created = await alice.post("/bookings", json=slot(resource["id"]), headers=idem())
    assert created.status_code == 201, created.text
    booking_id = created.json()["id"]

    # Только тестовая БД, подключение указано в README.
    engine = create_async_engine(settings.database_url)
    try:
        async with engine.begin() as connection:
            await connection.execute(
                text("UPDATE bookings SET created_at = :moment WHERE id = :booking_id"),
                {
                    "moment": datetime.now(UTC) - timedelta(minutes=16),
                    "booking_id": booking_id,
                },
            )
    finally:
        await engine.dispose()

    # Не вызываем очистку вручную — ждём lifespan-воркер приложения.
    for _ in range(30):
        fetched = await alice.get(f"/bookings/{booking_id}")
        assert fetched.status_code == 200
        if fetched.json()["status"] == "cancelled":
            return
        await asyncio.sleep(0.5)
    pytest.fail("Фоновый воркер не отменил просроченную бронь")
