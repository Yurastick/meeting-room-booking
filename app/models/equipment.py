from datetime import datetime

from sqlalchemy import (
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Table,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base

# Связь «переговорка — оборудование». Отдельная модель не нужна: у неё нет
# собственных атрибутов, только пара ключей.
resource_equipment = Table(
    "resource_equipment",
    Base.metadata,
    Column(
        "resource_id",
        ForeignKey("resources.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column(
        "equipment_id",
        ForeignKey("equipment.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Index("ix_resource_equipment_equipment_id", "equipment_id"),
)


class Equipment(Base):
    __tablename__ = "equipment"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(80), nullable=False, unique=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    resources = relationship(
        "Resource",
        secondary="resource_equipment",
        back_populates="equipment",
        passive_deletes=True,
    )
