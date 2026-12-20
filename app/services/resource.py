from app.core.errors import ResourceNotFoundError
from app.models.resource import Resource
from app.repositories.unit_of_work import UnitOfWork


class ResourceService:
    def __init__(self, uow: UnitOfWork) -> None:
        self.uow = uow
        self.repository = uow.resources

    async def get_all(
        self,
        limit: int = 20,
        offset: int = 0,
        is_active: bool | None = None,
        equipment_id: int | None = None,
    ) -> dict:
        resources, total = await self.repository.get_all(
            limit=limit,
            offset=offset,
            is_active=is_active,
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

    async def get_by_id(self, resource_id: int) -> Resource:
        resource = await self.repository.get_by_id(resource_id)

        if resource is None:
            raise ResourceNotFoundError("Переговорка не найдена")

        return resource

    async def create(
        self,
        name: str,
        capacity: int,
        is_active: bool = True,
    ) -> Resource:
        resource = await self.repository.create(
            name=name,
            capacity=capacity,
            is_active=is_active,
        )
        await self.uow.commit()
        await self.uow.refresh(resource)

        return resource
