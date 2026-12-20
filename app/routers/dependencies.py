from collections.abc import AsyncGenerator

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.errors import ForbiddenError, UnauthorizedError
from app.db.session import AsyncSessionLocal
from app.models.user import User
from app.repositories.unit_of_work import UnitOfWork
from app.services.auth import AuthService
from app.services.availability import AvailabilityService
from app.services.booking import BookingService
from app.services.calendar import CalendarClient
from app.services.equipment import EquipmentService
from app.services.resource import ResourceService

bearer_scheme = HTTPBearer(auto_error=False)


async def get_uow() -> AsyncGenerator[UnitOfWork, None]:
    async with AsyncSessionLocal() as session:
        yield UnitOfWork(session)


def get_calendar_client(request: Request) -> CalendarClient:
    return request.app.state.calendar


def get_auth_service(uow: UnitOfWork = Depends(get_uow)) -> AuthService:
    return AuthService(uow)


def get_booking_service(
    uow: UnitOfWork = Depends(get_uow),
    calendar: CalendarClient = Depends(get_calendar_client),
) -> BookingService:
    return BookingService(uow, calendar)


def get_resource_service(uow: UnitOfWork = Depends(get_uow)) -> ResourceService:
    return ResourceService(uow)


def get_equipment_service(uow: UnitOfWork = Depends(get_uow)) -> EquipmentService:
    return EquipmentService(uow)


def get_availability_service(uow: UnitOfWork = Depends(get_uow)) -> AvailabilityService:
    return AvailabilityService(uow)


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    service: AuthService = Depends(get_auth_service),
) -> User:
    if credentials is None:
        raise UnauthorizedError("Требуется авторизация")
    return await service.get_authenticated_user(credentials.credentials)


async def get_current_admin(
    current_user: User = Depends(get_current_user),
) -> User:
    if current_user.role != "admin":
        raise ForbiddenError("Недостаточно прав")
    return current_user
