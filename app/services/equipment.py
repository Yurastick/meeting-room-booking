from datetime import UTC, datetime

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import (
    EquipmentAlreadyAttachedError,
    EquipmentAlreadyExistsError,
    EquipmentInUseError,
    EquipmentNotAttachedError,
    EquipmentNotFoundError,
    ResourceNotFoundError,
)
from app.models.equipment import Equipment
from app.repositories.equipment import EquipmentRepository
from app.repositories.resource import ResourceRepository


class EquipmentService:
    """Сценарии расширения «оборудование переговорок»."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.equipment = EquipmentRepository(session)
        self.resources = ResourceRepository(session)

    async def list(self, limit: int, offset: int) -> dict:
        limit = min(limit, 100)
        items, total = await self.equipment.get_all(limit, offset)

        return {
            "data": items,
            "pagination": {
                "total": total,
                "limit": limit,
                "offset": offset,
                "has_more": offset + len(items) < total,
            },
        }

    async def create(self, name: str) -> Equipment:
        if await self.equipment.get_by_name(name) is not None:
            raise EquipmentAlreadyExistsError(
                f"Оборудование «{name}» уже есть в справочнике",
                field="name",
            )

        equipment = await self.equipment.create(name)

        try:
            await self.session.commit()
        except IntegrityError:
            await self.session.rollback()
            raise EquipmentAlreadyExistsError(
                f"Оборудование «{name}» уже есть в справочнике",
                field="name",
            ) from None

        await self.session.refresh(equipment)
        return equipment

    async def delete(self, equipment_id: int) -> None:
        # FOR UPDATE на оборудовании: создание брони на комнату с ним берёт
        # FOR SHARE, поэтому проверка «нет активных броней» и удаление
        # не разъезжаются под конкуренцией.
        await self.equipment.lock_by_id(equipment_id)
        equipment = await self._get(equipment_id)

        if await self.equipment.has_active_bookings(equipment.id, datetime.now(UTC)):
            raise EquipmentInUseError(
                "Оборудование закреплено за переговоркой с активными бронями",
                field="equipment_id",
            )

        await self.equipment.delete(equipment.id)
        await self.session.commit()

    async def attach(self, resource_id: int, equipment_id: int) -> Equipment:
        await self._get_resource(resource_id)
        equipment = await self._get(equipment_id)

        if await self.equipment.is_attached(resource_id, equipment_id):
            raise EquipmentAlreadyAttachedError(
                "Оборудование уже закреплено за этой переговоркой",
                field="equipment_id",
            )

        await self.equipment.attach(resource_id, equipment_id)
        await self.session.commit()
        await self.session.refresh(equipment)
        return equipment

    async def detach(self, resource_id: int, equipment_id: int) -> None:
        await self._get_resource(resource_id)
        await self._get(equipment_id)

        if not await self.equipment.detach(resource_id, equipment_id):
            raise EquipmentNotAttachedError(
                "Оборудование не закреплено за этой переговоркой"
            )

        await self.session.commit()

    async def list_for_resource(self, resource_id: int) -> dict:
        await self._get_resource(resource_id)

        items = await self.equipment.list_for_resource(resource_id)

        return {
            "data": items,
            "pagination": {
                "total": len(items),
                "limit": len(items),
                "offset": 0,
                "has_more": False,
            },
        }

    async def list_resources(self, equipment_id: int, limit: int, offset: int) -> dict:
        """Фильтр переговорок по оборудованию — часть расширения, не ядра."""
        await self._get(equipment_id)

        limit = min(limit, 100)
        resources, total = await self.resources.get_all(
            limit=limit,
            offset=offset,
            equipment_id=equipment_id,
        )

        return {
            "data": resources,
            "pagination": {
                "total": total,
                "limit": limit,
                "offset": offset,
                "has_more": offset + len(resources) < total,
            },
        }

    async def _get(self, equipment_id: int) -> Equipment:
        equipment = await self.equipment.get_by_id(equipment_id)

        if equipment is None:
            raise EquipmentNotFoundError("Оборудование не найдено")

        return equipment

    async def _get_resource(self, resource_id: int):
        resource = await self.resources.get_by_id(resource_id)

        if resource is None:
            raise ResourceNotFoundError("Переговорка не найдена")

        return resource
