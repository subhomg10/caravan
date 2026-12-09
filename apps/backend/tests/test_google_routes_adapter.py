from __future__ import annotations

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
