from collections.abc import AsyncGenerator

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import decode_access_token
from app.core.errors import ForbiddenError, UnauthorizedError
from app.db.session import AsyncSessionLocal
from app.models import User
from app.repositories.user import UserRepository
from app.services.calendar import CalendarClient

bearer_scheme = HTTPBearer(auto_error=False)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with AsyncSessionLocal() as session:
        yield session


async def get_user_repository(
    session: AsyncSession = Depends(get_db),
) -> UserRepository:
    return UserRepository(session)


def get_calendar_client(request: Request) -> CalendarClient:
    """
    Единственный на приложение клиент календаря (создан в lifespan).

    Его кэш дней общий для всех запросов, поэтому один и тот же день
    запрашивается у внешнего сервиса один раз.
    """
    return request.app.state.calendar


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    users: UserRepository = Depends(get_user_repository),
) -> User:
    if credentials is None:
        raise UnauthorizedError("Требуется авторизация")

    try:
        payload = decode_access_token(credentials.credentials)
        user_id = int(payload["sub"])
    except (ValueError, KeyError, TypeError) as exc:
        raise UnauthorizedError("Недействительный токен") from exc

    user = await users.get_by_id(user_id)

    if user is None:
        raise UnauthorizedError("Пользователь не найден")

    return user


async def get_current_admin(
    current_user: User = Depends(get_current_user),
) -> User:
    if current_user.role != "admin":
        raise ForbiddenError("Недостаточно прав")

    return current_user
