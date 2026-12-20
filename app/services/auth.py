from asyncio import to_thread

from app.core.auth import create_access_token, decode_access_token
from app.core.errors import UnauthorizedError
from app.core.security import verify_password
from app.models.user import User
from app.repositories.unit_of_work import UnitOfWork


class AuthService:
    """Выдача токена: проверка пары логин/пароль и подпись JWT."""

    def __init__(self, uow: UnitOfWork) -> None:
        self.users = uow.users

    async def issue_token(self, username: str, password: str) -> str:
        user = await self.users.get_by_username(username)

        if user is None:
            raise UnauthorizedError("Неверный логин или пароль")

        # argon2 — CPU-bound: в event loop его держать нельзя, уводим в пул.
        password_ok = await to_thread(verify_password, password, user.password_hash)

        if not password_ok:
            raise UnauthorizedError("Неверный логин или пароль")

        return create_access_token(
            user_id=user.id,
            username=user.username,
            role=user.role,
        )

    async def get_authenticated_user(self, token: str) -> User:
        try:
            payload = decode_access_token(token)
            user_id = int(payload["sub"])
        except (ValueError, KeyError, TypeError) as exc:
            raise UnauthorizedError("Недействительный токен") from exc

        user = await self.users.get_by_id(user_id)
        if user is None:
            raise UnauthorizedError("Пользователь не найден")
        return user
