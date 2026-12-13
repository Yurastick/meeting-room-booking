from collections.abc import AsyncGenerator

import httpx
from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import decode_access_token
from app.core.config import settings
from app.core.errors import ForbiddenError, UnauthorizedError
from app.db.session import AsyncSessionLocal
from app.models import User
from app.repositories.user import UserRepository
from app.services.calendar import CalendarClient


bearer_scheme = HTTPBearer(auto_error=False)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with AsyncSessionLocal() as session:
        yield session


def get_http_client(request: Request) -> httpx.AsyncClient:
    """Единственный на приложение HTTP-клиент, созданный в lifespan."""
    return request.app.state.http_client


def get_calendar_client(
    http: httpx.AsyncClient = Depends(get_http_client),
) -> CalendarClient:
    """
    Клиент календаря на один запрос.

    Транспорт общий, кэш дней — свой у каждого запроса: так сбой календаря
    виден вызывающему коду сразу, а не маскируется чужим успешным ответом.
    """
    return CalendarClient(
        http,
        base_url=settings.calendar_base_url,
        connect_timeout=settings.calendar_connect_timeout,
        read_timeout=settings.calendar_read_timeout,
        retries=settings.calendar_retries,
    )


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    session: AsyncSession = Depends(get_db),
) -> User:
    if credentials is None:
        raise UnauthorizedError("Требуется авторизация")

    try:
        payload = decode_access_token(credentials.credentials)
        user_id = int(payload["sub"])
    except (ValueError, KeyError, TypeError) as exc:
        raise UnauthorizedError("Недействительный токен") from exc

    user = await UserRepository(session).get_by_id(user_id)

    if user is None:
        raise UnauthorizedError("Пользователь не найден")

    return user


async def get_current_admin(
    current_user: User = Depends(get_current_user),
) -> User:
    if current_user.role != "admin":
        raise ForbiddenError("Недостаточно прав")

    return current_user