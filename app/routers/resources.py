from datetime import date

from fastapi import APIRouter, Depends, Query, Response, status

from app.models.user import User
from app.routers.dependencies import (
    get_availability_service,
    get_current_admin,
    get_current_user,
    get_equipment_service,
    get_resource_service,
)
from app.schemas.equipment import (
    AttachEquipmentRequest,
    EquipmentList,
    EquipmentResponse,
)
from app.schemas.resource import (
    AvailabilityResponse,
    ResourceCreate,
    ResourceList,
    ResourceResponse,
)
from app.services.availability import AvailabilityService
from app.services.equipment import EquipmentService
from app.services.resource import ResourceService

router = APIRouter(prefix="/resources", tags=["resources"])


@router.get("", response_model=ResourceList)
async def list_resources(
    limit: int = Query(default=20, ge=1),
    offset: int = Query(default=0, ge=0),
    is_active: bool | None = None,
    current_user: User = Depends(get_current_user),
    service: ResourceService = Depends(get_resource_service),
):
    return await service.get_all(
        limit=min(limit, 100),
        offset=offset,
        is_active=is_active,
    )


@router.post(
    "",
    response_model=ResourceResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_resource(
    data: ResourceCreate,
    response: Response,
    current_admin: User = Depends(get_current_admin),
    service: ResourceService = Depends(get_resource_service),
):
    resource = await service.create(
        name=data.name,
        capacity=data.capacity,
        is_active=data.is_active,
    )

    response.headers["Location"] = f"/api/v1/resources/{resource.id}"
    return resource


@router.get(
    "/{resource_id}/availability",
    response_model=AvailabilityResponse,
)
async def get_resource_availability(
    resource_id: int,
    date: date = Query(...),
    current_user: User = Depends(get_current_user),
    service: AvailabilityService = Depends(get_availability_service),
):
    return await service.get_availability(resource_id, date)


@router.get(
    "/{resource_id}/equipment",
    response_model=EquipmentList,
)
async def list_resource_equipment(
    resource_id: int,
    current_user: User = Depends(get_current_user),
    service: EquipmentService = Depends(get_equipment_service),
):
    return await service.list_for_resource(resource_id)


@router.post(
    "/{resource_id}/equipment",
    response_model=EquipmentResponse,
    status_code=status.HTTP_201_CREATED,
)
async def attach_equipment(
    resource_id: int,
    data: AttachEquipmentRequest,
    response: Response,
    current_admin: User = Depends(get_current_admin),
    service: EquipmentService = Depends(get_equipment_service),
):
    equipment = await service.attach(resource_id, data.equipment_id)

    response.headers["Location"] = (
        f"/api/v1/resources/{resource_id}/equipment/{equipment.id}"
    )
    return equipment


@router.delete(
    "/{resource_id}/equipment/{equipment_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def detach_equipment(
    resource_id: int,
    equipment_id: int,
    current_admin: User = Depends(get_current_admin),
    service: EquipmentService = Depends(get_equipment_service),
):
    await service.detach(resource_id, equipment_id)


@router.get("/{resource_id}", response_model=ResourceResponse)
async def get_resource(
    resource_id: int,
    current_user: User = Depends(get_current_user),
    service: ResourceService = Depends(get_resource_service),
):
    return await service.get_by_id(resource_id)
