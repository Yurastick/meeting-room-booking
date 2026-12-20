"""
Единая точка перевода исключений в HTTP-ответы.

Соответствие «доменный код → HTTP-статус» живёт только здесь: доменные
исключения статуса не знают.
"""

from __future__ import annotations

import logging
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.responses import JSONResponse

from app.core.errors import DomainError

logger = logging.getLogger(__name__)

# Код ошибки → HTTP-статус. Единственное место в проекте, где это знание есть.
STATUS_BY_CODE = {
    "INVALID_REQUEST": 400,
    "UNAUTHORIZED": 401,
    "FORBIDDEN": 403,
    "NOT_FOUND": 404,
    "EQUIPMENT_NOT_ATTACHED": 404,
    "INVALID_STATE": 409,
    "SLOT_TAKEN": 409,
    "BOOKING_LIMIT_REACHED": 409,
    "IDEMPOTENCY_MISMATCH": 409,
    "RESOURCE_INACTIVE": 409,
    "EQUIPMENT_ALREADY_EXISTS": 409,
    "EQUIPMENT_IN_USE": 409,
    "EQUIPMENT_ALREADY_ATTACHED": 409,
    "VALIDATION_ERROR": 422,
    "NON_WORKING_DAY": 422,
    "CALENDAR_REJECTED": 422,
    "INTERNAL_ERROR": 500,
}

# Машинные коды для «транспортных» ошибок, у которых нет доменного исключения.
_STATUS_CODES = {
    400: "INVALID_REQUEST",
    401: "UNAUTHORIZED",
    403: "FORBIDDEN",
    404: "NOT_FOUND",
    405: "INVALID_REQUEST",
    409: "INVALID_STATE",
    415: "INVALID_REQUEST",
    422: "VALIDATION_ERROR",
    500: "INTERNAL_ERROR",
}

# Pydantic называет правила по-своему, контракт — по-своему.
_ISSUE_MAP = {
    "missing": "required",
    "greater_than": "minimum",
    "greater_than_equal": "minimum",
    "less_than": "maximum",
    "less_than_equal": "maximum",
    "string_too_short": "minLength",
    "string_too_long": "maxLength",
    "datetime_parsing": "format",
    "datetime_from_date_parsing": "format",
    "date_parsing": "format",
    "date_from_datetime_parsing": "format",
    "uuid_parsing": "format",
    "int_parsing": "format",
    "float_parsing": "format",
    "bool_parsing": "format",
}

# Служебные префиксы loc, которых нет в путях контракта ("body.ends_at" -> "ends_at").
_LOCATION_PREFIXES = {"body", "query", "path", "header", "cookie"}


def get_request_id(request: Request) -> str:
    return getattr(request.state, "request_id", None) or str(uuid4())


def error_response(
    request: Request,
    code: str,
    message: str,
    status_code: int,
    details: list | None = None,
    headers: dict | None = None,
) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={
            "error": {
                "code": code,
                "message": message,
                "details": details or [],
                "request_id": get_request_id(request),
            }
        },
        headers=headers,
    )


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(DomainError)
    async def domain_exception_handler(request: Request, exc: DomainError):
        status_code = STATUS_BY_CODE.get(exc.code, 500)
        headers = {"WWW-Authenticate": "Bearer"} if status_code == 401 else None

        if status_code >= 500:
            logger.error(
                "Доменная ошибка с неожиданным статусом: %s", exc.code, exc_info=exc
            )

        return error_response(
            request=request,
            code=exc.code,
            message=exc.message,
            status_code=status_code,
            details=exc.as_details(),
            headers=headers,
        )

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(
        request: Request,
        exc: RequestValidationError,
    ):
        details = []

        for error in exc.errors():
            location = [
                str(item)
                for item in error.get("loc", ())
                if str(item) not in _LOCATION_PREFIXES
            ]
            issue = error.get("type", "validation_error")

            details.append(
                {
                    "field": ".".join(location),
                    "issue": _ISSUE_MAP.get(issue, issue),
                    "message": error.get("msg", "Некорректное значение"),
                }
            )

        return error_response(
            request=request,
            code="VALIDATION_ERROR",
            message="Ошибка валидации запроса",
            status_code=422,
            details=details,
        )

    @app.exception_handler(StarletteHTTPException)
    async def http_exception_handler(
        request: Request,
        exc: StarletteHTTPException,
    ):
        return error_response(
            request=request,
            code=_STATUS_CODES.get(exc.status_code, "INTERNAL_ERROR"),
            message=str(exc.detail),
            status_code=exc.status_code,
            headers=exc.headers,
        )

    @app.exception_handler(Exception)
    async def general_exception_handler(
        request: Request,
        exc: Exception,
    ):
        # Без лога 500 неотличима от «ничего не произошло»: пишем стек.
        logger.exception(
            "Необработанная ошибка: %s %s", request.method, request.url.path
        )
        return error_response(
            request=request,
            code="INTERNAL_ERROR",
            message="Внутренняя ошибка сервера",
            status_code=500,
        )
