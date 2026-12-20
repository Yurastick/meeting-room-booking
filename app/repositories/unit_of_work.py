"""Единая транзакция сценария: SQLAlchemy и ошибки драйвера остаются в слое данных."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.repositories.availability import AvailabilityRepository
from app.repositories.booking import BookingRepository
from app.repositories.equipment import EquipmentRepository
from app.repositories.resource import ResourceRepository
from app.repositories.user import UserRepository


class PersistenceConflict(Exception):
    """База отклонила запись по ограничению целостности."""

    def __init__(self, constraint: str | None) -> None:
        super().__init__("Нарушение ограничения целостности")
        self.constraint = constraint


class UnitOfWork:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self.bookings = BookingRepository(session)
        self.equipment = EquipmentRepository(session)
        self.resources = ResourceRepository(session)
        self.availability = AvailabilityRepository(session)
        self.users = UserRepository(session)

    async def commit(self) -> None:
        await self._session.commit()

    async def rollback(self) -> None:
        await self._session.rollback()

    async def refresh(self, instance) -> None:
        await self._session.refresh(instance)

    @asynccontextmanager
    async def integrity_boundary(self) -> AsyncIterator[None]:
        """Охватывает и flush, и commit; не маскирует неизвестные ограничения."""
        try:
            yield
        except IntegrityError as exc:
            await self.rollback()
            original = exc.orig
            constraint = getattr(original, "constraint_name", None) or getattr(
                getattr(original, "__cause__", None), "constraint_name", None
            )
            raise PersistenceConflict(constraint) from exc
