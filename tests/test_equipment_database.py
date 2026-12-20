"""База защищает оборудование даже при удалении напрямую, мимо сервиса."""

from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.config import settings
from tests.conftest import idem, slot

pytestmark = pytest.mark.asyncio


async def test_database_rejects_deleting_equipment_in_use(admin, alice, resource):
    equipment = await admin.post("/equipment", json={"name": f"db-{uuid4().hex[:8]}"})
    assert equipment.status_code == 201
    eid = equipment.json()["id"]
    attached = await admin.post(
        f"/resources/{resource['id']}/equipment", json={"equipment_id": eid}
    )
    assert attached.status_code == 201
    created = await alice.post("/bookings", json=slot(resource["id"]), headers=idem())
    assert created.status_code == 201

    engine = create_async_engine(settings.database_url)
    try:
        with pytest.raises(IntegrityError) as caught:
            async with engine.begin() as connection:
                await connection.execute(
                    text("DELETE FROM equipment WHERE id = :eid"), {"eid": eid}
                )
        cause = caught.value.orig.__cause__
        assert cause.constraint_name == "equipment_no_active_bookings"
    finally:
        await engine.dispose()
