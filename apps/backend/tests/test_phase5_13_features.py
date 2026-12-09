import json
from datetime import date, timedelta
from decimal import Decimal

import pytest

from app.providers.gemini import GeminiAdapter
from app.providers.frankfurter import convert_currency
from app.providers.weatherapi import get_forecast


def register(client, email="phase5@example.com"):
    response = client.post("/api/v1/auth/register", json={
        "email": email,
        "display_name": "Caravan Tester",
        "password": "this-is-a-long-test-password",
    })
    assert response.status_code == 201, response.text
    payload = response.json()
    return payload["access_token"], payload["user"]


def create_trip(client, token, start=None, days=3):
    start = start or date.today() + timedelta(days=20)
    end = start + timedelta(days=days - 1)
    response = client.post("/api/v1/trips", headers={"Authorization": f"Bearer {token}"}, json={
        "title": "Test journey", "destination": "Lisbon, Portugal",
        "start_date": start.isoformat(), "end_date": end.isoformat(),
        "traveller_count": 2, "pace": "balanced", "interests": ["food", "culture"],
        "budget_total": 1000, "budget_currency": "EUR", "notes": "Avoid rushed mornings.",
    })
    assert response.status_code == 201, response.text
    return response.json()


@pytest.mark.anyio
async def test_generate_ai_itinerary_and_refuse_implicit_overwrite(client, monkeypatch):
    token, _ = register(client)
    trip = create_trip(client, token)
    generated = {"days": []}
    for day in range(1, 4):
        generated["days"].append({
            "day_number": day,
            "summary": f"A thoughtful day {day}",
            "stops": [
                {"name": f"Explore the old town area {day}", "category": "culture", "start_time": "09:30", "duration_minutes": 90, "description": "A flexible, area-level suggestion; verify details."},
                {"name": f"Local lunch break {day}", "category": "food", "start_time": "12:30", "duration_minutes": 75, "description": "Choose a currently open place nearby."},
            ],
        })

    async def fake_generate(self, **kwargs):
        return json.dumps(generated), "test-model"

    monkeypatch.setattr(GeminiAdapter, "generate", fake_generate)
    response = client.post(f"/api/v1/trips/{trip['id']}/itinerary/generate", headers={"Authorization": f"Bearer {token}"}, json={})
    assert response.status_code == 201, response.text
    payload = response.json()
    assert payload["total_days"] == 3
    assert payload["total_stops"] == 6
    assert payload["days"][0]["stops"][0]["verification_required"] is True
    assert payload["days"][0]["stops"][0]["latitude"] is None

    conflict = client.post(f"/api/v1/trips/{trip['id']}/itinerary/generate", headers={"Authorization": f"Bearer {token}"}, json={})
    assert conflict.status_code == 409
    first_stop_id = payload["days"][0]["stops"][0]["id"]
    locked = client.patch(f"/api/v1/trips/{trip['id']}/itinerary/stops/{first_stop_id}", headers={"Authorization": f"Bearer {token}"}, json={"is_locked": True})
    assert locked.status_code == 200
    protected_regeneration = client.post(f"/api/v1/trips/{trip['id']}/itinerary/generate", headers={"Authorization": f"Bearer {token}"}, json={"replace_existing": True})
    assert protected_regeneration.status_code == 409
    assert protected_regeneration.json()["detail"]["code"] == "locked_itinerary_stops"


def test_itinerary_requires_dates_and_authenticated_user(client):
    token, _ = register(client)
    response = client.post("/api/v1/trips", headers={"Authorization": f"Bearer {token}"}, json={"destination": "Rome"})
    trip = response.json()
    missing_auth = client.get(f"/api/v1/trips/{trip['id']}/itinerary")
    assert missing_auth.status_code == 401
    response = client.post(f"/api/v1/trips/{trip['id']}/itinerary/generate", headers={"Authorization": f"Bearer {token}"}, json={})
    assert response.status_code == 422


def test_manual_itinerary_create_edit_complete_reorder_delete(client):
    token, _ = register(client)
    trip = create_trip(client, token, days=2)
    headers = {"Authorization": f"Bearer {token}"}
    first = client.post(f"/api/v1/trips/{trip['id']}/itinerary/stops", headers=headers, json={"day_number": 1, "name": "Museum stop", "category": "culture", "start_time": "10:00", "duration_minutes": 90})
    second = client.post(f"/api/v1/trips/{trip['id']}/itinerary/stops", headers=headers, json={"day_number": 1, "name": "Lunch break", "category": "food"})
    assert first.status_code == 201 and second.status_code == 201
    first_id = first.json()["id"]
    second_id = second.json()["id"]
    day_id = client.get(f"/api/v1/trips/{trip['id']}/itinerary", headers=headers).json()["days"][0]["id"]
    reorder = client.put(f"/api/v1/trips/{trip['id']}/itinerary/days/{day_id}/reorder", headers=headers, json={"stop_ids": [second_id, first_id]})
    assert reorder.status_code == 200
    updated = client.patch(f"/api/v1/trips/{trip['id']}/itinerary/stops/{first_id}", headers=headers, json={"name": "Updated museum", "completed": True, "is_locked": True})
    assert updated.status_code == 200 and updated.json()["completed"] is True
    moved = client.patch(f"/api/v1/trips/{trip['id']}/itinerary/stops/{second_id}", headers=headers, json={"day_number": 2})
    assert moved.status_code == 200
    protected = client.delete(f"/api/v1/trips/{trip['id']}/itinerary/stops/{first_id}", headers=headers)
    assert protected.status_code == 409
    unlocked = client.patch(f"/api/v1/trips/{trip['id']}/itinerary/stops/{first_id}", headers=headers, json={"is_locked": False})
    assert unlocked.status_code == 200
    deleted = client.delete(f"/api/v1/trips/{trip['id']}/itinerary/stops/{first_id}", headers=headers)
    assert deleted.status_code == 204


