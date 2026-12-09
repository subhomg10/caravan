from __future__ import annotations

import json
import httpx
import pytest

from app.providers import google_routes


@pytest.mark.asyncio
async def test_routes_rotates_to_next_key_after_permission_failure(monkeypatch):
    observed_keys: list[str | None] = []

    monkeypatch.setattr(google_routes.settings, "google_maps_routes_keys", "bad-route-key,working-route-key")
    monkeypatch.setattr(google_routes.settings, "google_maps_routes_key", None)
    monkeypatch.setattr(google_routes.settings, "google_maps_server_keys", None)
    monkeypatch.setattr(google_routes.settings, "google_maps_server_key", None)

    original_client = httpx.AsyncClient

    def handler(request: httpx.Request) -> httpx.Response:
        observed_keys.append(request.headers.get("x-goog-api-key"))
        if request.headers.get("x-goog-api-key") == "bad-route-key":
            return httpx.Response(403, json={"error": {"status": "PERMISSION_DENIED"}})
        return httpx.Response(200, json={"routes": [{"distanceMeters": 1200, "duration": "180s", "polyline": {"encodedPolyline": "abc"}}]})

    def mock_client(*args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(handler)
        return original_client(*args, **kwargs)

    monkeypatch.setattr(google_routes.httpx, "AsyncClient", mock_client)
    result = await google_routes.compute_route("Kolkata", "Howrah", "DRIVE")

    assert observed_keys == ["bad-route-key", "working-route-key"]
    assert result["distance_meters"] == 1200
    assert result["duration_seconds"] == 180


@pytest.mark.asyncio
@pytest.mark.parametrize("second_vehicle", ["HIGH_SPEED_TRAIN", "INTERCITY_BUS"])
async def test_rail_routing_checks_actual_vehicle_and_excludes_walk_distance(monkeypatch, second_vehicle):
    monkeypatch.setattr(google_routes.settings, "google_maps_routes_keys", "test-route-key")
    original_client = httpx.AsyncClient

    def step(vehicle, distance, departure, arrival):
        return {
            "travelMode": "TRANSIT", "distanceMeters": distance,
            "transitDetails": {
                "transitLine": {"vehicle": {"type": vehicle}},
                "stopDetails": {"departureStop": {"name": departure}, "arrivalStop": {"name": arrival}},
            },
        }

    def handler(request):
        body = json.loads(request.content)
        assert body["travelMode"] == "TRANSIT"
        assert body["transitPreferences"]["allowedTravelModes"] == ["TRAIN", "RAIL"]
        assert "routes.legs.steps.transitDetails.transitLine.vehicle.type" in request.headers["x-goog-fieldmask"]
        return httpx.Response(200, json={"routes": [{
            "distanceMeters": 655000, "duration": "26000s",
            "legs": [{"steps": [
                {"travelMode": "WALK", "distanceMeters": 5000},
                step("LONG_DISTANCE_TRAIN", 200000, "Origin Station", "Transfer Station"),
                step(second_vehicle, 450000, "Transfer Station", "Destination Station"),
            ]}],
        }]})

    monkeypatch.setattr(google_routes.httpx, "AsyncClient", lambda **kwargs: original_client(
        **kwargs, transport=httpx.MockTransport(handler),
    ))
    if second_vehicle == "INTERCITY_BUS":
        with pytest.raises(google_routes.RoutesProviderError, match="railway and walking"):
            await google_routes.compute_route("Origin", "Destination", "transit", rail_only=True)
        return
    route = await google_routes.compute_route("Origin", "Destination", "transit", rail_only=True)
    assert route["distance_meters"] == 650000
    assert route["duration_seconds"] == 26000
    assert route["origin_hub"] == "Origin Station"
    assert route["destination_hub"] == "Destination Station"
