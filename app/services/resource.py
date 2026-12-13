
from app.repositories.resource import ResourceRepository


class ResourceNotFoundError(Exception):
    pass


class ResourceService:
    def __init__(self, session):
        self.repository = ResourceRepository(session)

    async def get_all(
        self,
        limit: int = 20,
        offset: int = 0,
        is_active: bool | None = None,
    ):
        resources, total = await self.repository.get_all(
            limit=limit,
            offset=offset,
            is_active=is_active,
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

    async def get_by_id(self, resource_id: int):
        resource = await self.repository.get_by_id(resource_id)

        if resource is None:
            raise ResourceNotFoundError()

        return resource

    async def create(
        self,
        name: str,
        capacity: int,
        is_active: bool = True,
    ):
        resource = await self.repository.create(
            name=name,
            capacity=capacity,
            is_active=is_active,
        )
        await self.repository.session.commit()
        await self.repository.session.refresh(resource)

        return resource
