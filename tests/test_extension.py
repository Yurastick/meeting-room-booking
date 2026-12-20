"""
Собственные тесты расширения «оборудование переговорок».

Работают так же, как приёмочные: только по HTTP, без импорта кода сервиса.

Запуск:
    BASE_URL=http://localhost:8000/api/v1 pytest tests/test_extension.py -v
"""

from __future__ import annotations

import asyncio
from uuid import uuid4

import pytest

from tests.conftest import idem, slot

pytestmark = pytest.mark.asyncio


async def _equipment(admin, name: str | None = None) -> dict:
    response = await admin.post(
        "/equipment", json={"name": name or f"Доска-{uuid4().hex[:8]}"}
    )
    assert response.status_code == 201, response.text
    return response.json()


async def test_create_equipment_returns_201_and_location(admin):
    name = f"Проектор-{uuid4().hex[:8]}"

    response = await admin.post("/equipment", json={"name": name})

    assert response.status_code == 201, response.text
    assert "Location" in response.headers
    body = response.json()

    assert body["name"] == name
    assert isinstance(body["id"], int)
    assert str(body["id"]) in response.headers["Location"]


async def test_create_equipment_requires_admin(alice):
    response = await alice.post("/equipment", json={"name": f"ВКС-{uuid4().hex[:8]}"})

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "FORBIDDEN"


async def test_duplicate_equipment_name_is_conflict(admin):
    name = f"ВКС-{uuid4().hex[:8]}"
    first = await admin.post("/equipment", json={"name": name})
    assert first.status_code == 201

    second = await admin.post("/equipment", json={"name": name})

    assert second.status_code == 409
    assert second.json()["error"]["code"] == "EQUIPMENT_ALREADY_EXISTS"


async def test_attach_equipment_to_resource(admin, resource):
    equipment = await _equipment(admin)

    attached = await admin.post(
        f"/resources/{resource['id']}/equipment",
        json={"equipment_id": equipment["id"]},
    )
    assert attached.status_code == 201, attached.text

    listing = await admin.get(f"/resources/{resource['id']}/equipment")
    assert listing.status_code == 200

    ids = [item["id"] for item in listing.json()["data"]]
    assert equipment["id"] in ids


async def test_attach_same_equipment_twice_is_conflict(admin, resource):
    equipment = await _equipment(admin)
    url = f"/resources/{resource['id']}/equipment"
    payload = {"equipment_id": equipment["id"]}

    first = await admin.post(url, json=payload)
    assert first.status_code == 201

    second = await admin.post(url, json=payload)

    assert second.status_code == 409
    assert second.json()["error"]["code"] == "EQUIPMENT_ALREADY_ATTACHED"


async def test_filter_resources_by_equipment(admin, alice):
    equipment = await _equipment(admin)

    with_equipment = await admin.post(
        "/resources", json={"name": f"Зал-{uuid4().hex[:8]}", "capacity": 8}
    )
    without_equipment = await admin.post(
        "/resources", json={"name": f"Зал-{uuid4().hex[:8]}", "capacity": 8}
    )
    assert with_equipment.status_code == 201
    assert without_equipment.status_code == 201

    attach = await admin.post(
        f"/resources/{with_equipment.json()['id']}/equipment",
        json={"equipment_id": equipment["id"]},
    )
    assert attach.status_code == 201

    response = await alice.get(f"/equipment/{equipment['id']}/resources")
    assert response.status_code == 200

    ids = [item["id"] for item in response.json()["data"]]
    assert ids == [with_equipment.json()["id"]]
    assert without_equipment.json()["id"] not in ids


async def test_delete_equipment_used_by_active_booking_is_conflict(admin, alice):
    """
    Ключевое правило расширения: слот свободен, сотрудник любой, но
    оборудование занято активной бронью — удалять нельзя, 409.
    """
    equipment = await _equipment(admin)

    room = await admin.post(
        "/resources", json={"name": f"Зал-{uuid4().hex[:8]}", "capacity": 6}
    )
    resource_id = room.json()["id"]

    attach = await admin.post(
        f"/resources/{resource_id}/equipment",
        json={"equipment_id": equipment["id"]},
    )
    assert attach.status_code == 201

    created = await alice.post("/bookings", json=slot(resource_id), headers=idem())
    assert created.status_code == 201, created.text

    response = await admin.delete(f"/equipment/{equipment['id']}")

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "EQUIPMENT_IN_USE"


async def test_delete_free_equipment(admin):
    equipment = await _equipment(admin)

    response = await admin.delete(f"/equipment/{equipment['id']}")
    assert response.status_code == 204

    listing = await admin.get("/equipment", params={"limit": 100})
    ids = [item["id"] for item in listing.json()["data"]]
    assert equipment["id"] not in ids


async def test_attach_equipment_to_missing_resource_is_404(admin):
    equipment = await _equipment(admin)

    response = await admin.post(
        "/resources/99999999/equipment",
        json={"equipment_id": equipment["id"]},
    )

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_FOUND"


async def test_detach_equipment_and_detach_again_is_404(admin, resource):
    equipment = await _equipment(admin)

    attach = await admin.post(
        f"/resources/{resource['id']}/equipment",
        json={"equipment_id": equipment["id"]},
    )
    assert attach.status_code == 201

    first = await admin.delete(
        f"/resources/{resource['id']}/equipment/{equipment['id']}"
    )
    assert first.status_code == 204

    second = await admin.delete(
        f"/resources/{resource['id']}/equipment/{equipment['id']}"
    )
    assert second.status_code == 404
    assert second.json()["error"]["code"] == "EQUIPMENT_NOT_ATTACHED"


async def test_equipment_limit_is_capped_not_rejected(admin):
    response = await admin.get("/equipment", params={"limit": 99999})

    assert response.status_code == 200
    assert response.json()["pagination"]["limit"] <= 100


async def test_delete_missing_equipment_is_404(admin):
    response = await admin.delete("/equipment/99999999")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_FOUND"


async def test_concurrent_equipment_creation(admin):
    name = f"race-{uuid4().hex[:8]}"
    results = await asyncio.gather(
        admin.post("/equipment", json={"name": name}),
        admin.post("/equipment", json={"name": name}),
    )
    assert sorted(r.status_code for r in results) == [201, 409]
    conflict = next(r for r in results if r.status_code == 409)
    assert conflict.json()["error"]["code"] == "EQUIPMENT_ALREADY_EXISTS"


async def test_concurrent_attachment(admin, resource):
    created = await admin.post("/equipment", json={"name": f"attach-{uuid4().hex[:8]}"})
    assert created.status_code == 201
    eid = created.json()["id"]
    path = f"/resources/{resource['id']}/equipment"
    results = await asyncio.gather(
        admin.post(path, json={"equipment_id": eid}),
        admin.post(path, json={"equipment_id": eid}),
    )
    assert sorted(r.status_code for r in results) == [201, 409]
    conflict = next(r for r in results if r.status_code == 409)
    assert conflict.json()["error"]["code"] == "EQUIPMENT_ALREADY_ATTACHED"
