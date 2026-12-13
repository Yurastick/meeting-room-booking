"""prevent overlapping bookings

Revision ID: 9787555e9263
Revises: 1978198185d8
Create Date: 2026-12-13 15:01:08.737744

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '9787555e9263'
down_revision: Union[str, Sequence[str], None] = '1978198185d8'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS btree_gist")

    op.execute("""
        ALTER TABLE bookings
        ADD CONSTRAINT bookings_no_time_overlap
        EXCLUDE USING gist (
            resource_id WITH =,
            tstzrange(starts_at, ends_at, '[)') WITH &&
        )
        WHERE (status IN ('pending', 'confirmed'))
    """)


def downgrade() -> None:
    op.execute("""
        ALTER TABLE bookings
        DROP CONSTRAINT IF EXISTS bookings_no_time_overlap
    """)