def test_budget_expense_and_currency_conversion(client, monkeypatch):
    token, _ = register(client)
    trip = create_trip(client, token)
    headers = {"Authorization": f"Bearer {token}"}
    updated = client.put(f"/api/v1/trips/{trip['id']}/budget", headers=headers, json={
        "total_amount": 1200, "currency": "EUR", "is_per_person": False, "people_count": 2,
        "categories": [{"category": "food", "planned_amount": 200}, {"category": "transport", "planned_amount": 150}],
    })
    assert updated.status_code == 200, updated.text
    expense = client.post(f"/api/v1/trips/{trip['id']}/expenses", headers=headers, json={
        "category": "food", "amount": 25, "currency": "EUR", "expense_date": date.today().isoformat(), "note": "Dinner",
    })
    assert expense.status_code == 201
    payload = client.get(f"/api/v1/trips/{trip['id']}/budget", headers=headers).json()
    assert payload["currency"] == "EUR"
    assert payload["spent_by_currency"]["EUR"] == "25.00"
    assert payload["budget_target_total"] == "1200.00"
    assert payload["spent_in_budget_currency"] == "25.00"
    assert payload["remaining_in_budget_currency"] == "1175.00"
    assert len(payload["categories"]) == 2

    async def fake_convert(amount, source, target, on_date=None):
        return {"converted_amount": str(amount * Decimal("0.9")), "rate": "0.9", "from_currency": source, "to_currency": target, "provider": "test", "rate_date": "2026-12-09"}

    monkeypatch.setattr("app.routers.finance.convert_currency", fake_convert)
    converted = client.post("/api/v1/currency/convert", json={"amount": 100, "from_currency": "USD", "to_currency": "EUR"})
    assert converted.status_code == 200
    assert converted.json()["converted_amount"] == "90.0"


def test_weather_endpoint_uses_provider_adapter(client, monkeypatch):
    async def fake_forecast(query, days, alerts):
        return {"location": {"name": query}, "forecast": [], "provider": "test"}
    monkeypatch.setattr("app.routers.travel.settings.openweather_api_key", None)
    monkeypatch.setattr("app.routers.travel.get_weatherapi_forecast", fake_forecast)
    response = client.get("/api/v1/travel/weather", params={"query": "Siliguri", "days": 3})
    assert response.status_code == 200
    assert response.json()["location"]["name"] == "Siliguri"


def test_events_reports_missing_ticketmaster_key_without_fake_results(client):
    response = client.get("/api/v1/travel/events", params={"city": "Siliguri"})
    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "events_not_configured"


def test_trip_checklist_and_booking_references(client):
    token, _ = register(client)
    trip = create_trip(client, token)
    headers = {"Authorization": f"Bearer {token}"}
    item = client.post(f"/api/v1/trips/{trip['id']}/essentials", headers=headers, json={"title": "Check passport validity", "category": "documents"})
    assert item.status_code == 201
    item_id = item.json()["id"]
    checked = client.patch(f"/api/v1/trips/{trip['id']}/essentials/{item_id}", headers=headers, json={"is_checked": True})
    assert checked.status_code == 200 and checked.json()["is_checked"] is True
    listed = client.get(f"/api/v1/trips/{trip['id']}/essentials", headers=headers)
    assert listed.json()["completed"] == 1
    booking = client.post(f"/api/v1/trips/{trip['id']}/bookings", headers=headers, json={"category": "stay", "label": "Hotel confirmation", "confirmation_reference": "REF-123"})
    assert booking.status_code == 201
    assert len(client.get(f"/api/v1/trips/{trip['id']}/bookings", headers=headers).json()["bookings"]) == 1


def test_routes_returns_google_maps_link_without_api_key(client, monkeypatch):
    # Keep the test independent from the private local .env credentials.
    monkeypatch.setattr("app.providers.google_routes.settings.google_maps_routes_key", None)
    monkeypatch.setattr("app.providers.google_routes.settings.google_maps_routes_keys", None)
    monkeypatch.setattr("app.providers.google_routes.settings.google_maps_server_key", None)
    monkeypatch.setattr("app.providers.google_routes.settings.google_maps_server_keys", None)
    token, _ = register(client)
    trip = create_trip(client, token)
    response = client.post(f"/api/v1/trips/{trip['id']}/route", headers={"Authorization": f"Bearer {token}"}, json={"origin": "Siliguri", "destination": "Darjeeling", "mode": "drive"})
    assert response.status_code == 200
    assert response.json()["status"] == "external_map_only"
    assert "google.com/maps/dir" in response.json()["google_maps_url"]
    assert "travelmode=driving" in response.json()["google_maps_url"]


