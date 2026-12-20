"""
Собственные тесты ядра: то, что не покрыто приёмочным комплектом
или покрыто только по коду ответа.

Запуск:
    BASE_URL=http://localhost:8000/api/v1 pytest tests/test_core_extra.py -v
"""

from __future__ import annotations

import asyncio
from datetime import UTC, date, datetime, timedelta
from datetime import time as dtime
from uuid import uuid4

import pytest

from tests.conftest import MSK, idem, next_working_day, slot

pytestmark = pytest.mark.asyncio


async def test_active_booking_limit_is_per_employee(bob, admin):
    """
    Пять активных броней сотрудника — предел, шестая отклоняется в любой комнате.

    """
    rooms = []
    for index in range(6):
        response = await admin.post(
            "/resources",
            json={"name": f"limit-{index}-{uuid4().hex[:6]}", "capacity": 4},
        )
        assert response.status_code == 201, response.text
        rooms.append(response.json()["id"])

    for index in range(5):
        created = await bob.post(
            "/bookings",
            json=slot(rooms[index], hour=9 + index),
            headers=idem(),
        )
        assert created.status_code == 201, created.text

    sixth = await bob.post("/bookings", json=slot(rooms[5], hour=15), headers=idem())

    assert sixth.status_code == 409
    assert sixth.json()["error"]["code"] == "BOOKING_LIMIT_REACHED"


async def test_calendar_outage_marks_booking_as_stale(alice, booking_payload, calendar):
    await calendar("fail")

    response = await alice.post("/bookings", json=booking_payload, headers=idem())

    assert response.status_code == 201, response.text
    assert response.json()["calendar_data_stale"] is True


async def test_validation_details_point_to_field(alice, resource):
    payload = slot(resource["id"])
    payload["ends_at"] = payload["starts_at"]

    response = await alice.post("/bookings", json=payload, headers=idem())
    assert response.status_code == 422

    details = response.json()["error"]["details"]
    assert details
    assert details[0]["field"] == "ends_at"
    assert details[0]["issue"] == "business_rule"
    assert details[0]["message"]


