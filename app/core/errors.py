"""
Доменные ошибки сервиса.

Ошибка несёт машинный код (``error.code``) и детализацию по полю. HTTP-статус
ей не принадлежит: соответствие «код → статус» задано в одном месте —
в обработчике исключений (``app/core/error_handlers.py``). Слой ``services``
по-прежнему не знает про FastAPI.
"""

from __future__ import annotations

from typing import Any


class DomainError(Exception):
    """Базовая доменная ошибка."""

    code = "INTERNAL_ERROR"
    issue = "business_rule"

    def __init__(
        self,
        message: str,
        *,
        field: str = "",
        issue: str | None = None,
        details: list[dict[str, Any]] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.field = field
        self.issue = issue or self.issue
        self.details = details

    def as_details(self) -> list[dict[str, Any]]:
        """Детализация для ``error.details`` в формате контракта."""
        if self.details is not None:
            return self.details

        if self.field:
            return [
                {
                    "field": self.field,
                    "issue": self.issue,
                    "message": self.message,
                }
            ]

        return []


class BadRequestError(DomainError):
    code = "INVALID_REQUEST"


class ValidationError(DomainError):
    code = "VALIDATION_ERROR"


class NotFoundError(DomainError):
    code = "NOT_FOUND"


class ForbiddenError(DomainError):
    code = "FORBIDDEN"


class UnauthorizedError(DomainError):
    code = "UNAUTHORIZED"


class ConflictError(DomainError):
    code = "INVALID_STATE"


# ---------------------------------------------------------------------------
# Брони
# ---------------------------------------------------------------------------


class BookingNotFoundError(NotFoundError):
    pass


class BookingForbiddenError(ForbiddenError):
    pass


class InvalidBookingStateError(ConflictError):
    pass


class BookingValidationError(ValidationError):
    pass


class NonWorkingDayError(ValidationError):
    code = "NON_WORKING_DAY"


class CalendarRejectedError(ValidationError):
    code = "CALENDAR_REJECTED"


class BookingLimitError(ConflictError):
    code = "BOOKING_LIMIT_REACHED"


class IdempotencyMismatchError(ConflictError):
    code = "IDEMPOTENCY_MISMATCH"


class SlotTakenError(ConflictError):
    code = "SLOT_TAKEN"


# ---------------------------------------------------------------------------
# Переговорки
# ---------------------------------------------------------------------------


class ResourceNotFoundError(NotFoundError):
    pass


class ResourceInactiveError(ConflictError):
    code = "RESOURCE_INACTIVE"


# ---------------------------------------------------------------------------
# Оборудование (расширение контракта)
# ---------------------------------------------------------------------------


class EquipmentNotFoundError(NotFoundError):
    pass


class EquipmentAlreadyExistsError(ConflictError):
    code = "EQUIPMENT_ALREADY_EXISTS"


class EquipmentInUseError(ConflictError):
    code = "EQUIPMENT_IN_USE"


class EquipmentAlreadyAttachedError(ConflictError):
    code = "EQUIPMENT_ALREADY_ATTACHED"


class EquipmentNotAttachedError(NotFoundError):
    code = "EQUIPMENT_NOT_ATTACHED"
