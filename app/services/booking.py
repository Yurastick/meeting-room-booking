
import hashlib
import json
from datetime import datetime, timedelta, timezone

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.booking import Booking, BookingStatus
from app.repositories.booking import BookingRepository
from app.repositories.resource import ResourceRepository
from app.services.calendar import CalendarClient


class BookingError(Exception):
    pass


class BookingNotFoundError(BookingError):
    pass


class BookingForbiddenError(BookingError):
    pass


class InvalidBookingStateError(BookingError):
    pass


class ResourceNotFoundError(BookingError):
    pass


class ResourceInactiveError(BookingError):
    pass


class BookingValidationError(BookingError):
    pass


class BookingLimitError(BookingError):
    pass


class IdempotencyMismatchError(BookingError):
    pass


class SlotTakenError(BookingError):
    pass


class BookingService:
    def __init__(self, session: AsyncSession):
        self.session = session
        self.bookings = BookingRepository(session)
        self.resources = ResourceRepository(session)
        self.calendar = CalendarClient(settings.calendar_base_url)

    @staticmethod
    def _make_hash(data: dict) -> str:
        serialized = json.dumps(
            data,
            sort_keys=True,
            ensure_ascii=False,
        )
        return hashlib.sha256(
            serialized.encode("utf-8")
        ).hexdigest()

    @staticmethod
    def _validate_time(
        starts_at: datetime,
        ends_at: datetime,
    ) -> None:
        if starts_at.tzinfo is None or ends_at.tzinfo is None:
            raise BookingValidationError(
                "Дата и время должны содержать часовой пояс"
            )

        start_utc = starts_at.astimezone(timezone.utc)
        end_utc = ends_at.astimezone(timezone.utc)

        if end_utc <= start_utc:
            raise BookingValidationError(
                "Время окончания должно быть позже времени начала"
            )

        if start_utc <= datetime.now(timezone.utc):
            raise BookingValidationError(
                "Нельзя создать бронирование в прошлом"
            )

        duration = end_utc - start_utc

        if duration < timedelta(minutes=15):
            raise BookingValidationError(
                "Минимальная продолжительность — 15 минут"
            )

        if duration > timedelta(hours=8):
            raise BookingValidationError(
                "Максимальная продолжительность — 8 часов"
            )

        if (
            starts_at.minute % 15 != 0
            or starts_at.second != 0
            or starts_at.microsecond != 0
        ):
            raise BookingValidationError(
                "Время начала должно быть кратно 15 минутам"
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
        self._validate_time(starts_at, ends_at)

        request_data = {
            "resource_id": resource_id,
            "starts_at": starts_at.isoformat(),
            "ends_at": ends_at.isoformat(),
            "comment": comment,
        }
        request_hash = self._make_hash(request_data)

        existing = await self.bookings.get_by_idempotency_key(
            user_id,
            idempotency_key,
        )

        if existing:
            if existing.idempotency_hash != request_hash:
                raise IdempotencyMismatchError(
                    "Idempotency-Key уже использован с другими данными"
                )
            return existing

        resource = await self.resources.get_by_id(resource_id)

        if resource is None:
            raise ResourceNotFoundError("Переговорка не найдена")

        if not resource.is_active:
            raise ResourceInactiveError("Переговорка неактивна")

        working_day, calendar_stale = (
            await self.calendar.is_working_day(starts_at.date())
        )

        if not working_day:
            raise BookingValidationError(
                "Бронирование возможно только в рабочие дни"
            )

        active_count = await self.bookings.count_active_by_user(user_id)

        if active_count >= 5:
            raise BookingLimitError(
                "Нельзя иметь больше 5 активных бронирований"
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
            await self.session.refresh(booking)
            return booking

        except IntegrityError:
            await self.session.rollback()

            existing = await self.bookings.get_by_idempotency_key(
                user_id,
                idempotency_key,
            )

            if existing:
                if existing.idempotency_hash != request_hash:
                    raise IdempotencyMismatchError(
                        "Idempotency-Key уже использован с другими данными"
                    )
                return existing

            raise SlotTakenError("Это время уже занято")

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
                "Вы не можете просматривать чужое бронирование"
            )

        return booking

    async def confirm_booking(
        self,
        booking_id: int,
        user_id: int,
    ) -> Booking:
        booking = await self.get_by_id(booking_id, user_id)

        if booking.status != BookingStatus.PENDING:
            raise InvalidBookingStateError(
                "Подтвердить можно только ожидающее бронирование"
            )

        booking.status = BookingStatus.CONFIRMED
        await self.session.commit()
        await self.session.refresh(booking)
        return booking

    async def cancel_booking(
        self,
        booking_id: int,
        user_id: int,
    ) -> Booking:
        booking = await self.get_by_id(booking_id, user_id)

        if booking.status == BookingStatus.CANCELLED:
            raise InvalidBookingStateError(
                "Бронирование уже отменено"
            )

        booking.status = BookingStatus.CANCELLED
        await self.session.commit()
        await self.session.refresh(booking)
        return booking

    async def cancel_expired_bookings(self) -> int:
        expiration_time = datetime.now(timezone.utc) - timedelta(
            minutes=15
        )

        expired = await self.bookings.get_expired_pending(
            expiration_time
        )

        for booking in expired:
            booking.status = BookingStatus.CANCELLED

        if expired:
            await self.session.commit()

        return len(expired)
