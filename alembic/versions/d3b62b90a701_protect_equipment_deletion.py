"""Protect EQUIPMENT_IN_USE with database locks and a DELETE trigger.

Revision ID: d3b62b90a701
Revises: f2b8c1d4e6a7
"""
from alembic import op

revision = "d3b62b90a701"
down_revision = "f2b8c1d4e6a7"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Statement-level locks work even if someone changes data directly via SQL.
    # Shared for bookings, exclusive for changes to equipment or its links.
    op.execute("""
        CREATE FUNCTION lock_booking_inventory_shared() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            PERFORM pg_advisory_xact_lock_shared(2, 0);
            RETURN NULL;
        END;
        $$;
    """)
    op.execute("""
        CREATE FUNCTION lock_booking_inventory_exclusive() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            PERFORM pg_advisory_xact_lock(2, 0);
            RETURN NULL;
        END;
        $$;
    """)
    op.execute("""
        CREATE TRIGGER bookings_inventory_lock
        BEFORE INSERT OR UPDATE OF resource_id, status, ends_at ON bookings
        FOR EACH STATEMENT EXECUTE FUNCTION lock_booking_inventory_shared();
    """)
    op.execute("""
        CREATE TRIGGER equipment_inventory_lock
        BEFORE DELETE ON equipment
        FOR EACH STATEMENT EXECUTE FUNCTION lock_booking_inventory_exclusive();
    """)
    op.execute("""
        CREATE TRIGGER resource_equipment_inventory_lock
        BEFORE INSERT OR UPDATE OR DELETE ON resource_equipment
        FOR EACH STATEMENT EXECUTE FUNCTION lock_booking_inventory_exclusive();
    """)
    # Check before cascading deletion of the room/equipment links.
    op.execute("""
        CREATE FUNCTION reject_used_equipment_delete() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            IF EXISTS (
                SELECT 1
                FROM resource_equipment re
                JOIN bookings b ON b.resource_id = re.resource_id
                WHERE re.equipment_id = OLD.id
                  AND b.status IN ('pending', 'confirmed')
                  AND b.ends_at > clock_timestamp()
            ) THEN
                RAISE EXCEPTION 'Equipment is in use'
                    USING ERRCODE = '23514',
                          CONSTRAINT = 'equipment_no_active_bookings';
            END IF;
            RETURN OLD;
        END;
        $$;
    """)
    op.execute("""
        CREATE TRIGGER equipment_no_active_bookings
        BEFORE DELETE ON equipment FOR EACH ROW
        EXECUTE FUNCTION reject_used_equipment_delete();
    """)


def downgrade() -> None:
    op.execute("DROP TRIGGER equipment_no_active_bookings ON equipment")
    op.execute("DROP TRIGGER resource_equipment_inventory_lock ON resource_equipment")
    op.execute("DROP TRIGGER equipment_inventory_lock ON equipment")
    op.execute("DROP TRIGGER bookings_inventory_lock ON bookings")
    op.execute("DROP FUNCTION reject_used_equipment_delete()")
    op.execute("DROP FUNCTION lock_booking_inventory_exclusive()")
    op.execute("DROP FUNCTION lock_booking_inventory_shared()")
