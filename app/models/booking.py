import enum
from datetime import UTC, datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import ExcludeConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base


class BookingStatus(str, enum.Enum):
    PENDING = "pending"
    CONFIRMED = "confirmed"
    CANCELLED = "cancelled"


class Booking(Base):
    __tablename__ = "bookings"

    __table_args__ = (
        Index("ix_bookings_resource_id", "resource_id"),
        Index("ix_bookings_user_id", "user_id"),
        Index("ix_bookings_resource_time", "resource_id", "starts_at", "ends_at"),
        Index("ix_bookings_user_status", "user_id", "status"),
        UniqueConstraint(
            "user_id",
            "idempotency_key",
            name="uq_booking_user_idempotency",
        ),
        # То же ограничение, что и в миграции 9787555e9263: модель — источник
        # схемы наравне с миграциями, autogenerate не должен пытаться его снять.
        ExcludeConstraint(
            (text("resource_id"), "="),
            (text("tstzrange(starts_at, ends_at, '[)')"), "&&"),
            name="bookings_no_time_overlap",
            where=text("status IN ('pending', 'confirmed')"),
            using="gist",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)

    resource_id: Mapped[int] = mapped_column(ForeignKey("resources.id"), nullable=False)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)

    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    status: Mapped[BookingStatus] = mapped_column(
        Enum(
            BookingStatus,
            name="booking_status",
            values_callable=lambda cls: [item.value for item in cls],
        ),
        nullable=False,
        default=BookingStatus.PENDING,
    )

    comment: Mapped[str | None] = mapped_column(String(500), nullable=True)

    calendar_data_stale: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )

    idempotency_key: Mapped[str | None] = mapped_column(String(36), nullable=True)
    idempotency_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(UTC),
    )

    owner = relationship("User", back_populates="bookings")
    resource = relationship("Resource", back_populates="bookings")
