from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import httpx

from app.core.config import settings


class WeatherProviderError(RuntimeError):
    def __init__(self, code: str, message: str, http_status: int = 502):
        super().__init__(message)
        self.code = code
        self.message = message
        self.http_status = http_status


async def get_forecast(query: str, days: int = 5, alerts: bool = True) -> dict[str, Any]:
    if not settings.weatherapi_key:
        raise WeatherProviderError("weather_not_configured", "Weather forecasts are not configured yet. Add WEATHERAPI_KEY to the private root .env file.", 503)
    params = {"key": settings.weatherapi_key, "q": query, "days": days, "aqi": "no", "alerts": "yes" if alerts else "no"}
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(20.0, connect=7.0)) as client:
            response = await client.get("https://api.weatherapi.com/v1/forecast.json", params=params)
    except httpx.TimeoutException as error:
        raise WeatherProviderError("weather_timeout", "The weather provider did not respond in time.", 504) from error
    except httpx.RequestError as error:
        raise WeatherProviderError("weather_unreachable", "The weather provider could not be reached from the API server.", 502) from error
    if response.status_code >= 400:
        try:
            provider_error = response.json().get("error", {})
            code = provider_error.get("code")
        except (ValueError, AttributeError):
            code = None
        if code == 1006:
            raise WeatherProviderError("weather_location_not_found", "WeatherAPI could not find that location.", 404)
        if code in {2006, 2007, 2008} or response.status_code in {401, 403}:
            raise WeatherProviderError("weather_auth_failed", "WeatherAPI did not accept the configured key or its current plan.", 503)
        if code == 1002:
            raise WeatherProviderError("weather_not_configured", "WeatherAPI requires a valid key.", 503)
        raise WeatherProviderError("weather_provider_error", "WeatherAPI returned an unexpected error.", 502)
    try:
        payload = response.json()
        current = payload["current"]
        forecast = payload["forecast"]["forecastday"]
        location = payload["location"]
    except (ValueError, KeyError, TypeError) as error:
        raise WeatherProviderError("weather_invalid_response", "WeatherAPI returned an unexpected response.", 502) from error
    return {
        "location": {
            "name": location.get("name"), "region": location.get("region"),
            "country": location.get("country"), "localtime": location.get("localtime"),
        },
        "current": {
            "temperature_c": current.get("temp_c"), "feels_like_c": current.get("feelslike_c"),
            "condition": current.get("condition", {}).get("text"),
            "icon": current.get("condition", {}).get("icon"),
            "wind_kph": current.get("wind_kph"), "humidity": current.get("humidity"),
            "precip_mm": current.get("precip_mm"), "last_updated": current.get("last_updated"),
        },
        "forecast": [
            {
                "date": day.get("date"), "max_c": day.get("day", {}).get("maxtemp_c"),
                "min_c": day.get("day", {}).get("mintemp_c"),
                "chance_of_rain": day.get("day", {}).get("daily_chance_of_rain"),
                "condition": day.get("day", {}).get("condition", {}).get("text"),
                "icon": day.get("day", {}).get("condition", {}).get("icon"),
                "sunrise": day.get("astro", {}).get("sunrise"),
                "sunset": day.get("astro", {}).get("sunset"),
            } for day in forecast
        ],
        "alerts": payload.get("alerts", {}).get("alert", []),
        "provider": "weatherapi",
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
        "source_url": "https://www.weatherapi.com/",
        "freshness_note": "Forecasts are provider predictions, not guarantees. Check local conditions before travelling.",
    }
