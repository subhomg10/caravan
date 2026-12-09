import json


def _token(client):
    client.post("/api/v1/auth/register", json={"email": "planner@example.com", "password": "very-secure-test-password", "display_name": "Planner"})
    response = client.post("/api/v1/auth/login", json={"email": "planner@example.com", "password": "very-secure-test-password"})
    return response.json()["access_token"]


def _place(place_id, name, lat, lng, types):
    return {
        "id": place_id,
        "displayName": {"text": name},
        "formattedAddress": f"{name}, Test City",
        "location": {"latitude": lat, "longitude": lng},
        "types": types,
        "primaryType": types[0] if types else "tourist_attraction",
        "googleMapsUri": f"https://maps.google.com/?q={place_id}",
    }


def test_guest_smart_planner_returns_verified_stops_routes_and_budget(client, monkeypatch):
    import app.routers.planner as planner
    from app.providers.gemini import GeminiAdapter

    monkeypatch.setattr(planner.settings, "google_maps_server_key", "test-google-key")
    monkeypatch.setattr(planner.settings, "gemini_api_key", "test-gemini-key")

    candidates = [
        _place("p1", "City Museum", 26.1, 91.7, ["museum"]),
        _place("p2", "Riverfront Park", 26.11, 91.71, ["park"]),
        _place("p3", "Heritage Market", 26.12, 91.72, ["market"]),
        _place("p4", "Old Town Cafe", 26.13, 91.73, ["cafe"]),
    ]

    async def fake_resolve(self, **kwargs):
        return {
            "id": "dest-1",
            "displayName": {"text": "Test City"},
            "formattedAddress": "Test City, Test State, Test Country",
            "location": {"latitude": 26.14, "longitude": 91.74},
            "addressComponents": [],
            "types": ["locality"],
            "googleMapsUri": "https://maps.google.com/?q=Test+City",
        }

    async def fake_search_nearby(self, **kwargs):
        if "restaurant" in kwargs["included_types"]:
            return [candidates[3]]
        return candidates[:3]

    model_output = {
        "days": [
            {"day_number": 1, "title": "Culture and the river", "summary": "Start with local history, then slow down by the river.", "stops": [
                {"place_id": "p1", "start_time": "09:30", "duration_minutes": 90, "category": "culture", "description": "Explore the local collection."},
                {"place_id": "p2", "start_time": "12:00", "duration_minutes": 75, "category": "nature", "description": "Walk the riverside paths."},
            ]},
            {"day_number": 2, "title": "Markets and a slow morning", "summary": "Browse local makers and finish with a coffee.", "stops": [
                {"place_id": "p3", "start_time": "10:00", "duration_minutes": 90, "category": "shopping", "description": "Browse the market stalls."},
                {"place_id": "p4", "start_time": "12:00", "duration_minutes": 60, "category": "food", "description": "Take a relaxed coffee break."},
            ]},
        ],
        "budget_estimate": {
            "per_person_low": 7000,
            "per_person_typical": 10000,
            "per_person_high": 14000,
            "breakdown": [
                {"category": "Intercity travel", "low": 1500, "typical": 2200, "high": 3500},
                {"category": "Accommodation", "low": 2500, "typical": 3500, "high": 5000},
                {"category": "Food", "low": 1500, "typical": 2200, "high": 3000},
            ],
            "assumptions": ["Shared mid-range stay and regular local meals."],
        },
    }

    async def fake_generate(self, **kwargs):
        return json.dumps(model_output), "test-gemini-model"

    async def fake_route(origin, destination, mode):
        return {
            "origin": origin,
            "destination": destination,
            "mode": mode,
            "distance_meters": 4200,
            "duration_seconds": 900,
            "encoded_polyline": "abc",
            "provider": "google_routes",
            "google_maps_url": "https://www.google.com/maps/dir/?api=1",
        }

    monkeypatch.setattr(planner.GooglePlacesAdapter, "resolve", fake_resolve)
    monkeypatch.setattr(planner.GooglePlacesAdapter, "search_nearby", fake_search_nearby)
    monkeypatch.setattr(GeminiAdapter, "generate", fake_generate)
    monkeypatch.setattr(planner, "compute_route", fake_route)

    response = client.post("/api/v1/planner/generate", json={
        "destination_place_id": "dest-1",
        "destination_label": "Test City",
        "origin": "Kolkata, India",
        "start_date": "2027-01-10",
        "end_date": "2027-01-11",
        "traveller_count": 2,
        "pace": "balanced",
        "interests": ["culture", "nature", "food"],
        "budget_total": 25000,
        "budget_currency": "INR",
        "travel_mode": "drive",
    })

    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["destination"]["name"] == "Test City"
    assert len(payload["days"]) == 2
    assert payload["days"][0]["stops"][0]["display_name"] == "City Museum"
    assert payload["days"][0]["stops"][0]["route_to_next"]["status"] == "computed"
    assert payload["arrival_route"]["distance_meters"] == 4200
    assert payload["budget_estimate"]["group"]["typical"] == 20000
    assert payload["budget_estimate"]["budget_fit"] == "within_budget"
    assert payload["budget_estimate"]["currency"] == "INR"


