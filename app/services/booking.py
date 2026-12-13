import hashlib
import json
from datetime import datetime, timedelta, timezone

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import (
    BookingForbiddenError,
    BookingLimitError,
    BookingNotFoundError,
    BookingValidationError,
    IdempotencyMismatchError,
    InvalidBookingStateError,
    NonWorkingDayError,
    ResourceInactiveError,
    ResourceNotFoundError,
    SlotTakenError,
)
from app.models.booking import Booking, BookingStatus
from app.repositories.booking import BookingRepository
from app.repositories.resource import ResourceRepository
from app.services.calendar import CalendarClient


MIN_DURATION = timedelta(minutes=15)
MAX_DURATION = timedelta(hours=8)

# Лимит считается в разрезе пары «сотрудник — переговорка»: одна комната
# не может быть занята одним человеком больше пяти раз одновременно.
MAX_ACTIVE_BOOKINGS = 5

PENDING_TTL_MINUTES = 15


class BookingService:
    """Сценарии работы с бронями. Про HTTP не знает."""

    def __init__(
        self,
        session: AsyncSession,
        calendar: CalendarClient | None = None,
    ) -> None:
        self.session = session
        self.calendar = calendar
        self.bookings = BookingRepository(session)
        self.resources = ResourceRepository(session)

    # -- создание ----------------------------------------------------------

    @staticmethod
    def _request_hash(data: dict) -> str:
        serialized = json.dumps(data, sort_keys=True, ensure_ascii=False)
        return hashlib.sha256(serialized.encode("utf-8")).hexdigest()

    @staticmethod
    def _validate_time(starts_at: datetime, ends_at: datetime) -> None:
        if starts_at.tzinfo is None or ends_at.tzinfo is None:
            raise BookingValidationError(
                "Дата и время должны содержать часовой пояс",
                field="starts_at",
            )

        start_utc = starts_at.astimezone(timezone.utc)
        end_utc = ends_at.astimezone(timezone.utc)

        if end_utc <= start_utc:
            raise BookingValidationError(
                "Время окончания должно быть позже времени начала",
                field="ends_at",
            )

        if start_utc <= datetime.now(timezone.utc):
            raise BookingValidationError(
                "Бронировать можно только будущее время",
                field="starts_at",
            )

        duration = end_utc - start_utc

        if duration < MIN_DURATION:
            raise BookingValidationError(
                "Минимальная продолжительность — 15 минут",
                field="ends_at",
            )

        if duration > MAX_DURATION:
            raise BookingValidationError(
                "Максимальная продолжительность — 8 часов",
                field="ends_at",
            )

        if (
            start_utc.minute % 15 != 0
            or start_utc.second != 0
            or start_utc.microsecond != 0
        ):
            raise BookingValidationError(
                "Время начала должно быть кратно 15 минутам",
                field="starts_at",
            )

    async def create_booking(
        self,
        user_id: int,
        resource_id: int,
        starts_at: datetime,
        ends_at: datetime,
        idempotency_key: str,
        comment: str | None = None,
    ) -> Booking:
        if self.calendar is None:
            raise RuntimeError("Для создания брони нужен клиент календаря")

        self._validate_time(starts_at, ends_at)

        request_hash = self._request_hash(
            {
                "resource_id": resource_id,
                "starts_at": starts_at.isoformat(),
                "ends_at": ends_at.isoformat(),
                "comment": comment,
            }
        )

        replay = await self._replay(user_id, idempotency_key, request_hash)
        if replay is not None:
            return replay

        resource = await self.resources.get_by_id(resource_id)
        if resource is None:
            raise ResourceNotFoundError("Переговорка не найдена")

        if not resource.is_active:
            raise ResourceInactiveError("Переговорка неактивна")

        working_day, calendar_stale = await self.calendar.is_working_day(
            starts_at.date()
        )

        if not working_day:
            raise NonWorkingDayError(
                "Бронирование возможно только в рабочие дни",
                field="starts_at",
            )

        now = datetime.now(timezone.utc)
        active = await self.bookings.count_active(user_id, resource_id, now)

        if active >= MAX_ACTIVE_BOOKINGS:
            raise BookingLimitError(
                f"Нельзя иметь больше {MAX_ACTIVE_BOOKINGS} активных "
                "бронирований одной переговорки"
            )

        booking = Booking(
            resource_id=resource_id,
            user_id=user_id,
            starts_at=starts_at,
            ends_at=ends_at,
            status=BookingStatus.PENDING,
            comment=comment,
            idempotency_key=idempotency_key,
            idempotency_hash=request_hash,
            calendar_data_stale=calendar_stale,
        )

        try:
            await self.bookings.create(booking)
            await self.session.commit()
        except IntegrityError:
            # Сюда приходят две разные ситуации: гонка по одному
            # Idempotency-Key и гонка по слоту (ограничение БД bookings_no_time_overlap).
            await self.session.rollback()

            replay = await self._replay(user_id, idempotency_key, request_hash)
            if replay is not None:
                return replay

            raise SlotTakenError("Это время уже занято") from None

        await self.session.refresh(booking)
        return booking

    async def _replay(
        self,
        user_id: int,
        idempotency_key: str,
        request_hash: str,
    ) -> Booking | None:
        existing = await self.bookings.get_by_idempotency_key(
            user_id,
            idempotency_key,
        )

        if existing is None:
            return None

        if existing.idempotency_hash != request_hash:
            raise IdempotencyMismatchError(
                "Idempotency-Key уже использован с другими данными"
            )

        return existing

    # -- чтение ------------------------------------------------------------

    async def list_bookings(self, **filters) -> tuple[list[Booking], int]:
        return await self.bookings.list_bookings(**filters)

    async def get_by_id(
        self,
        booking_id: int,
        user_id: int | None = None,
    ) -> Booking:
        booking = await self.bookings.get_by_id(booking_id)

        if booking is None:
            raise BookingNotFoundError("Бронирование не найдено")

        if user_id is not None and booking.user_id != user_id:
            raise BookingForbiddenError(
                "Бронирование принадлежит другому пользователю"
            )

        return booking

    # -- переходы состояний ------------------------------------------------

    async def confirm_booking(self, booking_id: int, user_id: int) -> Booking:
        booking = await self.get_by_id(booking_id, user_id)

        if booking.status != BookingStatus.PENDING:
            raise InvalidBookingStateError(
                "Подтвердить можно только ожидающее бронирование"
            )

        booking.status = BookingStatus.CONFIRMED
        await self.session.commit()
        await self.session.refresh(booking)
        return booking

    async def cancel_booking(self, booking_id: int, user_id: int) -> Booking:
        booking = await self.get_by_id(booking_id, user_id)

        if booking.status == BookingStatus.CANCELLED:
            raise InvalidBookingStateError("Бронирование уже отменено")

        booking.status = BookingStatus.CANCELLED
        await self.session.commit()
        await self.session.refresh(booking)
        return booking