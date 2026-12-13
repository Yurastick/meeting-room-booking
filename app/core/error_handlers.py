
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.responses import JSONResponse


def get_request_id(request: Request) -> str:
    return getattr(request.state, "request_id", str(uuid4()))


def error_response(
    request: Request,
    code: str,
    message: str,
    status_code: int,
    details: list | None = None,
    headers: dict | None = None,
):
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


def get_http_error_code(status_code: int, detail: str) -> str:
    message = detail.lower()

    if "уже занято" in message or "slot" in message:
        return "SLOT_TAKEN"
    if "idempotency" in message or "ключ" in message:
        return "IDEMPOTENCY_MISMATCH"
    if "лимит" in message:
        return "BOOKING_LIMIT_REACHED"
    if "неактив" in message:
        return "RESOURCE_INACTIVE"

    codes = {
        400: "INVALID_REQUEST",
        401: "INVALID_REQUEST",
        403: "FORBIDDEN",
        404: "NOT_FOUND",
        409: "INVALID_STATE",
        422: "VALIDATION_ERROR",
        500: "INTERNAL_ERROR",
    }
    return codes.get(status_code, "INTERNAL_ERROR")


def register_exception_handlers(app: FastAPI):

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(
        request: Request,
        exc: RequestValidationError,
    ):
        details = []

        for error in exc.errors():
            location = error.get("loc", ())
            details.append({
                "field": ".".join(str(item) for item in location),
                "issue": error.get("type", "validation_error"),
                "message": error.get("msg", "Некорректное значение"),
            })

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
        detail = str(exc.detail)

        return error_response(
            request=request,
            code=get_http_error_code(exc.status_code, detail),
            message=detail,
            status_code=exc.status_code,
            headers=exc.headers,
        )

    @app.exception_handler(Exception)
    async def general_exception_handler(
        request: Request,
        exc: Exception,
    ):
        return error_response(
            request=request,
            code="INTERNAL_ERROR",
            message="Внутренняя ошибка сервера",
            status_code=500,
        )
