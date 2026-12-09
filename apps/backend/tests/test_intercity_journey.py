import pytest

from app.core import intercity_journey
from app.providers.google_routes import RoutesProviderError


CITIES = {
    "Siliguri": (26.73, 88.40, "IN"),
    "Kolkata": (22.57, 88.36, "IN"),
    "Delhi": (28.61, 77.20, "IN"),
    "Mumbai": (19.08, 72.88, "IN"),
    "Bengaluru": (12.97, 77.59, "IN"),
    "London": (51.51, -0.13, "GB"),
    "Vietnam": (14.05, 108.28, "VN"),
}


@pytest.fixture
def journey_api(monkeypatch):
    from app.routers import planner

    async def resolve(self, place_id, **kwargs):
        latitude, longitude, country = CITIES[place_id]
        return {
            "id": place_id, "displayName": {"text": place_id},
            "types": ["country"] if place_id == "Vietnam" else ["locality"],
            "location": {"latitude": latitude, "longitude": longitude},
            "addressComponents": [{"types": ["country"], "shortText": country}],
        }

    async def nearby(self, *, latitude, longitude, included_types, **kwargs):
        city = next(name for name, city in CITIES.items() if city[:2] == (latitude, longitude))
        hub_type = included_types[0]
        if city == "London" and hub_type == "train_station":
            return []
        return [
            {"id": f"wrong-{city}", "displayName": {"text": "Bus Depot"}, "types": ["bus_station"],
             "location": {"latitude": latitude, "longitude": longitude}},
            {"id": f"agent-{city}", "displayName": {"text": "Travel agency"}, "types": ["airport", "international_airport"],
             "primaryType": "travel_agency", "location": {"latitude": latitude, "longitude": longitude}},
            {"id": f"{city}-{hub_type}", "displayName": {"text": f"{city} {hub_type}"},
             "types": [hub_type], "primaryType": hub_type, "location": {"latitude": latitude + 0.12, "longitude": longitude + 0.10}},
        ]

    async def route(origin, destination, mode, **kwargs):
        if mode == "transit":
            assert kwargs["rail_only"] is True
            raise RoutesProviderError("rail_route_unverified", "Railway unavailable.", 404)
        assert mode == "drive"
        if destination == "London":
            raise RoutesProviderError("routes_not_found", "No road route.", 404)
        return {"distance_meters": 610000, "duration_seconds": 39600, "encoded_polyline": "road-geometry"}

    async def airports(self, area, country_code):
        if country_code != "VN":
            return []
        assert area == "Vietnam"
        return [{"id": "hanoi-airport", "displayName": {"text": "Noi Bai International Airport"},
                 "types": ["international_airport", "airport"], "location": {"latitude": 21.22, "longitude": 105.80},
                 "addressComponents": [{"types": ["country"], "shortText": "VN"}]}]

    monkeypatch.setattr(planner.settings, "google_maps_server_key", "fixture-place-key")
    monkeypatch.setattr(planner.GooglePlacesAdapter, "resolve", resolve)
    monkeypatch.setattr(planner.GooglePlacesAdapter, "search_nearby", nearby)
    monkeypatch.setattr(planner.GooglePlacesAdapter, "search_airports", airports)
    monkeypatch.setattr(intercity_journey, "compute_route", route)
    return "/api/v1/planner/journey"


@pytest.mark.parametrize(("origin", "destination", "mode", "expected_status"), [
    ("Siliguri", "Kolkata", "road", "computed"),
    ("Kolkata", "Delhi", "train", "estimated"),
    ("Mumbai", "Bengaluru", "flight", "estimated"),
    ("Kolkata", "London", "flight", "estimated"),
    ("Kolkata", "London", "road", "unavailable"),
    ("Kolkata", "London", "train", "unavailable"),
])
def test_mode_specific_journey_for_representative_cities(client, journey_api, origin, destination, mode, expected_status):
    response = client.post(journey_api, json={
        "origin_place_id": origin, "destination_place_id": destination, "intercity_mode": mode,
    })
    assert response.status_code == 200, response.text
    route = response.json()
    assert (route["origin"], route["destination"], route["mode"], route["status"]) == (origin, destination, mode, expected_status)
    if expected_status == "unavailable":
        assert route["distance_meters"] is route["duration_seconds"] is None
        assert route["message"]
    elif mode == "road":
        assert (route["distance_meters"], route["duration_seconds"], route["encoded_polyline"]) == (610000, 39600, "road-geometry")
    elif mode == "train":
        assert route["origin_hub"] == "Kolkata train_station"
        assert route["destination_hub"] == "Delhi train_station"
        assert "straight-line" in route["message"] and route["distance_meters"] > 1_000_000
        assert route["duration_seconds"] == round(route["distance_meters"] * 3.6 / 65)
    else:
        assert route["google_maps_url"] is None
        assert "airport" in route["origin_hub"]
        assert route["check_in_seconds"] == (180 if destination == "London" else 90) * 60
        assert route["total_duration_seconds"] == route["duration_seconds"] + route["check_in_seconds"] + route["transfer_seconds"]


def test_flight_uses_local_airport_and_country_gateway(client, journey_api):
    response = client.post(journey_api, json={"origin_place_id": "Siliguri", "destination_place_id": "Vietnam", "intercity_mode": "flight"})
    assert response.status_code == 200
    route = response.json()
    assert route["status"] == "estimated"
    assert route["origin_hub"] == "Siliguri airport"
    assert route["destination_hub"] == "Noi Bai International Airport"
    assert 1_800_000 < route["distance_meters"] < 2_300_000
    assert route["total_duration_seconds"] > route["duration_seconds"] > 0


def test_missing_or_unreachable_hubs_keep_metrics_unavailable(client, journey_api, monkeypatch):
    from app.routers.planner import GooglePlacesAdapter

    async def no_stations(self, **kwargs):
        return []

    monkeypatch.setattr(GooglePlacesAdapter, "search_nearby", no_stations)
    response = client.post(journey_api, json={
        "origin_place_id": "Mumbai", "destination_place_id": "Bengaluru", "intercity_mode": "flight",
    })
    assert response.json()["reason_code"] == "journey_hubs_missing"
    assert response.json()["total_duration_seconds"] is None


def test_road_timeout_keeps_configuration_recoverable(client, journey_api, monkeypatch):
    async def timeout(*args, **kwargs):
        raise RoutesProviderError("routes_unreachable", "Routes timed out. Try again.")

    monkeypatch.setattr(intercity_journey, "compute_route", timeout)
    response = client.post(journey_api, json={
        "origin_place_id": "Siliguri", "destination_place_id": "Kolkata", "intercity_mode": "road",
    })
    assert response.status_code == 200
    assert response.json()["reason_code"] == "routes_unreachable"
    assert response.json()["google_maps_url"]
