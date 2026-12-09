from __future__ import annotations

from math import isfinite
from typing import Any

import httpx
from urllib.parse import urlencode

from app.core.config import settings


class RoutesProviderError(RuntimeError):
    def __init__(self, code: str, message: str, http_status: int = 502):
        super().__init__(message)
        self.code = code
        self.message = message
        self.http_status = http_status


RAIL_VEHICLES = {"COMMUTER_TRAIN", "HEAVY_RAIL", "HIGH_SPEED_TRAIN", "LONG_DISTANCE_TRAIN", "RAIL"}
ROUTE_FIELDS = "routes.distanceMeters,routes.duration,routes.polyline.encodedPolyline"
RAIL_FIELDS = ",".join(f"routes.legs.steps.{field}" for field in (
    "travelMode", "distanceMeters", "transitDetails.stopDetails", "transitDetails.transitLine.vehicle.type",
))


def _duration_seconds(value: Any) -> int:
    if not isinstance(value, str) or not value.endswith("s"):
        raise ValueError("Invalid route duration")
    seconds = float(value[:-1])
    if not isfinite(seconds) or seconds < 0:
        raise ValueError("Invalid route duration")
    return round(seconds)


def _rail_metrics(route: dict) -> dict:
    rail_steps = []
    for leg in route.get("legs", []):
        for step in leg.get("steps", []):
            if step.get("travelMode") == "WALK":
                continue
            transit = step.get("transitDetails") or {}
            vehicle = (transit.get("transitLine") or {}).get("vehicle") or {}
            if step.get("travelMode") != "TRANSIT" or vehicle.get("type") not in RAIL_VEHICLES:
                raise RoutesProviderError("rail_route_unverified", "Google Routes did not return a route made up of railway and walking segments.", 404)
            rail_steps.append(step)
    if not rail_steps:
        raise RoutesProviderError("rail_route_unverified", "Google Routes did not return any verified railway segments.", 404)
    distances = [step.get("distanceMeters") for step in rail_steps]
    distance = sum(distances) if all(type(value) is int and value > 0 for value in distances) else None
    origin_stop = rail_steps[0]["transitDetails"].get("stopDetails") or {}
    destination_stop = rail_steps[-1]["transitDetails"].get("stopDetails") or {}
    return {
        "distance_meters": distance,
        "origin_hub": (origin_stop.get("departureStop") or {}).get("name"),
        "destination_hub": (destination_stop.get("arrivalStop") or {}).get("name"),
    }


async def compute_route(origin: str, destination: str, mode: str = "DRIVE", *, rail_only: bool = False) -> dict[str, Any]:
    keys = settings.google_maps_routes_key_pool
    if not keys:
        raise RoutesProviderError("routes_not_configured", "Turn-by-turn route estimates are not configured yet. Add GOOGLE_MAPS_ROUTES_KEY to the root .env file and enable Routes API.", 503)
    travel_mode = mode.upper()
    if travel_mode not in {"DRIVE", "WALK", "BICYCLE", "TRANSIT"}:
        raise RoutesProviderError("invalid_travel_mode", "Choose drive, walk, bicycle or transit.", 422)
    body: dict[str, Any] = {
        "origin": {"address": origin}, "destination": {"address": destination},
        "travelMode": travel_mode, "languageCode": "en", "units": "METRIC",
    }
    if travel_mode == "DRIVE":
        body["routingPreference"] = "TRAFFIC_UNAWARE"
    field_mask = ROUTE_FIELDS
    if rail_only:
        if travel_mode != "TRANSIT":
            raise RoutesProviderError("invalid_travel_mode", "Railway routes must use transit routing.", 422)
        body["transitPreferences"] = {"allowedTravelModes": ["TRAIN", "RAIL"]}
        field_mask = f"{field_mask},{RAIL_FIELDS}"
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(25.0, connect=8.0)) as client:
            response = None
            for index, key in enumerate(keys):
                response = await client.post(
                    "https://routes.googleapis.com/directions/v2:computeRoutes",
                    headers={"Content-Type": "application/json", "X-Goog-Api-Key": key,
                             "X-Goog-FieldMask": field_mask},
                    json=body,
                )
                if response.status_code not in {401, 403, 429} or index == len(keys) - 1:
                    break
            assert response is not None
    except httpx.RequestError as error:
        raise RoutesProviderError("routes_unreachable", "Google Routes could not be reached from the API server.", 502) from error
    if response.status_code >= 400:
        if response.status_code in {401, 403}:
            raise RoutesProviderError("routes_auth_failed", "Google Routes did not accept the configured key or API permissions.", 503)
        if response.status_code == 400:
            raise RoutesProviderError("routes_invalid_request", "Google Routes could not resolve one of the route locations.", 422)
        if response.status_code == 429:
            raise RoutesProviderError("routes_rate_limited", "Google Routes is temporarily rate-limited. Try again shortly.", 429)
        raise RoutesProviderError("routes_provider_error", "Google Routes returned an unexpected error.", 502)
    try:
        data = response.json()
        routes = data.get("routes")
        if routes == [] or ("routes" not in data and data.keys() <= {"geocodingResults", "fallbackInfo"}):
            raise RoutesProviderError("routes_not_found", "Google Routes could not find a route between these locations.", 404)
        route = routes[0]
        seconds = _duration_seconds(route.get("duration"))
        maps_mode = {"DRIVE": "driving", "WALK": "walking", "BICYCLE": "bicycling", "TRANSIT": "transit"}[travel_mode]
        result = {
            "origin": origin, "destination": destination, "mode": travel_mode.lower(),
            "distance_meters": route.get("distanceMeters"), "duration_seconds": seconds,
            "encoded_polyline": route.get("polyline", {}).get("encodedPolyline"),
            "provider": "google_routes",
            "google_maps_url": "https://www.google.com/maps/dir/?" + urlencode({"api": 1, "origin": origin, "destination": destination, "travelmode": maps_mode}),
        }
        return {**result, **_rail_metrics(route)} if rail_only else result
    except (ValueError, KeyError, IndexError, TypeError, AttributeError) as error:
        raise RoutesProviderError("routes_invalid_response", "Google Routes returned an unexpected response.", 502) from error
