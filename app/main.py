import asyncio
import logging
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from uuid import uuid4

import httpx
import yaml
from fastapi import FastAPI, Request
from sqlalchemy import text

from app.core.config import settings
from app.core.error_handlers import register_exception_handlers
from app.db.session import engine
from app.routers.auth import router as auth_router
from app.routers.bookings import router as bookings_router
from app.routers.equipment import router as equipment_router
from app.routers.resources import router as resources_router
from app.services.booking_cleanup import booking_cleanup_worker
from app.services.calendar import CalendarClient

logging.basicConfig(level=logging.INFO)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Один HTTP-клиент на приложение: соединения переиспользуются,
    # закрываются при остановке.
    app.state.http_client = httpx.AsyncClient(
        timeout=httpx.Timeout(
            settings.calendar_read_timeout,
            connect=settings.calendar_connect_timeout,
        ),
        limits=httpx.Limits(max_connections=20, max_keepalive_connections=10),
    )

    # Один клиент календаря на приложение: его кэш дней общий для всех
    # запросов, день запрашивается у внешнего сервиса один раз.
    app.state.calendar = CalendarClient(
        app.state.http_client,
        base_url=settings.calendar_base_url,
        connect_timeout=settings.calendar_connect_timeout,
        read_timeout=settings.calendar_read_timeout,
        retries=settings.calendar_retries,
    )

    cleanup_task = asyncio.create_task(booking_cleanup_worker())

    try:
        yield
    finally:
        cleanup_task.cancel()
        with suppress(asyncio.CancelledError):
            await cleanup_task

        await app.state.http_client.aclose()
        await engine.dispose()


app = FastAPI(
    title="Meeting Room Booking API",
    version="1.0.0",
    lifespan=lifespan,
)


# Swagger использует выданный контракт вместе с расширением, а не
# автоматически сгенерированные схемы ошибок FastAPI.
def contract_openapi() -> dict:
    if app.openapi_schema is None:
        path = Path(__file__).resolve().parents[1] / "openapi.yaml"
        app.openapi_schema = yaml.safe_load(path.read_text(encoding="utf-8"))
    return app.openapi_schema


app.openapi = contract_openapi


@app.middleware("http")
async def request_id_middleware(request: Request, call_next):
    request.state.request_id = str(uuid4())
    return await call_next(request)


register_exception_handlers(app)

app.include_router(auth_router, prefix="/api/v1")
app.include_router(resources_router, prefix="/api/v1")
app.include_router(bookings_router, prefix="/api/v1")
app.include_router(equipment_router, prefix="/api/v1")


@app.get("/api/v1/health", tags=["system"])
async def health():
    async with engine.connect() as connection:
        await connection.execute(text("SELECT 1"))
    return {"status": "ok"}
