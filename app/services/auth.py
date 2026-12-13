from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import create_access_token
from app.core.errors import UnauthorizedError
from app.core.security import verify_password
from app.repositories.user import UserRepository


class AuthService:
    """Выдача токена: проверка пары логин/пароль и подпись JWT."""

    def __init__(self, session: AsyncSession) -> None:
        self.users = UserRepository(session)

    async def issue_token(self, username: str, password: str) -> str:
        user = await self.users.get_by_username(username)

        if user is None or not verify_password(password, user.password_hash):
            raise UnauthorizedError("Неверный логин или пароль")

        return create_access_token(
            user_id=user.id,
            username=user.username,
            role=user.role,
        )
