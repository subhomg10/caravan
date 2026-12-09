from __future__ import annotations

from datetime import datetime, timezone

import pytest

from app.providers import geoapify, openweather


class FakeResponse:
    def __init__(self, payload, status_code=200):
        self._payload = payload
        self.status_code = status_code

    def json(self):
        return self._payload


class FakeAsyncClient:
    def __init__(self, *args, **kwargs):
        self.requests = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, traceback):
        return False

    async def get(self, url, params=None):
        self.requests.append((url, params or {}))
        if "geocode/search" in url:
            return FakeResponse({"results": [{
                "city": "Kolkata", "state": "West Bengal", "country": "India",
                "country_code": "in", "lat": 22.5726, "lon": 88.3639,
                "formatted": "Kolkata, West Bengal, India", "rank": {"confidence": 0.98},
            }]})
        if "api.openweathermap.org/data/2.5/weather" in url:
            return FakeResponse({
                "dt": 1796788800, "timezone": 19800, "name": "Siliguri",
                "sys": {"country": "IN"},
                "weather": [{"description": "clear sky", "icon": "01d"}],
                "main": {"temp": 25.5, "feels_like": 26.0, "humidity": 56},
                "wind": {"speed": 2.0},
            })
        if "api.openweathermap.org/data/2.5/forecast" in url:
            stamp = 1796788800
            return FakeResponse({"list": [
                {"dt": stamp, "main": {"temp": 26}, "weather": [{"description": "clear sky", "icon": "01d"}], "pop": 0.1},
                {"dt": stamp + 10800, "main": {"temp": 20}, "weather": [{"description": "few clouds", "icon": "02n"}], "pop": 0.4},
            ]})
        return FakeResponse({}, 404)


@pytest.mark.asyncio
async def test_geoapify_city_resolution_normalizes_city(monkeypatch):
    monkeypatch.setattr(geoapify.settings, "geoapify_api_key", "test-key")
    monkeypatch.setattr(geoapify.httpx, "AsyncClient", FakeAsyncClient)

    result = await geoapify.resolve_locality("Kolkata")

    assert result["name"] == "Kolkata"
    assert result["latitude"] == pytest.approx(22.5726)
    assert result["longitude"] == pytest.approx(88.3639)
    assert result["provider"] == "geoapify"


@pytest.mark.asyncio
async def test_geoapify_nearby_normalizes_places_and_distance(monkeypatch):
    class PlacesClient(FakeAsyncClient):
        async def get(self, url, params=None):
            return FakeResponse({"features": [{
                "type": "Feature",
                "geometry": {"type": "Point", "coordinates": [88.3639, 22.5726]},
                "properties": {
                    "place_id": "poi-1", "name": "A small garden", "formatted": "Central Kolkata",
                    "categories": ["leisure", "leisure.park", "leisure.park.garden"],
                    "datasource": {"sourcename": "openstreetmap"},
                },
            }]})

    monkeypatch.setattr(geoapify.settings, "geoapify_api_key", "test-key")
    monkeypatch.setattr(geoapify.httpx, "AsyncClient", PlacesClient)

    result = await geoapify.search_local_places(
        latitude=22.5726, longitude=88.3639, category="nature", radius_m=5000, limit=10,
    )

    assert result["status"] == "results"
    assert result["results"][0]["name"] == "A small garden"
    assert result["results"][0]["distance_m"] == 0
    assert "not an editorially verified" in result["coverage_note"]


def test_local_category_catalog_exposes_all_discovery_groups():
    categories = geoapify.public_categories()
    assert {category["id"] for category in categories} == {
        "offbeat", "food", "culture", "nature", "markets", "stays",
    }
    assert all(category["label"] and category["description"] for category in categories)


@pytest.mark.asyncio
async def test_openweather_adapter_aggregates_three_hour_rows_into_daily_forecast(monkeypatch):
    monkeypatch.setattr(openweather.settings, "openweather_api_key", "test-key")
    monkeypatch.setattr(openweather.httpx, "AsyncClient", FakeAsyncClient)

    result = await openweather.get_forecast("Siliguri", 5)

    assert result["provider"] == "openweather"
    assert result["location"]["name"] == "Siliguri"
    assert result["current"]["wind_kph"] == 7.2
    assert len(result["forecast"]) == 1
    assert result["forecast"][0]["min_c"] == 20
    assert result["forecast"][0]["max_c"] == 26
    assert result["forecast"][0]["chance_of_rain"] == 40
