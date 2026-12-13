from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.equipment import Equipment
from app.models.resource import Resource


class ResourceRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_all(
        self,
        limit: int = 20,
        offset: int = 0,
        is_active: bool | None = None,
        equipment_id: int | None = None,
    ) -> tuple[list[Resource], int]:
        query = select(Resource)
        count_query = select(func.count(Resource.id))

        if is_active is not None:
            query = query.where(Resource.is_active == is_active)
            count_query = count_query.where(Resource.is_active == is_active)

        if equipment_id is not None:
            # EXISTS-подзапрос по связи: одна переговорка попадает в выборку
            # ровно один раз, дубликатов из JOIN не появляется.
            attached = Resource.equipment.any(Equipment.id == equipment_id)
            query = query.where(attached)
            count_query = count_query.where(attached)

        query = query.order_by(Resource.id).limit(limit).offset(offset)

        result = await self.session.execute(query)
        count_result = await self.session.execute(count_query)

        return list(result.scalars().all()), count_result.scalar_one()

    async def get_by_id(self, resource_id: int) -> Resource | None:
        result = await self.session.execute(
            select(Resource).where(Resource.id == resource_id)
        )
        return result.scalar_one_or_none()

    async def create(
        self,
        name: str,
        capacity: int,
        is_active: bool = True,
    ) -> Resource:
        resource = Resource(
            name=name,
            capacity=capacity,
            is_active=is_active,
        )
        self.session.add(resource)
        await self.session.flush()
        return resource
