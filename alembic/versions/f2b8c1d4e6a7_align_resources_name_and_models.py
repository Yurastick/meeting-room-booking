"""align resources.name and schema with models

Revision ID: f2b8c1d4e6a7
Revises: c4d2a1f70b93
Create Date: 2026-12-20 22:00:00.000000

Схема приводится в соответствие с моделью:
* resources.name — VARCHAR(120), как максимальная длина в схеме запроса;
* составные индексы bookings, которые раньше снимались и создавались заново
  соседними миграциями, теперь создаются один раз — в create_core_tables.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'f2b8c1d4e6a7'
down_revision: Union[str, Sequence[str], None] = 'c4d2a1f70b93'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.alter_column(
        'resources',
        'name',
        existing_type=sa.String(length=150),
        type_=sa.String(length=120),
        existing_nullable=False,
    )


def downgrade() -> None:
    op.alter_column(
        'resources',
        'name',
        existing_type=sa.String(length=120),
        type_=sa.String(length=150),
        existing_nullable=False,
    )