async def test_non_working_day_has_dedicated_code(alice, resource):
    day = date.today() + timedelta(days=1)
    while day.weekday() != 6:
        day += timedelta(days=1)

    response = await alice.post(
        "/bookings", json=slot(resource["id"], day=day), headers=idem()
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "NON_WORKING_DAY"


async def test_equipment_filter_missing_equipment_is_404(alice):
    response = await alice.get("/equipment/99999999/resources")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_FOUND"


async def test_sort_by_created_at_desc(alice, resource):
    for hour in (9, 10):
        created = await alice.post(
            "/bookings", json=slot(resource["id"], hour=hour), headers=idem()
        )
        assert created.status_code == 201, created.text

    response = await alice.get(
        "/bookings",
        params={"resource_id": resource["id"], "sort": "-created_at"},
    )

    assert response.status_code == 200
    created_at = [item["created_at"] for item in response.json()["data"]]
    assert created_at == sorted(created_at, reverse=True)


async def test_booking_on_past_date_is_rejected_with_field(alice, resource):
    day = date.today() - timedelta(days=1)
    payload = slot(resource["id"], day=day)

    response = await alice.post("/bookings", json=payload, headers=idem())

    assert response.status_code == 422
    assert response.json()["error"]["details"][0]["field"] == "starts_at"


async def test_employee_sees_only_own_bookings(alice, bob, admin, resource):
    """Правило одно для всех ролей: в списке только свои брони, чужую не прочитать."""
    created = await alice.post("/bookings", json=slot(resource["id"]), headers=idem())
    assert created.status_code == 201, created.text
    booking_id = created.json()["id"]

    own = await alice.get("/bookings", params={"resource_id": resource["id"]})
    assert own.json()["pagination"]["total"] == 1

    for other in (bob, admin):
        foreign = await other.get("/bookings", params={"resource_id": resource["id"]})
        assert foreign.json()["pagination"]["total"] == 0, (
            "Чужую бронь не должно быть видно в списке"
        )

        denied = await other.get(f"/bookings/{booking_id}")
        assert denied.status_code == 403
        assert denied.json()["error"]["code"] == "FORBIDDEN"


async def test_same_instant_in_different_offsets_is_same_operation(alice, resource):
    """
    Один и тот же момент в +03:00 и в UTC — одна операция:
    повтор с тем же Idempotency-Key возвращает ту же бронь, а не 409.
    """
    day = next_working_day()
    msk = datetime.combine(day, dtime(10, 0), tzinfo=MSK)
    utc = msk.astimezone(UTC)
    headers = {"Idempotency-Key": str(uuid4())}

    first = await alice.post(
        "/bookings",
        json={
            "resource_id": resource["id"],
            "starts_at": msk.isoformat(),
            "ends_at": (msk + timedelta(hours=1)).isoformat(),
        },
        headers=headers,
    )
    assert first.status_code == 201, first.text

    second = await alice.post(
        "/bookings",
        json={
            "resource_id": resource["id"],
            "starts_at": utc.isoformat(),
            "ends_at": (utc + timedelta(hours=1)).isoformat(),
        },
        headers=headers,
    )

    assert second.status_code == 201, second.text
    assert second.json()["id"] == first.json()["id"]


async def test_availability_day_matches_calendar_day(alice, resource):
    """
    Сутки availability и день календаря — один и тот же пояс.

    Бронь 01:00–02:00 по Москве относится к 21 декабря и для календаря,
    и для свободных интервалов этого дня (сутки начинаются в 00:00 MSK).
    """
    day = next_working_day()
    start = datetime.combine(day, dtime(1, 0), tzinfo=MSK)
    end = start + timedelta(hours=1)

    created = await alice.post(
        "/bookings",
        json={
            "resource_id": resource["id"],
            "starts_at": start.isoformat(),
            "ends_at": end.isoformat(),
        },
        headers=idem(),
    )
    assert created.status_code == 201, created.text

    response = await alice.get(
        f"/resources/{resource['id']}/availability",
        params={"date": day.isoformat()},
    )
    assert response.status_code == 200
    slots = response.json()["slots"]
    assert slots

    first = datetime.fromisoformat(slots[0]["starts_at"])
    assert first.astimezone(MSK).date() == day
    assert first.astimezone(MSK).time() == dtime(0, 0)

    for item in slots:
        slot_start = datetime.fromisoformat(item["starts_at"])
        slot_end = datetime.fromisoformat(item["ends_at"])
        assert slot_end <= start or slot_start >= end


async def test_parallel_replay_at_active_limit(alice, resource):
    for hour in range(9, 13):
        first = await alice.post(
            "/bookings", json=slot(resource["id"], hour=hour), headers=idem()
        )
        assert first.status_code == 201, first.text

    payload = slot(resource["id"], hour=13)
    key = idem()
    results = await asyncio.gather(
        *[alice.post("/bookings", json=payload, headers=key) for _ in range(5)]
    )
    assert all(r.status_code == 201 for r in results), [r.text for r in results]
    assert len({r.json()["id"] for r in results}) == 1

    sixth = await alice.post(
        "/bookings", json=slot(resource["id"], hour=14), headers=idem()
    )
    assert sixth.status_code == 409
    assert sixth.json()["error"]["code"] == "BOOKING_LIMIT_REACHED"


async def test_parallel_limit_across_rooms(bob, admin):
    rooms = []
    for _ in range(6):
        result = await admin.post(
            "/resources", json={"name": f"race-{uuid4().hex[:8]}", "capacity": 4}
        )
        assert result.status_code == 201
        rooms.append(result.json()["id"])

    results = await asyncio.gather(
        *[bob.post("/bookings", json=slot(room), headers=idem()) for room in rooms]
    )
    assert sum(r.status_code == 201 for r in results) == 5
    conflicts = [r for r in results if r.status_code != 201]
    assert len(conflicts) == 1
    assert conflicts[0].status_code == 409
    assert conflicts[0].json()["error"]["code"] == "BOOKING_LIMIT_REACHED"


async def test_parallel_overlap_between_users(alice, bob, resource):
    results = await asyncio.gather(
        alice.post("/bookings", json=slot(resource["id"]), headers=idem()),
        bob.post("/bookings", json=slot(resource["id"]), headers=idem()),
    )
    assert sorted(r.status_code for r in results) == [201, 409]
    conflict = next(r for r in results if r.status_code == 409)
    assert conflict.json()["error"]["code"] == "SLOT_TAKEN"


async def test_parallel_confirm_cancel_do_not_resurrect(alice, booking_payload):
    created = await alice.post("/bookings", json=booking_payload, headers=idem())
    assert created.status_code == 201
    booking_id = created.json()["id"]
    confirmed, cancelled = await asyncio.gather(
        alice.post(f"/bookings/{booking_id}/confirm"),
        alice.post(f"/bookings/{booking_id}/cancel"),
    )
    assert cancelled.status_code == 200
    assert confirmed.status_code in (200, 409)
    final = await alice.get(f"/bookings/{booking_id}")
    assert final.json()["status"] == "cancelled"
