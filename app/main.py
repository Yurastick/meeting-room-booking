
import asyncio
import logging
from uuid import uuid4
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request

from app.api.auth import router as auth_router
from app.api.resources import router as resources_router
from app.api.bookings import router as bookings_router
from app.db.session import engine
from app.services.booking_cleanup import booking_cleanup_worker
from app.core.error_handlers import register_exception_handlers


logging.basicConfig(level=logging.INFO)


@asynccontextmanager
async def lifespan(app: FastAPI):
    cleanup_task = asyncio.create_task(
        booking_cleanup_worker()
    )

    yield

    cleanup_task.cancel()

    try:
        await cleanup_task
    except asyncio.CancelledError:
        pass

    await engine.dispose()


app = FastAPI(
    title="Meeting Room Booking API",
    version="1.0.0",
    lifespan=lifespan,
)


@app.middleware("http")
async def request_id_middleware(request: Request, call_next):
    request.state.request_id = str(uuid4())
    return await call_next(request)


register_exception_handlers(app)

app.include_router(auth_router, prefix="/api/v1")
app.include_router(resources_router, prefix="/api/v1")
app.include_router(bookings_router, prefix="/api/v1")


@app.get("/api/v1/health", tags=["system"])
async def health():
    return {"status": "ok"}
