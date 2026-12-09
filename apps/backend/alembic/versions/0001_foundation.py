"""Create Caravan foundation tables and PostGIS point columns.

Revision ID: 0001_foundation
Revises:
Create Date: 2026-12-08
"""
from alembic import op

from app.db.base import Base
from app import models  # noqa: F401 - register model metadata

revision = "0001_foundation"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("CREATE EXTENSION IF NOT EXISTS postgis")
    Base.metadata.create_all(bind=bind)
    if bind.dialect.name == "postgresql":
        # Coordinates remain portable numeric fields; PostGIS point columns provide indexed spatial access.
        for table in ("trip_destinations", "itinerary_stops", "custom_places"):
            op.execute(
                f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS location geometry(Point, 4326) "
                "GENERATED ALWAYS AS (ST_SetSRID(ST_MakePoint(longitude::double precision, latitude::double precision), 4326)) STORED"
            )
            op.execute(f"CREATE INDEX IF NOT EXISTS ix_{table}_location_gist ON {table} USING GIST (location)")


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        for table in ("custom_places", "itinerary_stops", "trip_destinations"):
            op.execute(f"DROP INDEX IF EXISTS ix_{table}_location_gist")
            op.execute(f"ALTER TABLE {table} DROP COLUMN IF EXISTS location")
    Base.metadata.drop_all(bind=bind)
