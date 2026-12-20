import hashlib
import json
import logging
from datetime import UTC, date, datetime, timedelta

from app.core.config import service_tz
from app.core.errors import (
    BookingForbiddenError,
    BookingLimitError,
    BookingNotFoundError,
    BookingValidationError,
    CalendarRejectedError,
    IdempotencyMismatchError,
    InvalidBookingStateError,
    NonWorkingDayError,
    ResourceInactiveError,
    ResourceNotFoundError,
    SlotTakenError,
)
from app.models.booking import Booking, BookingStatus
from app.repositories.unit_of_work import PersistenceConflict, UnitOfWork
from app.services.calendar import CalendarClient, CalendarRejected

logger = logging.getLogger(__name__)

MIN_DURATION = timedelta(minutes=15)
MAX_DURATION = timedelta(hours=8)

# Бриф: «У сотрудника не может быть больше 5 активных броней».
MAX_ACTIVE_BOOKINGS = 5

PENDING_TTL_MINUTES = 15

BOOKINGS_OVERLAP_CONSTRAINT = "bookings_no_time_overlap"
BOOKINGS_IDEMPOTENCY_CONSTRAINT = "uq_booking_user_idempotency"


class BookingService:
    """Сценарии работы с бронями. Про HTTP не знает."""

    def __init__(
        self,
        uow: UnitOfWork,
        calendar: CalendarClient | None = None,
    ) -> None:
        self.uow = uow
        self.calendar = calendar
        self.bookings = uow.bookings
        self.resources = uow.resources
        self.equipment = uow.equipment

    # -- создание ----------------------------------------------------------

    @staticmethod
    def _request_hash(data: dict) -> str:
        serialized = json.dumps(data, sort_keys=True, ensure_ascii=False)
        return hashlib.sha256(serialized.encode("utf-8")).hexdigest()

    @staticmethod
    def booking_day(starts_at: datetime) -> date:
        """День брони в часовом поясе сервиса — та же дата, что у availability."""
        return starts_at.astimezone(service_tz()).date()

    @staticmethod
    def _validate_time(starts_at: datetime, ends_at: datetime) -> None:
        if starts_at.tzinfo is None or ends_at.tzinfo is None:
            raise BookingValidationError(
                "Дата и время должны содержать часовой пояс",
                field="starts_at",
            )

        start_utc = starts_at.astimezone(UTC)
        end_utc = ends_at.astimezone(UTC)

        if end_utc <= start_utc:
            raise BookingValidationError(
                "Время окончания должно быть позже времени начала",
                field="ends_at",
            )

        if start_utc <= datetime.now(UTC):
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

        if starts_at.tzinfo is None or ends_at.tzinfo is None:
            raise BookingValidationError(
                "Дата и время должны содержать часовой пояс", field="starts_at"
            )

        # Отпечаток считается от момента времени в UTC: один и тот же момент,
        # записанный как +03:00 и как Z, — это одна операция, а не две.
        request_hash = self._request_hash(
            {
                "resource_id": resource_id,
                "starts_at": starts_at.astimezone(UTC).isoformat(),
                "ends_at": ends_at.astimezone(UTC).isoformat(),
                "comment": comment,
            }
        )

        # 1. Повтор по Idempotency-Key проверяется только чтением. Транзакцию
        #    после чтения закрываем, чтобы не держать соединение на время
        #    сетевого вызова календаря.
        replay = await self._replay(user_id, idempotency_key, request_hash)
        if replay is not None:
            return replay
        await self.uow.rollback()
        self._validate_time(starts_at, ends_at)

        # 2. Внешний календарь — до открытия транзакции.
        try:
            working_day, calendar_stale = await self.calendar.is_working_day(
                self.booking_day(starts_at)
            )
        except CalendarRejected as exc:
            # Календарь ответил отказом (4xx, 100, мусор): бронь не создаём.
            raise CalendarRejectedError(
                "Календарь отклонил запрос о дате брони",
                field="starts_at",
            ) from exc

        if not working_day:
            raise NonWorkingDayError(
                "Бронирование возможно только в рабочие дни",
                field="starts_at",
            )

        # 3. Новая транзакция: один сотрудник — один создатель брони.
        await self.bookings.lock_user(user_id)
        # Пока ожидали блокировку, конкурирующий запрос мог создать эту бронь.
        replay = await self._replay(user_id, idempotency_key, request_hash)
        if replay is not None:
            await self.uow.commit()
            return replay

        # Согласуем создание брони с изменением привязок оборудования.
        await self.equipment.lock_inventory(shared=True)
        resource = await self.resources.get_by_id(resource_id)
        if resource is None:
            raise ResourceNotFoundError("Переговорка не найдена")
        if not resource.is_active:
            raise ResourceInactiveError("Переговорка неактивна")

        self._validate_time(starts_at, ends_at)
        active = await self.bookings.count_active(user_id, datetime.now(UTC))
        if active >= MAX_ACTIVE_BOOKINGS:
            raise BookingLimitError(
                f"Нельзя иметь больше {MAX_ACTIVE_BOOKINGS} активных бронирований"
            )

        # Быстрый понятный отказ в обычном случае; EXCLUDE остаётся защитой
        # от параллельной вставки другим сотрудником.
        if await self.bookings.has_overlap(resource_id, starts_at, ends_at):
            raise SlotTakenError("Это время уже занято")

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
            async with self.uow.integrity_boundary():
                await self.bookings.create(booking)
                await self.uow.commit()
        except PersistenceConflict as exc:
            replay = await self._replay(user_id, idempotency_key, request_hash)
            if replay is not None:
                return replay

            if exc.constraint == BOOKINGS_OVERLAP_CONSTRAINT:
                raise SlotTakenError("Это время уже занято") from None

            # Прочие нарушения целостности — не «слот занят»: это наша ошибка,
            # клиент получит 500, а стек уйдёт в лог.
            logger.exception("Не удалось вставить бронь")
            raise

        await self.uow.refresh(booking)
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
        user_id: int,
        *,
        for_update: bool = False,
    ) -> Booking:
        booking = await self.bookings.get_by_id(booking_id, for_update=for_update)

        if booking is None:
            raise BookingNotFoundError("Бронирование не найдено")

        if booking.user_id != user_id:
            raise BookingForbiddenError("Бронирование принадлежит другому пользователю")

        return booking

    # -- переходы состояний ------------------------------------------------

    async def confirm_booking(self, booking_id: int, user_id: int) -> Booking:
        # Тот же порядок блокировок, что у триггера UPDATE: сначала
        # инвентарь, затем строка брони. Не держим строку в ожидании инвентаря.
        await self.equipment.lock_inventory(shared=True)
        booking = await self.get_by_id(booking_id, user_id, for_update=True)

        if booking.status != BookingStatus.PENDING:
            raise InvalidBookingStateError(
                "Подтвердить можно только ожидающее бронирование"
            )

        if booking.created_at <= datetime.now(UTC) - timedelta(
            minutes=PENDING_TTL_MINUTES
        ):
            booking.status = BookingStatus.CANCELLED
            await self.uow.commit()
            raise InvalidBookingStateError("Истёк срок подтверждения бронирования")

        booking.status = BookingStatus.CONFIRMED
        await self.uow.commit()
        await self.uow.refresh(booking)
        return booking

    async def cancel_booking(self, booking_id: int, user_id: int) -> Booking:
        await self.equipment.lock_inventory(shared=True)
        booking = await self.get_by_id(booking_id, user_id, for_update=True)

        if booking.status == BookingStatus.CANCELLED:
            raise InvalidBookingStateError("Бронирование уже отменено")

        booking.status = BookingStatus.CANCELLED
        await self.uow.commit()
        await self.uow.refresh(booking)
        return booking