def test_smart_planner_rejects_ai_venues_not_in_google_places_results(client, monkeypatch):
    import app.routers.planner as planner
    from app.providers.gemini import GeminiAdapter

    monkeypatch.setattr(planner.settings, "google_maps_server_key", "test-google-key")
    monkeypatch.setattr(planner.settings, "gemini_api_key", "test-gemini-key")

    async def fake_resolve(self, **kwargs):
        return {
            "id": "dest-1", "displayName": {"text": "Test City"},
            "formattedAddress": "Test City", "location": {"latitude": 1, "longitude": 1},
            "addressComponents": [], "types": ["locality"],
        }

    async def fake_search_nearby(self, **kwargs):
        return [_place("real-1", "Real Museum", 1.01, 1.01, ["museum"]), _place("real-2", "Real Park", 1.02, 1.02, ["park"]), _place("real-3", "Real Cafe", 1.03, 1.03, ["cafe"])]

    model_output = {
        "days": [{"day_number": 1, "title": "Day one", "summary": "A day out.", "stops": [
            {"place_id": "made-up-id", "start_time": "10:00", "duration_minutes": 60, "category": "activity", "description": "Invented venue."},
        ]}],
        "budget_estimate": {"per_person_low": 100, "per_person_typical": 200, "per_person_high": 300, "breakdown": [], "assumptions": []},
    }

    async def fake_generate(self, **kwargs):
        return json.dumps(model_output), "test-gemini-model"

    monkeypatch.setattr(planner.GooglePlacesAdapter, "resolve", fake_resolve)
    monkeypatch.setattr(planner.GooglePlacesAdapter, "search_nearby", fake_search_nearby)
    monkeypatch.setattr(GeminiAdapter, "generate", fake_generate)

    response = client.post("/api/v1/planner/generate", json={
        "destination_place_id": "dest-1", "destination_label": "Test City", "origin": "Kolkata",
        "start_date": "2027-01-10", "end_date": "2027-01-10", "traveller_count": 1,
        "budget_currency": "INR", "travel_mode": "drive",
    })
    assert response.status_code == 502
    assert response.json()["detail"]["code"] == "itinerary_invalid"


def test_destination_ideas_are_verified_against_places_autocomplete(client, monkeypatch):
    import app.routers.planner as planner
    from app.providers.gemini import GeminiAdapter

    monkeypatch.setattr(planner.settings, "google_maps_server_key", "test-google-key")
    monkeypatch.setattr(planner.settings, "gemini_api_key", "test-gemini-key")

    async def fake_resolve(self, **kwargs):
        return {
            "id": "origin-1", "displayName": {"text": "Kolkata"},
            "formattedAddress": "Kolkata, West Bengal, India", "location": {"latitude": 22.57, "longitude": 88.36},
            "addressComponents": [], "types": ["locality"],
        }

    async def fake_autocomplete(self, **kwargs):
        query = kwargs["query"]
        return [{"place_id": f"idea-{query.split(',')[0].lower()}", "text": query, "main_text": query.split(",")[0], "secondary_text": "India", "types": ["locality"]}]

    async def fake_generate(self, **kwargs):
        return json.dumps({"recommendations": [
            {"name": "Darjeeling", "region": "West Bengal, India", "why": "Mountain views and tea gardens.", "best_for": "Nature and slow travel"},
            {"name": "Puri", "region": "Odisha, India", "why": "Beach and temple culture.", "best_for": "Coast and heritage"},
        ]}), "test-gemini-model"

    async def fake_route(origin, destination, mode):
        return {
            "origin": origin, "destination": destination, "mode": mode,
            "distance_meters": 620000, "duration_seconds": 36000,
            "encoded_polyline": "abc", "provider": "google_routes",
            "google_maps_url": "https://www.google.com/maps/dir/?api=1",
        }

    monkeypatch.setattr(planner.GooglePlacesAdapter, "resolve", fake_resolve)
    monkeypatch.setattr(planner.GooglePlacesAdapter, "autocomplete", fake_autocomplete)
    monkeypatch.setattr(planner, "compute_route", fake_route)
    monkeypatch.setattr(GeminiAdapter, "generate", fake_generate)

    response = client.post("/api/v1/planner/destinations", json={
        "origin_place_id": "origin-1", "origin_label": "Kolkata",
        "start_date": "2027-01-10", "end_date": "2027-01-12",
        "traveller_count": 2, "interests": ["nature", "food"], "budget_currency": "INR",
    })
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["origin"]["name"] == "Kolkata"
    assert len(payload["recommendations"]) == 2
    assert payload["recommendations"][0]["place_id"].startswith("idea-")
    assert payload["recommendations"][0]["arrival_route"]["status"] == "computed"
    assert payload["recommendations"][0]["arrival_route"]["distance_meters"] == 620000
