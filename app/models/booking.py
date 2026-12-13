
import enum
from datetime import datetime, timezone

from sqlalchemy import (
    DateTime,
    Enum,
    ForeignKey,
    Integer,
    String,
    Boolean,
    Index,
    UniqueConstraint,
    text,
)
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
        UniqueConstraint(
            "user_id",
            "idempotency_key",
            name="uq_booking_user_idempotency",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)

    resource_id: Mapped[int] = mapped_column(
        ForeignKey("resources.id"), nullable=False
    )
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id"), nullable=False
    )

    starts_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    ends_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )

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

    idempotency_key: Mapped[str | None] = mapped_column(
        String(36), nullable=True
    )
    idempotency_hash: Mapped[str | None] = mapped_column(
        String(64), nullable=True
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )

    owner = relationship("User", back_populates="bookings")
    resource = relationship("Resource", back_populates="bookings")
