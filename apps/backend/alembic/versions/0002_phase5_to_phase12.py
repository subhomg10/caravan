"""Add persisted personal trip checklist items.

Revision ID: 0002_phase5_phase12
Revises: 0001_foundation
Create Date: 2026-12-09
"""
from alembic import op
import sqlalchemy as sa

from app.db.base import Base
from app import models  # noqa: F401 - register metadata

revision = "0002_phase5_phase12"
down_revision = "0001_foundation"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Create only newly introduced tables; existing trip data remains untouched.
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "itinerary_stops" in inspector.get_table_names():
        existing = {column["name"] for column in inspector.get_columns("itinerary_stops")}
        if "completed" not in existing:
            op.add_column("itinerary_stops", sa.Column("completed", sa.Boolean(), nullable=False, server_default=sa.false()))
        if "completed_at" not in existing:
            op.add_column("itinerary_stops", sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True))
    Base.metadata.create_all(bind=bind)


def downgrade() -> None:
    bind = op.get_bind()
    Base.metadata.tables["trip_checklist_items"].drop(bind=bind, checkfirst=True)
    inspector = sa.inspect(bind)
    if "itinerary_stops" in inspector.get_table_names():
        existing = {column["name"] for column in inspector.get_columns("itinerary_stops")}
        if "completed_at" in existing:
            op.drop_column("itinerary_stops", "completed_at")
        if "completed" in existing:
            op.drop_column("itinerary_stops", "completed")
