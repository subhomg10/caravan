from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import httpx

from app.core.config import settings


class EventsProviderError(RuntimeError):
    def __init__(self, code: str, message: str, http_status: int = 502):
        super().__init__(message)
        self.code = code
        self.message = message
        self.http_status = http_status


async def search_events(city: str, start: str | None = None, end: str | None = None, size: int = 20) -> dict[str, Any]:
    if not settings.ticketmaster_api_key:
        raise EventsProviderError("events_not_configured", "Event discovery is not configured yet. Add TICKETMASTER_API_KEY to the private root .env file.", 503)
    params: dict[str, Any] = {"apikey": settings.ticketmaster_api_key, "city": city, "size": size, "sort": "date,asc"}
    if start:
        params["startDateTime"] = f"{start}T00:00:00Z"
    if end:
        params["endDateTime"] = f"{end}T23:59:59Z"
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(20.0, connect=7.0)) as client:
            response = await client.get("https://app.ticketmaster.com/discovery/v2/events.json", params=params)
    except httpx.RequestError as error:
        raise EventsProviderError("events_unreachable", "Ticketmaster could not be reached from the API server.", 502) from error
    if response.status_code in {401, 403}:
        raise EventsProviderError("events_auth_failed", "Ticketmaster did not accept the configured API key.", 503)
    if response.status_code >= 400:
        raise EventsProviderError("events_provider_error", "Ticketmaster returned an unexpected error.", 502)
    try:
        payload = response.json()
    except ValueError as error:
        raise EventsProviderError("events_invalid_response", "Ticketmaster returned an unreadable response.", 502) from error
    embedded = payload.get("_embedded", {}) if isinstance(payload, dict) else {}
    events = []
    for item in embedded.get("events", []):
        dates = item.get("dates", {}).get("start", {})
        venues = item.get("_embedded", {}).get("venues", [])
        venue = venues[0] if venues else {}
        events.append({
            "id": item.get("id"), "name": item.get("name"), "url": item.get("url"),
            "date": dates.get("localDate"), "time": dates.get("localTime"),
            "status": item.get("dates", {}).get("status", {}).get("code"),
            "venue": venue.get("name"), "address": venue.get("address", {}).get("line1"),
            "city": venue.get("city", {}).get("name"), "country": venue.get("country", {}).get("name"),
            "image": next((image.get("url") for image in item.get("images", []) if image.get("ratio") == "16_9"), None),
            "category": ((item.get("classifications") or [{}])[0].get("segment") or {}).get("name"),
        })
    return {
        "city": city, "results": events, "total": payload.get("page", {}).get("totalElements", len(events)),
        "provider": "ticketmaster", "retrieved_at": datetime.now(timezone.utc).isoformat(),
        "source_url": "https://developer.ticketmaster.com/products-and-docs/apis/discovery-api/v2/",
        "coverage_note": "Ticketmaster coverage varies by country, city and event category. An empty result does not prove that no events are happening.",
    }
