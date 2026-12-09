from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Any

import httpx

from app.core.config import settings


class GeoapifyProviderError(RuntimeError):
    def __init__(self, code: str, message: str, http_status: int = 502):
        super().__init__(message)
        self.code = code
        self.message = message
        self.http_status = http_status


LOCAL_CATEGORIES: tuple[dict[str, Any], ...] = (
    {
        "id": "offbeat",
        "label": "Offbeat & lesser-known",
        "description": "Small sights, heritage corners, gardens and places beyond the obvious checklist.",
        "icon": "✳",
        "geo_categories": ["tourism.sights", "heritage", "leisure.park", "leisure.park.garden", "entertainment.museum"],
    },
    {
        "id": "food",
        "label": "Food & cafés",
        "description": "Independent-feeling places to eat, pause for coffee or try something local.",
        "icon": "⌁",
        "geo_categories": ["catering.restaurant", "catering.cafe", "catering.fast_food", "catering.food_court"],
    },
    {
        "id": "culture",
        "label": "Culture & history",
        "description": "Museums, cultural venues, monuments and historic places.",
        "icon": "◉",
        "geo_categories": ["entertainment.museum", "entertainment.culture", "heritage", "tourism.attraction"],
    },
    {
        "id": "nature",
        "label": "Parks & outdoors",
        "description": "Green spaces, gardens and nature-led places for a slower afternoon.",
        "icon": "◇",
        "geo_categories": ["leisure.park", "leisure.park.garden", "leisure.park.nature_reserve"],
    },
    {
        "id": "markets",
        "label": "Markets & shopping",
        "description": "Markets, shopping streets and local retail areas.",
        "icon": "＋",
        "geo_categories": ["commercial.marketplace", "commercial.shopping_mall", "commercial.supermarket"],
    },
    {
        "id": "stays",
        "label": "Places to stay",
        "description": "Hotels, hostels, guest houses and alternative accommodation.",
        "icon": "⌂",
        "geo_categories": ["accommodation.hotel", "accommodation.hostel", "accommodation.guest_house"],
    },
)

CATEGORY_BY_ID = {str(item["id"]): item for item in LOCAL_CATEGORIES}


def public_categories() -> list[dict[str, str]]:
    return [{key: str(item[key]) for key in ("id", "label", "description", "icon")} for item in LOCAL_CATEGORIES]


def _distance_m(lat1: float, lon1: float, lat2: float, lon2: float) -> int:
    radius = 6_371_000
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return round(radius * 2 * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1 - a))))


def _require_key() -> str:
    if not settings.geoapify_api_key:
        raise GeoapifyProviderError(
            "geoapify_not_configured",
            "Local city discovery is not configured. Add GEOAPIFY_API_KEY to the private root .env file.",
            503,
        )
    return settings.geoapify_api_key


async def resolve_locality(query: str) -> dict[str, Any]:
    key = _require_key()
    params = {"text": query, "type": "city", "format": "json", "limit": 5, "lang": "en", "apiKey": key}
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(16.0, connect=6.0)) as client:
            response = await client.get("https://api.geoapify.com/v1/geocode/search", params=params)
    except httpx.TimeoutException as error:
        raise GeoapifyProviderError("geoapify_timeout", "The local-place provider took too long to respond.", 504) from error
    except httpx.RequestError as error:
        raise GeoapifyProviderError("geoapify_unreachable", "The local-place provider could not be reached.", 502) from error

    if response.status_code >= 400:
        if response.status_code in {401, 403}:
            raise GeoapifyProviderError("geoapify_auth_failed", "Geoapify did not accept the configured key.", 503)
        raise GeoapifyProviderError("geoapify_provider_error", "Geoapify could not resolve that city right now.", 502)
    try:
        results = response.json().get("results", [])
        if not results:
            raise GeoapifyProviderError("locality_not_found", "No city-level match was found. Try adding the state or country.", 404)
        result = results[0]
        latitude, longitude = float(result["lat"]), float(result["lon"])
    except GeoapifyProviderError:
        raise
    except (ValueError, TypeError, KeyError, AttributeError) as error:
        raise GeoapifyProviderError("geoapify_invalid_response", "The local-place provider returned an unexpected city result.", 502) from error

    address_parts = [result.get("state"), result.get("country")]
    return {
        "name": result.get("city") or result.get("name") or result.get("address_line1") or query,
        "formatted": result.get("formatted") or ", ".join(str(part) for part in address_parts if part),
        "latitude": latitude,
        "longitude": longitude,
        "state": result.get("state"),
        "country": result.get("country"),
        "country_code": result.get("country_code"),
        "result_type": result.get("result_type"),
        "confidence": (result.get("rank") or {}).get("confidence"),
        "provider": "geoapify",
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
    }


