
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_db, get_current_user, get_current_admin
from app.schemas.resource import (
    ResourceCreate,
    ResourceResponse,
    ResourceList,
    AvailabilityResponse,
)
from app.services.resource import ResourceService, ResourceNotFoundError
from app.services.availability import (
    AvailabilityService,
    AvailabilityResourceNotFoundError,
)

router = APIRouter(prefix="/resources", tags=["resources"])


@router.get("", response_model=ResourceList)
async def list_resources(
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    is_active: bool | None = None,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    return await ResourceService(db).get_all(limit, offset, is_active)


@router.post(
    "",
    response_model=ResourceResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_resource(
    data: ResourceCreate,
    db: AsyncSession = Depends(get_db),
    current_admin=Depends(get_current_admin),
):
    return await ResourceService(db).create(
        name=data.name,
        capacity=data.capacity,
        is_active=data.is_active,
    )


@router.get("/{resource_id}/availability", response_model=AvailabilityResponse)
async def get_resource_availability(
    resource_id: int,
    date: date = Query(...),
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    try:
        return await AvailabilityService(db).get_availability(resource_id, date)
    except AvailabilityResourceNotFoundError:
        raise HTTPException(status_code=404, detail="Переговорка не найдена")


@router.get("/{resource_id}", response_model=ResourceResponse)
async def get_resource(
    resource_id: int,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    try:
        return await ResourceService(db).get_by_id(resource_id)
    except ResourceNotFoundError:
        raise HTTPException(status_code=404, detail="Переговорка не найдена")
