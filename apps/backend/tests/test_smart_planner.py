import json

import pytest


def _geo(country='IN', region='West Bengal', code='WB'):
    components = [{'types': ['country'], 'shortText': country}] if country else []
    if region:
        components.append({'types': ['administrative_area_level_1'], 'longText': region, 'shortText': code})
    return components


def _quote(amount):
    return {'low': amount, 'typical': amount, 'high': amount}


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
    import app.core.intercity_journey as intercity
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
            "id": kwargs["place_id"],
            "displayName": {"text": "Test City"},
            "formattedAddress": "Test City, Test State, Test Country",
            "location": {"latitude": 26.14, "longitude": 91.74},
            "addressComponents": _geo(),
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
    monkeypatch.setattr(intercity, "compute_route", fake_route)

    response = client.post("/api/v1/planner/generate", json={
        "destination_place_id": "dest-1",
        "destination_label": "Test City",
        "origin": "Kolkata, India",
        "origin_place_id": "origin-1",
        "start_date": "2027-01-10",
        "end_date": "2027-01-11",
        "traveller_count": 2,
        "pace": "balanced",
        "interests": ["culture", "nature", "food"],
        "budget_total": 25000,
        "costs": {
            "intercity": _quote(4400), "room_night": _quote(7000), "room_count": 1,
            "meals_person_day": _quote(1100), "local_group_day": _quote(600),
            "activity_person": _quote(500), "other_group": _quote(0),
        },
        "budget_currency": "INR",
        "travel_mode": "drive", "intercity_mode": "road",
    })

    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["destination"]["name"] == "Test City"
    assert len(payload["days"]) == 2
    assert payload["days"][0]["stops"][0]["display_name"] == "City Museum"
    assert payload["days"][0]["stops"][0]["route_to_next"]["status"] == "computed"
    assert payload["arrival_route"]["distance_meters"] == 4200
    assert payload["budget_estimate"]["group"]["typical"] == 20000
    assert payload["budget_estimate"]["emergency_reserve"] == 2500
    assert payload["budget_estimate"]["discretionary_balance"] == 2500
    assert sum(item["known_group"]["high"] for item in payload["budget_estimate"]["daily"]) == 20000
    assert sum(item["group"]["high"] for item in payload["budget_estimate"]["breakdown"]) == 20000
    assert payload["budget_estimate"]["budget_fit"] == "within_budget"
    assert payload["budget_estimate"]["currency"] == "INR"