async def search_local_places(
    *, latitude: float, longitude: float, category: str, radius_m: int = 5000, limit: int = 24, language: str = "en"
) -> dict[str, Any]:
    key = _require_key()
    category_config = CATEGORY_BY_ID.get(category)
    if category_config is None:
        raise GeoapifyProviderError("unknown_local_category", "Choose one of Caravan's local discovery categories.", 422)

    params = {
        "categories": ",".join(category_config["geo_categories"]),
        "filter": f"circle:{longitude},{latitude},{radius_m}",
        "bias": f"proximity:{longitude},{latitude}",
        "limit": min(max(limit, 1), 40),
        "lang": (language or "en").split("-")[0][:2],
        "apiKey": key,
    }
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(20.0, connect=7.0)) as client:
            response = await client.get("https://api.geoapify.com/v2/places", params=params)
    except httpx.TimeoutException as error:
        raise GeoapifyProviderError("geoapify_timeout", "The local-place search took too long to respond.", 504) from error
    except httpx.RequestError as error:
        raise GeoapifyProviderError("geoapify_unreachable", "The local-place provider could not be reached.", 502) from error

    if response.status_code >= 400:
        if response.status_code in {401, 403}:
            raise GeoapifyProviderError("geoapify_auth_failed", "Geoapify did not accept the configured key or its current plan.", 503)
        raise GeoapifyProviderError("geoapify_provider_error", "The local-place provider could not complete this search.", 502)

    try:
        features = response.json().get("features", [])
    except (ValueError, AttributeError) as error:
        raise GeoapifyProviderError("geoapify_invalid_response", "The local-place provider returned an unexpected result set.", 502) from error

    places: list[dict[str, Any]] = []
    seen: set[str] = set()
    for feature in features:
        properties = feature.get("properties") or {}
        coords = (feature.get("geometry") or {}).get("coordinates") or []
        if len(coords) < 2:
            continue
        try:
            lon, lat = float(coords[0]), float(coords[1])
        except (TypeError, ValueError):
            continue
        name = properties.get("name") or properties.get("address_line1")
        place_id = properties.get("place_id") or f"{lat:.6f},{lon:.6f}"
        if not name or place_id in seen:
            continue
        seen.add(place_id)
        address = properties.get("formatted") or properties.get("address_line2") or properties.get("address_line1")
        categories = properties.get("categories") or []
        datasource = properties.get("datasource") or {}
        places.append({
            "place_id": place_id,
            "name": name,
            "formatted": address,
            "latitude": lat,
            "longitude": lon,
            "categories": categories,
            "primary_category": categories[-1] if categories else category,
            "distance_m": _distance_m(latitude, longitude, lat, lon),
            "website": properties.get("website"),
            "phone": (properties.get("contact") or {}).get("phone"),
            "opening_hours": properties.get("opening_hours"),
            "data_source": datasource.get("sourcename") or "OpenStreetMap",
            "map_url": f"https://www.google.com/maps/search/?api=1&query={lat:.6f},{lon:.6f}",
        })
    places.sort(key=lambda place: place["distance_m"] if place["distance_m"] is not None else 10**12)
    return {
        "status": "results" if places else "no_results",
        "category": category,
        "radius_m": radius_m,
        "provider": "geoapify",
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
        "results": places,
        "attribution": "Geoapify · OpenStreetMap contributors",
        "coverage_note": (
            "Places are returned from Geoapify's OpenStreetMap-based place catalogue. Coverage and category tagging vary by area; "
            "these results are discovery leads, not an editorially verified list of hidden gems. Distances are approximate straight-line measurements."
        ),
    }
