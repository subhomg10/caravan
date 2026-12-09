from app.db.base import Base


def test_core_trip_and_provenance_tables_are_registered():
    expected = {
        "users",
        "user_preferences",
        "trips",
        "trip_members",
        "trip_invitations",
        "trip_destinations",
        "trip_days",
        "itinerary_stops",
        "route_legs",
        "saved_places",
        "custom_places",
        "booking_references",
        "budgets",
        "budget_categories",
        "expenses",
        "trip_revisions",
        "data_provenance",
        "user_notes",
        "notification_preferences",
        "provider_configurations",
        "provider_health",
    }
    assert expected.issubset(set(Base.metadata.tables))


def test_itinerary_stop_has_edit_and_provenance_fields():
    stop_columns = set(Base.metadata.tables["itinerary_stops"].columns.keys())
    assert {"sort_order", "local_start_time", "local_end_time", "duration_minutes", "priority", "is_locked", "source_metadata"}.issubset(stop_columns)