def test_smart_planner_rejects_ai_venues_not_in_google_places_results(client, monkeypatch):
    from app.core import intercity_journey
    import app.routers.planner as planner
    from app.providers.gemini import GeminiAdapter

    monkeypatch.setattr(planner.settings, "google_maps_server_key", "test-google-key")
    monkeypatch.setattr(planner.settings, "gemini_api_key", "test-gemini-key")

    async def fake_resolve(self, **kwargs):
        return {
            "id": "dest-1", "displayName": {"text": "Test City"},
            "formattedAddress": "Test City", "location": {"latitude": 1, "longitude": 1},
            "addressComponents": _geo(), "types": ["locality"],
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

    async def road(*args, **kwargs):
        return {"distance_meters": 500, "duration_seconds": 300}

    monkeypatch.setattr(planner.GooglePlacesAdapter, "resolve", fake_resolve)
    monkeypatch.setattr(planner.GooglePlacesAdapter, "search_nearby", fake_search_nearby)
    monkeypatch.setattr(GeminiAdapter, "generate", fake_generate)
    monkeypatch.setattr(intercity_journey, "compute_route", road)

    response = client.post("/api/v1/planner/generate", json={
        "destination_place_id": "dest-1", "destination_label": "Test City", "origin": "Kolkata",
        "origin_place_id": "origin-1", "budget_total": 5000,
        "start_date": "2027-01-10", "end_date": "2027-01-10", "traveller_count": 1,
        "budget_currency": "INR", "travel_mode": "drive", "intercity_mode": "road",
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


@pytest.fixture
def budget_planner(monkeypatch):
    from app.core import intercity_journey, rate_limit
    import app.routers.planner as planner

    monkeypatch.setattr(rate_limit, "_LOCAL_COUNTS", {})
    places = {
        "origin": _geo(),
        "same": _geo("in", "  west  bengal ", "wb"),
        "other": _geo("IN", "Maharashtra", "MH"),
        "foreign": _geo("JP", None, None),
        "missing": _geo("IN", None, None),
    }
    candidates = [
        _place("near", "Nearby Museum", 26.101, 91.701, ["museum"]),
        _place("far", "Distant Museum", 26.18, 91.77, ["museum"]),
        _place("meal", "Suitable Restaurant", 26.100, 91.700, ["restaurant"]),
        _place("required", "Required Landmark", 26.11, 91.71, ["historical_landmark"]),
    ]

    async def resolve(self, place_id, **kwargs):
        return {**_place(place_id, "Test City", 26.10, 91.70, ["locality"]), "addressComponents": places[place_id]}

    async def search(self, **kwargs):
        return candidates

    async def route(origin, destination, mode, *, rail_only=False):
        return {"origin": origin, "destination": destination, "mode": mode, "distance_meters": 500, "duration_seconds": 300}

    async def generate(self, **kwargs):
        stop_ids = ["required", "far", "near", "meal"]
        return json.dumps({
            "days": [{"day_number": 1, "title": "A day out", "summary": "", "stops": [
                {"place_id": place_id, "start_time": f"{index + 9}:00".zfill(5), "duration_minutes": 30, "category": "activity"}
                for index, place_id in enumerate(stop_ids)
            ]}],
            "budget_estimate": {"per_person_high": 1},
        }), "test-model"

    monkeypatch.setattr(planner.settings, "google_maps_server_key", "test-google-key")
    monkeypatch.setattr(planner.settings, "gemini_api_key", "test-gemini-key")
    monkeypatch.setattr(planner.GooglePlacesAdapter, "resolve", resolve)
    monkeypatch.setattr(planner.GooglePlacesAdapter, "search_nearby", search)
    monkeypatch.setattr(planner.GeminiAdapter, "generate", generate)
    monkeypatch.setattr(planner, "compute_route", route)
    monkeypatch.setattr(intercity_journey, "compute_route", route)

    return {
        "origin_place_id": "origin", "destination_place_id": "same", "destination_label": "Test City",
        "origin": "Test origin", "start_date": "2027-01-10", "end_date": "2027-01-10",
        "budget_total": 20000, "must_visit_place_ids": ["required"], "intercity_mode": "road",
        "costs": {
            "intercity": _quote(7000), "meals_person_day": _quote(3000), "local_group_day": _quote(1000),
            "other_group": _quote(0),
            "activity_quotes": {"required": _quote(0), "near": _quote(7000), "far": _quote(7000)},
        },
    }


@pytest.mark.parametrize(("destination", "minimum", "classification"), [
    ("same", 5000, "same_state"), ("other", 20000, "interstate"), ("foreign", 100000, "international"),
])
def test_journey_minimum_boundary(client, budget_planner, destination, minimum, classification):
    payload = {**budget_planner, "destination_place_id": destination}
    response = client.post("/api/v1/planner/budget-minimum", json=payload)
    assert response.json()["journey"] == classification
    assert float(response.json()["minimum"]) == minimum
    denied = client.post("/api/v1/planner/generate", json={**payload, "budget_total": minimum - 1})
    assert denied.status_code == 422
    assert denied.json()["detail"]["code"] == "budget_below_minimum"
    boundary = client.post("/api/v1/planner/generate", json={**payload, "budget_total": minimum})
    expected = "budget_infeasible" if minimum == 5000 else None
    assert boundary.status_code == (422 if expected else 200)
    if expected:
        assert boundary.json()["detail"]["code"] == expected


def test_destination_change_missing_geography_and_explicit_fx(client, budget_planner, monkeypatch):
    import app.routers.planner as planner
    from app.providers.frankfurter import CurrencyProviderError

    async def unavailable(*args):
        raise CurrencyProviderError("currency_rate_unavailable", "No rate", 404)

    monkeypatch.setattr(planner, "convert_currency", unavailable)
    url = "/api/v1/planner/budget-minimum"
    assert client.post(url, json=budget_planner).json()["minimum"] == "5000.00"
    assert client.post(url, json={**budget_planner, "destination_place_id": "other"}).json()["minimum"] == "20000.00"
    missing = client.post(url, json={**budget_planner, "destination_place_id": "missing"})
    assert missing.status_code == 422
    assert missing.json()["detail"]["code"] == "journey_geography_unresolved"
    usd = {**budget_planner, "budget_currency": "USD"}
    assert client.post(url, json=usd).json()["detail"]["code"] == "journey_budget_fx_unavailable"
    assert client.post(url, json={**usd, "assumed_inr_rate": "0.012345"}).json()["minimum"] == "61.73"


@pytest.mark.parametrize("value", ["", -1, 0, "words", None])
def test_invalid_budget_values(client, budget_planner, value):
    response = client.post("/api/v1/planner/generate", json={**budget_planner, "budget_total": value})
    assert response.status_code == 422


def test_optimizer_keeps_required_and_closer_stops_and_reserve(client, budget_planner):
    response = client.post("/api/v1/planner/generate", json=budget_planner)
    assert response.status_code == 200, response.text
    payload = response.json()
    assert [stop["place_id"] for stop in payload["days"][0]["stops"]] == ["required", "near", "meal"]
    assert [item["place_id"] for item in payload["exclusions"]] == ["far"]
    budget = payload["budget_estimate"]
    assert budget["group"]["high"] == budget["known_group"]["high"] == 18000
    assert budget["emergency_reserve"] == 2000
    assert budget["discretionary_balance"] == 0


def test_unknown_mandatory_cost_is_provisional_and_known_conflict_fails(client, budget_planner):
    del budget_planner["costs"]["activity_quotes"]["required"]
    response = client.post("/api/v1/planner/generate", json=budget_planner)
    assert response.status_code == 200, response.text
    budget = response.json()["budget_estimate"]
    assert budget["group"] is None
    assert budget["discretionary_balance"] is None
    assert budget["unresolved"] == ["Required Landmark"]
    assert budget["budget_fit"] == "provisional"

    budget_planner["costs"]["activity_quotes"]["required"] = _quote(10000)
    response = client.post("/api/v1/planner/generate", json=budget_planner)
    assert response.json()["detail"]["code"] == "budget_infeasible"
    assert response.json()["detail"]["additional_budget"] > 0


def test_intercity_quotes_follow_explicit_mode_and_local_mode_works_independently(client, budget_planner):
    budget_planner["costs"].update({
        "intercity_by_mode": {"road": _quote(18000), "train": _quote(7000), "flight": _quote(10000)},
    })
    budget_planner["travel_mode"] = "walk"
    url = "/api/v1/planner/generate"
    road = client.post(url, json=budget_planner)
    assert road.status_code == 422
    assert road.json()["detail"]["code"] == "budget_infeasible"
    train = client.post(url, json={**budget_planner, "intercity_mode": "train"})
    assert train.status_code == 200, train.text
    payload = train.json()
    assert payload["arrival_route"]["mode"] == "train"
    assert payload["trip"]["travel_mode"] == "walk"
    assert payload["days"][0]["stops"][0]["route_to_next"]["mode"] == "walk"
    assert payload["budget_estimate"]["emergency_reserve"] == 2000
    transport = payload["budget_estimate"]["breakdown"][0]
    assert transport["group"]["high"] == 7000
    flight = client.post(url, json={**budget_planner, "intercity_mode": "flight"})
    assert flight.status_code == 200, flight.text
    payload = flight.json()
    assert payload["arrival_route"]["mode"] == "flight"
    assert payload["budget_estimate"]["breakdown"][0]["group"]["high"] == 10000


def test_missing_or_invalid_intercity_mode_is_rejected(client, budget_planner):
    del budget_planner["intercity_mode"]
    url = "/api/v1/planner/generate"
    assert client.post(url, json=budget_planner).status_code == 422
    assert client.post(url, json={**budget_planner, "intercity_mode": "transit"}).status_code == 422


@pytest.mark.parametrize("no_connection", [False, True])
def test_road_does_not_generate_when_known_to_be_infeasible(client, budget_planner, monkeypatch, no_connection):
    from app.core import intercity_journey
    from app.providers.google_routes import RoutesProviderError

    async def route(*args, **kwargs):
        if no_connection:
            raise RoutesProviderError("routes_not_found", "No road route.", 404)
        return {"distance_meters": 2000000, "duration_seconds": 100000}

    monkeypatch.setattr(intercity_journey, "compute_route", route)
    response = client.post("/api/v1/planner/generate", json=budget_planner)
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == (
        "intercity_route_unavailable" if no_connection else "intercity_duration_infeasible"
    )


def test_upper_cost_not_typical_cost_controls_selection(client, budget_planner):
    budget_planner["costs"]["activity_quotes"]["far"] = {"low": 0, "typical": 100, "high": 9000}
    response = client.post("/api/v1/planner/generate", json=budget_planner)
    assert response.status_code == 200, response.text
    payload = response.json()
    assert "far" not in [stop["place_id"] for stop in payload["days"][0]["stops"]]
    assert payload["exclusions"][0]["place_id"] == "far"
    assert payload["budget_estimate"]["known_group"]["high"] == 18000


@pytest.mark.parametrize("route_seconds", [7200, 86400])
def test_planned_visits_allow_known_transfer_time(client, budget_planner, monkeypatch, route_seconds):
    from datetime import time

    from app.core.itinerary_schedule import seconds_since_midnight
    from app.routers import planner

    async def local_route(origin, destination, mode):
        return {"distance_meters": 500, "duration_seconds": route_seconds}

    monkeypatch.setattr(planner, "compute_route", local_route)
    response = client.post("/api/v1/planner/generate", json=budget_planner)
    if route_seconds == 86400:
        assert response.status_code == 422
        assert response.json()["detail"]["code"] == "itinerary_schedule_infeasible"
        return
    assert response.status_code == 200, response.text
    stops = response.json()["days"][0]["stops"]
    assert {stop["place_id"] for stop in stops} == {"near", "meal", "required"}
    for first, following in zip(stops, stops[1:]):
        start = seconds_since_midnight(time.fromisoformat(first["start_time"]))
        next_start = seconds_since_midnight(time.fromisoformat(following["start_time"]))
        assert next_start >= start + first["duration_minutes"] * 60 + route_seconds


def test_minimum_budget_can_still_be_infeasible_for_an_extended_trip(client, budget_planner):
    budget_planner.update(budget_total=5000, end_date="2027-01-16")
    budget_planner["costs"].update(intercity=_quote(1000), room_night=_quote(900), meals_person_day=_quote(0), local_group_day=_quote(0))
    response = client.post("/api/v1/planner/generate", json=budget_planner)
    assert response.status_code == 422
    detail = response.json()["detail"]
    assert detail["code"] == "budget_infeasible"
    assert detail["planned_spend_limit"] == 4500
    assert detail["known_high"] == 6400


def test_guest_exclusions_and_required_stops_are_enforced(client, budget_planner):
    budget_planner["excluded_place_ids"] = ["far"]
    response = client.post("/api/v1/planner/generate", json=budget_planner)
    assert response.status_code == 200, response.text
    result = response.json()
    assert any(item["place_id"] == "far" and item["reason"] == "Excluded in your trip brief" for item in result["exclusions"])
    ids = {stop["place_id"] for day in result["days"] for stop in day["stops"]}
    assert "required" in ids
    assert "far" not in ids
    budget_planner["excluded_place_ids"] = ["required"]
    response = client.post("/api/v1/planner/generate", json=budget_planner)
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "conflicting_place_choices"


def test_blank_cost_fields_use_mode_aware_allowances_and_enforce_the_spend_limit(client, budget_planner, monkeypatch):
    from app.routers import planner

    budget_planner.update(budget_total=5000, travel_mode="walk", must_visit_place_ids=[], costs={})
    response = client.post("/api/v1/planner/generate", json=budget_planner)
    assert response.status_code == 200, response.text
    budget = response.json()["budget_estimate"]
    assert budget["unresolved"] == []
    assert {"Intercity travel", "Food", "Local transport", "Activities"} <= set(budget["estimated_categories"])
    assert 0 < budget["group"]["high"] <= 4500
    assert budget["emergency_reserve"] == 500
    assert sum(day["known_group"]["high"] for day in budget["daily"]) == budget["group"]["high"]

    async def flight_estimate(*args):
        return {"distance_meters": 500_000, "total_duration_seconds": 3600, "destination_hub": "Test airport", "status": "estimated"}

    monkeypatch.setattr(planner, "estimate_intercity_journey", flight_estimate)
    budget_planner.update(intercity_mode="flight")
    response = client.post("/api/v1/planner/generate", json=budget_planner)
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "budget_infeasible"


def test_guest_required_place_outside_catalogue_is_verified(client, budget_planner, monkeypatch):
    from app.providers.gemini import GeminiAdapter
    from app.providers.google_places import DestinationProviderError, GooglePlacesAdapter

    resolve = GooglePlacesAdapter.resolve

    async def resolve_venue(self, place_id, **kwargs):
        if place_id == "guest-local":
            return _place(place_id, "Smaller Museum", 26.102, 91.701, ["museum"])
        if place_id == "guest-remote":
            return _place(place_id, "Remote Museum", 18.0, 88.0, ["museum"])
        if place_id == "guest-missing":
            raise DestinationProviderError("place_not_found", "Place unavailable", 404)
        return await resolve(self, place_id, **kwargs)

    monkeypatch.setattr(GooglePlacesAdapter, "resolve", resolve_venue)

    async def generate(self, *, user_text, **kwargs):
        catalogue = json.loads(user_text.split("Google Maps candidate places (the only valid stop catalogue): ", 1)[1])
        assert any(row["place_id"] == "guest-local" for row in catalogue)
        return json.dumps({"days": [{"day_number": 1, "title": "Museum visit", "stops": [
            {"place_id": "guest-local", "start_time": "10:00", "duration_minutes": 45, "category": "culture"},
        ]}]}), "test-model"

    monkeypatch.setattr(GeminiAdapter, "generate", generate)
    budget_planner["must_visit_place_ids"] = ["guest-local"]
    budget_planner["costs"]["activity_quotes"]["guest-local"] = _quote(100)
    response = client.post("/api/v1/planner/generate", json=budget_planner)
    assert response.status_code == 200, response.text
    assert "guest-local" in {stop["place_id"] for day in response.json()["days"] for stop in day["stops"]}

    budget_planner["must_visit_place_ids"] = ["guest-remote", "guest-missing"]
    response = client.post("/api/v1/planner/generate", json=budget_planner)
    assert response.status_code == 422
    detail = response.json()["detail"]
    assert detail["code"] == "must_visit_unresolved"
    assert detail["unresolved_place_ids"] == ["guest-missing", "guest-remote"]


def test_shared_travel_and_multiple_rooms_reconcile_group_and_daily_amounts(budget_planner):
    from app.core.smart_plan_costs import PlanCosts
    from app.schemas.planner import PlannerGenerateRequest

    budget_planner.update(budget_total=20000, traveller_count=4, end_date="2027-01-13")
    budget_planner["costs"] = {
        "intercity": _quote(3000), "room_night": _quote(1000), "room_count": 2,
        "meals_person_day": _quote(100), "local_group_day": _quote(200), "other_group": _quote(0),
    }
    costs = PlanCosts(PlannerGenerateRequest.model_validate(budget_planner), 4)
    budget = costs.report([{"day_number": day, "stops": []} for day in range(1, 5)], None)
    by_category = {row["category"]: row["group"]["high"] for row in budget["breakdown"]}
    assert by_category["Intercity travel"] == 3000
    assert by_category["Accommodation"] == 6000
    assert by_category["Food"] == 1600
    assert by_category["Local transport"] == 800
    assert sum(row["known_group"]["high"] for row in budget["daily"]) == budget["group"]["high"] == 11400
    assert budget["discretionary_balance"] == 6600
