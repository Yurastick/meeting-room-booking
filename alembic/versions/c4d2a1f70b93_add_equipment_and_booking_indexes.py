"""add equipment and booking indexes

Revision ID: c4d2a1f70b93
Revises: ae990a4d65ca
Create Date: 2026-12-13 19:10:00.000000

Расширение контракта: справочник оборудования и связь с переговорками.
Плюс индексы под фактические запросы: список броней по переговорке и подсчёт
активных броней сотрудника.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'c4d2a1f70b93'
down_revision: Union[str, Sequence[str], None] = 'ae990a4d65ca'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'equipment',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('name', sa.String(length=80), nullable=False),
        sa.Column(
            'created_at',
            sa.DateTime(timezone=True),
            server_default=sa.text('now()'),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('name', name='uq_equipment_name'),
    )

    op.create_table(
        'resource_equipment',
        sa.Column('resource_id', sa.Integer(), nullable=False),
        sa.Column('equipment_id', sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ['resource_id'], ['resources.id'], ondelete='CASCADE'
        ),
        sa.ForeignKeyConstraint(
            ['equipment_id'], ['equipment.id'], ondelete='CASCADE'
        ),
        sa.PrimaryKeyConstraint('resource_id', 'equipment_id'),
    )
    op.create_index(
        'ix_resource_equipment_equipment_id',
        'resource_equipment',
        ['equipment_id'],
        unique=False,
    )

    op.create_index(
        'ix_bookings_resource_time',
        'bookings',
        ['resource_id', 'starts_at', 'ends_at'],
        unique=False,
    )
    op.create_index(
        'ix_bookings_user_status',
        'bookings',
        ['user_id', 'status'],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index('ix_bookings_user_status', table_name='bookings')
    op.drop_index('ix_bookings_resource_time', table_name='bookings')
    op.drop_index(
        'ix_resource_equipment_equipment_id',
        table_name='resource_equipment',
    )
    op.drop_table('resource_equipment')
    op.drop_table('equipment')