@pytest.mark.anyio
async def test_ask_caravan_chat_public_mode_and_trip_context(client, monkeypatch):
    async def fake_generate(self, **kwargs):
        assert "SAVED TRIP CONTEXT" in kwargs["user_text"]
        return "Make room for a slow morning.", "test-model"
    monkeypatch.setattr(GeminiAdapter, "generate", fake_generate)
    token, _ = register(client)
    trip = create_trip(client, token)
    response = client.post("/api/v1/assistant/chat", headers={"Authorization": f"Bearer {token}"}, json={"message": "What should I keep flexible?", "trip_id": trip["id"]})
    assert response.status_code == 200
    assert response.json()["trip_context_attached"] is True


def test_provider_status_reports_new_adapters(client):
    response = client.get("/api/v1/providers/status")
    assert response.status_code == 200
    providers = {item["provider"]: item for item in response.json()["providers"]}
    assert providers["gemini"]["adapter_state"] == "live_adapter_configured"
    assert providers["weatherapi"]["adapter_state"] == "live_adapter_configured"
    assert providers["frankfurter"]["adapter_state"] == "live_adapter_available"


@pytest.mark.anyio
async def test_frankfurter_historical_rate_uses_v2_date_query_parameter(monkeypatch):
    from app.providers import frankfurter

    captured = {}

    class FakeResponse:
        status_code = 200
        def json(self):
            return [{"date": "2026-12-01", "base": "USD", "quote": "EUR", "rate": 0.92}]

    class FakeClient:
        def __init__(self, *args, **kwargs): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *args): return False
        async def get(self, url, params):
            captured["url"] = url
            captured["params"] = params
            return FakeResponse()

    monkeypatch.setattr(frankfurter.httpx, "AsyncClient", FakeClient)
    converted = await frankfurter.convert_currency(Decimal("10"), "USD", "EUR", date(2026, 12, 1))
    assert captured["url"].endswith("/rates")
    assert captured["params"]["date"] == "2026-12-01"
    assert converted["converted_amount"] == "9.20"


def test_manual_same_day_edit_does_not_reorder_stop(client):
    token, _ = register(client, "same-day-order@example.com")
    trip = create_trip(client, token, days=2)
    headers = {"Authorization": f"Bearer {token}"}
    first = client.post(f"/api/v1/trips/{trip['id']}/itinerary/stops", headers=headers, json={"day_number": 1, "name": "First", "category": "activity"}).json()
    second = client.post(f"/api/v1/trips/{trip['id']}/itinerary/stops", headers=headers, json={"day_number": 1, "name": "Second", "category": "activity"}).json()
    before = client.get(f"/api/v1/trips/{trip['id']}/itinerary", headers=headers).json()
    before_ids = [stop["id"] for stop in before["days"][0]["stops"]]
    changed = client.patch(f"/api/v1/trips/{trip['id']}/itinerary/stops/{first['id']}", headers=headers, json={"name": "First updated", "day_number": 1})
    assert changed.status_code == 200
    after = client.get(f"/api/v1/trips/{trip['id']}/itinerary", headers=headers).json()
    after_ids = [stop["id"] for stop in after["days"][0]["stops"]]
    assert after_ids == before_ids == [first["id"], second["id"]]


def test_locked_stop_cannot_be_edited_or_deleted_until_unlocked(client):
    token, _ = register(client, "locked-stop@example.com")
    trip = create_trip(client, token, days=1)
    headers = {"Authorization": f"Bearer {token}"}
    stop = client.post(f"/api/v1/trips/{trip['id']}/itinerary/stops", headers=headers, json={"day_number": 1, "name": "Protected stop", "category": "culture"}).json()
    locked = client.patch(f"/api/v1/trips/{trip['id']}/itinerary/stops/{stop['id']}", headers=headers, json={"is_locked": True})
    assert locked.status_code == 200
    rejected_edit = client.patch(f"/api/v1/trips/{trip['id']}/itinerary/stops/{stop['id']}", headers=headers, json={"name": "Changed"})
    rejected_delete = client.delete(f"/api/v1/trips/{trip['id']}/itinerary/stops/{stop['id']}", headers=headers)
    progress = client.patch(f"/api/v1/trips/{trip['id']}/itinerary/stops/{stop['id']}", headers=headers, json={"completed": True})
    assert rejected_edit.status_code == 409
    assert rejected_delete.status_code == 409
    assert progress.status_code == 200
    unlock = client.patch(f"/api/v1/trips/{trip['id']}/itinerary/stops/{stop['id']}", headers=headers, json={"is_locked": False})
    assert unlock.status_code == 200
