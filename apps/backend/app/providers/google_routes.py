from __future__ import annotations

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


async def compute_route(origin: str, destination: str, mode: str = "DRIVE") -> dict[str, Any]:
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
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(25.0, connect=8.0)) as client:
            response = None
            for index, key in enumerate(keys):
                response = await client.post(
                    "https://routes.googleapis.com/directions/v2:computeRoutes",
                    headers={"Content-Type": "application/json", "X-Goog-Api-Key": key,
                             "X-Goog-FieldMask": "routes.distanceMeters,routes.duration,routes.polyline.encodedPolyline"},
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
        raise RoutesProviderError("routes_provider_error", "Google Routes returned an unexpected error.", 502)
    try:
        route = response.json()["routes"][0]
        duration = route.get("duration", "0s")
        seconds = int(float(duration[:-1])) if isinstance(duration, str) and duration.endswith("s") else None
        maps_mode = {"DRIVE": "driving", "WALK": "walking", "BICYCLE": "bicycling", "TRANSIT": "transit"}[travel_mode]
        return {
            "origin": origin, "destination": destination, "mode": travel_mode.lower(),
            "distance_meters": route.get("distanceMeters"), "duration_seconds": seconds,
            "encoded_polyline": route.get("polyline", {}).get("encodedPolyline"),
            "provider": "google_routes",
            "google_maps_url": "https://www.google.com/maps/dir/?" + urlencode({"api": 1, "origin": origin, "destination": destination, "travelmode": maps_mode}),
        }
    except (ValueError, KeyError, IndexError, TypeError) as error:
        raise RoutesProviderError("routes_invalid_response", "Google Routes returned an unexpected response.", 502) from error
