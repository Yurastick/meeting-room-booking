"""
Собственные тесты ядра: то, что не покрыто приёмочным комплектом
или покрыто только по коду ответа.

Запуск:
    BASE_URL=http://localhost:8000/api/v1 pytest tests/test_core_extra.py -v
"""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from tests.conftest import idem, slot

pytestmark = pytest.mark.asyncio


async def test_active_booking_limit_per_resource(alice, resource):
    """Пять броней на одну переговорку — предел, шестая отклоняется."""
    for hour in (9, 10, 11, 12, 13):
        created = await alice.post(
            "/bookings", json=slot(resource["id"], hour=hour), headers=idem()
        )
        assert created.status_code == 201, created.text

    sixth = await alice.post(
        "/bookings", json=slot(resource["id"], hour=14), headers=idem()
    )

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


async def test_unknown_equipment_filter_returns_empty_page(alice):
    response = await alice.get("/resources", params={"equipment_id": 99999999})

    assert response.status_code == 200
    body = response.json()
    assert body["data"] == []
    assert body["pagination"]["total"] == 0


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
    """Сотрудник видит в списке только свои брони, администратор — все."""
    created = await alice.post("/bookings", json=slot(resource["id"]), headers=idem())
    assert created.status_code == 201, created.text

    own = await alice.get("/bookings", params={"resource_id": resource["id"]})
    assert own.json()["pagination"]["total"] == 1

    foreign = await bob.get("/bookings", params={"resource_id": resource["id"]})
    assert foreign.json()["pagination"]["total"] == 0, (
        "Сотрудник не должен видеть брони другого сотрудника"
    )

    everything = await admin.get("/bookings", params={"resource_id": resource["id"]})
    assert everything.json()["pagination"]["total"] == 1, (
        "Администратор видит все брони"
    )
