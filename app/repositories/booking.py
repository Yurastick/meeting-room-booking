from datetime import datetime

from sqlalchemy import exists, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.booking import Booking, BookingStatus

ACTIVE_STATUSES = (BookingStatus.PENDING, BookingStatus.CONFIRMED)


class BookingRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_by_id(
        self, booking_id: int, *, for_update: bool = False
    ) -> Booking | None:
        query = select(Booking).where(Booking.id == booking_id)
        if for_update:
            query = query.with_for_update()
        result = await self.session.execute(query)
        return result.scalar_one_or_none()

    async def get_by_idempotency_key(
        self,
        user_id: int,
        idempotency_key: str,
    ) -> Booking | None:
        result = await self.session.execute(
            select(Booking).where(
                Booking.user_id == user_id,
                Booking.idempotency_key == idempotency_key,
            )
        )
        return result.scalar_one_or_none()

    async def count_active(self, user_id: int, now: datetime) -> int:
        """Все активные брони сотрудника, независимо от переговорки."""
        result = await self.session.execute(
            select(func.count(Booking.id)).where(
                Booking.user_id == user_id,
                Booking.status.in_(ACTIVE_STATUSES),
                Booking.ends_at > now,
            )
        )
        return result.scalar_one()

    async def has_overlap(
        self, resource_id: int, starts_at: datetime, ends_at: datetime
    ) -> bool:
        result = await self.session.execute(
            select(
                exists().where(
                    Booking.resource_id == resource_id,
                    Booking.status.in_(ACTIVE_STATUSES),
                    Booking.starts_at < ends_at,
                    Booking.ends_at > starts_at,
                )
            )
        )
        return bool(result.scalar_one())

    async def lock_user(self, user_id: int) -> None:
        """
        Транзакционная advisory-блокировка на сотрудника.

        Сериализует создание броней одним сотрудником: пока одна транзакция
        считает активные брони и вставляет новую, вторая ждёт. Так лимит
        перестаёт быть check-then-act. Блокировка снимается при commit/rollback.
        """
        await self.session.execute(select(func.pg_advisory_xact_lock(1, user_id)))

    async def create(self, booking: Booking) -> Booking:
        self.session.add(booking)
        await self.session.flush()
        return booking

    async def list_bookings(
        self,
        limit: int,
        offset: int,
        owner_id: int,
        resource_id: int | None = None,
        booking_status: BookingStatus | None = None,
        date_from: datetime | None = None,
        date_to: datetime | None = None,
        sort: str = "starts_at",
    ) -> tuple[list[Booking], int]:
        # Список всегда ограничен владельцем: правило «видит только свои» одно
        # для всех ролей, поэтому обойти его параметром нельзя.
        base = select(Booking).where(Booking.user_id == owner_id)
        count_base = select(func.count(Booking.id)).where(Booking.user_id == owner_id)

        if resource_id is not None:
            base = base.where(Booking.resource_id == resource_id)
            count_base = count_base.where(Booking.resource_id == resource_id)

        if booking_status is not None:
            base = base.where(Booking.status == booking_status)
            count_base = count_base.where(Booking.status == booking_status)

        if date_from is not None:
            base = base.where(Booking.starts_at >= date_from)
            count_base = count_base.where(Booking.starts_at >= date_from)

        if date_to is not None:
            base = base.where(Booking.starts_at < date_to)
            count_base = count_base.where(Booking.starts_at < date_to)

        order_column = (
            Booking.created_at
            if sort.lstrip("-") == "created_at"
            else Booking.starts_at
        )

        if sort.startswith("-"):
            base = base.order_by(order_column.desc(), Booking.id.desc())
        else:
            base = base.order_by(order_column.asc(), Booking.id.asc())

        result = await self.session.execute(base.offset(offset).limit(limit))
        count_result = await self.session.execute(count_base)

        return list(result.scalars().all()), count_result.scalar_one()

    async def cancel_expired_pending(self, expiration_time: datetime) -> int:
        # Условие проверяется самой БД при UPDATE, в том числе после ожидания
        # конкурентной транзакции. Уже подтверждённая бронь не отменяется.
        result = await self.session.execute(
            update(Booking)
            .where(
                Booking.status == BookingStatus.PENDING,
                Booking.created_at <= expiration_time,
            )
            .values(status=BookingStatus.CANCELLED)
        )
        return int(result.rowcount)
