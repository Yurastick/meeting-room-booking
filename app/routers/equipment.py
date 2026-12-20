from fastapi import APIRouter, Depends, Query, Response, status

from app.models.user import User
from app.routers.dependencies import (
    get_current_admin,
    get_current_user,
    get_equipment_service,
)
from app.schemas.equipment import (
    EquipmentCreate,
    EquipmentList,
    EquipmentResponse,
)
from app.schemas.resource import ResourceList
from app.services.equipment import EquipmentService

router = APIRouter(prefix="/equipment", tags=["equipment"])


@router.get("", response_model=EquipmentList)
async def list_equipment(
    limit: int = Query(default=20, ge=1),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    service: EquipmentService = Depends(get_equipment_service),
):
    return await service.list(min(limit, 100), offset)


@router.post(
    "",
    response_model=EquipmentResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_equipment(
    data: EquipmentCreate,
    response: Response,
    current_admin: User = Depends(get_current_admin),
    service: EquipmentService = Depends(get_equipment_service),
):
    equipment = await service.create(data.name)

    response.headers["Location"] = f"/api/v1/equipment/{equipment.id}"
    return equipment


@router.get(
    "/{equipment_id}/resources",
    response_model=ResourceList,
)
async def list_equipment_resources(
    equipment_id: int,
    limit: int = Query(default=20, ge=1),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    service: EquipmentService = Depends(get_equipment_service),
):
    """Переговорки, за которыми закреплено оборудование (фильтр расширения)."""
    return await service.list_resources(equipment_id, limit, offset)


@router.delete(
    "/{equipment_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_equipment(
    equipment_id: int,
    current_admin: User = Depends(get_current_admin),
    service: EquipmentService = Depends(get_equipment_service),
):
    await service.delete(equipment_id)
