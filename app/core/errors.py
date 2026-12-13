"""
Доменные ошибки сервиса.

Здесь закреплены машинные коды (``error.code``) и HTTP-статусы — это
единственное место в проекте, где правило домена превращается в HTTP-ответ.
Слои ``services`` и ``repositories`` бросают эти исключения и ничего не знают
про FastAPI.
"""

from __future__ import annotations

from typing import Any


class DomainError(Exception):
    """Базовая доменная ошибка."""

    code = "INTERNAL_ERROR"
    status_code = 500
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
    status_code = 400


class ValidationError(DomainError):
    code = "VALIDATION_ERROR"
    status_code = 422


class NotFoundError(DomainError):
    code = "NOT_FOUND"
    status_code = 404


class ForbiddenError(DomainError):
    code = "FORBIDDEN"
    status_code = 403


class UnauthorizedError(DomainError):
    code = "UNAUTHORIZED"
    status_code = 401


class ConflictError(DomainError):
    code = "INVALID_STATE"
    status_code = 409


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
