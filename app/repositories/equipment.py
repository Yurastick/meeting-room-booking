from datetime import datetime

from sqlalchemy import delete, exists, func, insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.booking import Booking
from app.models.equipment import Equipment, resource_equipment
from app.repositories.booking import ACTIVE_STATUSES


class EquipmentRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_all(
        self,
        limit: int,
        offset: int,
    ) -> tuple[list[Equipment], int]:
        result = await self.session.execute(
            select(Equipment).order_by(Equipment.name).limit(limit).offset(offset)
        )
        count_result = await self.session.execute(select(func.count(Equipment.id)))

        return list(result.scalars().all()), count_result.scalar_one()

    async def get_by_id(self, equipment_id: int) -> Equipment | None:
        result = await self.session.execute(
            select(Equipment).where(Equipment.id == equipment_id)
        )
        return result.scalar_one_or_none()

    async def get_by_name(self, name: str) -> Equipment | None:
        result = await self.session.execute(
            select(Equipment).where(Equipment.name == name)
        )
        return result.scalar_one_or_none()

    async def create(self, name: str) -> Equipment:
        equipment = Equipment(name=name)
        self.session.add(equipment)
        await self.session.flush()
        return equipment

    async def delete(self, equipment_id: int) -> None:
        await self.session.execute(
            delete(resource_equipment).where(
                resource_equipment.c.equipment_id == equipment_id
            )
        )
        await self.session.execute(
            delete(Equipment).where(Equipment.id == equipment_id)
        )

    async def is_attached(
        self,
        resource_id: int,
        equipment_id: int,
    ) -> bool:
        result = await self.session.execute(
            select(
                exists().where(
                    resource_equipment.c.resource_id == resource_id,
                    resource_equipment.c.equipment_id == equipment_id,
                )
            )
        )
        return bool(result.scalar_one())

    async def attach(self, resource_id: int, equipment_id: int) -> None:
        await self.session.execute(
            insert(resource_equipment).values(
                resource_id=resource_id,
                equipment_id=equipment_id,
            )
        )

    async def detach(self, resource_id: int, equipment_id: int) -> bool:
        result = await self.session.execute(
            delete(resource_equipment).where(
                resource_equipment.c.resource_id == resource_id,
                resource_equipment.c.equipment_id == equipment_id,
            )
        )
        return bool(result.rowcount)

    async def list_for_resource(self, resource_id: int) -> list[Equipment]:
        result = await self.session.execute(
            select(Equipment)
            .join(
                resource_equipment,
                resource_equipment.c.equipment_id == Equipment.id,
            )
            .where(resource_equipment.c.resource_id == resource_id)
            .order_by(Equipment.name)
        )
        return list(result.scalars().all())

    async def lock_by_id(self, equipment_id: int) -> None:
        """FOR UPDATE на записи справочника: сериализует удаление оборудования."""
        await self.session.execute(
            select(Equipment.id).where(Equipment.id == equipment_id).with_for_update()
        )

    async def lock_for_resource(self, resource_id: int) -> None:
        """
        FOR SHARE на всё оборудование переговорки, в порядке id.

        Создание брони берёт ту же блокировку, поэтому удаление оборудования
        и создание брони на комнату с ним не могут пройти «мимо» друг друга:
        это и закрывает check-then-act у EQUIPMENT_IN_USE.
        """
        await self.session.execute(
            select(Equipment.id)
            .join(
                resource_equipment,
                resource_equipment.c.equipment_id == Equipment.id,
            )
            .where(resource_equipment.c.resource_id == resource_id)
            .order_by(Equipment.id)
            .with_for_update(read=True)
        )

    async def has_active_bookings(
        self,
        equipment_id: int,
        now: datetime,
    ) -> bool:
        """
        Есть ли у переговорок с этим оборудованием активные брони.

        Это и есть правило расширения, конфликтующее с ядром: слот может быть
        свободен, сотрудник — любой, но оборудование «занято» бронями.
        """
        result = await self.session.execute(
            select(
                exists().where(
                    resource_equipment.c.equipment_id == equipment_id,
                    Booking.resource_id == resource_equipment.c.resource_id,
                    Booking.status.in_(ACTIVE_STATUSES),
                    Booking.ends_at > now,
                )
            )
        )
        return bool(result.scalar_one())
