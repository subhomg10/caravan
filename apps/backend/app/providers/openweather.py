from __future__ import annotations

import asyncio
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx

from app.core.config import settings


class OpenWeatherProviderError(RuntimeError):
    def __init__(self, code: str, message: str, http_status: int = 502):
        super().__init__(message)
        self.code = code
        self.message = message
        self.http_status = http_status


async def get_forecast(query: str, days: int = 5) -> dict[str, Any]:
    if not settings.openweather_api_key:
        raise OpenWeatherProviderError("openweather_not_configured", "OpenWeather is not configured.", 503)

    params = {"q": query, "appid": settings.openweather_api_key, "units": "metric", "lang": "en"}
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(18.0, connect=6.0)) as client:
            current_response, forecast_response = await asyncio.gather(
                client.get("https://api.openweathermap.org/data/2.5/weather", params=params),
                client.get("https://api.openweathermap.org/data/2.5/forecast", params=params),
            )
    except httpx.TimeoutException as error:
        raise OpenWeatherProviderError("openweather_timeout", "OpenWeather did not respond in time.", 504) from error
    except httpx.RequestError as error:
        raise OpenWeatherProviderError("openweather_unreachable", "OpenWeather could not be reached from the API server.", 502) from error

    for response in (current_response, forecast_response):
        if response.status_code >= 400:
            try:
                provider_code = str(response.json().get("cod", response.status_code))
            except (ValueError, AttributeError):
                provider_code = str(response.status_code)
            if provider_code == "404":
                raise OpenWeatherProviderError("weather_location_not_found", "OpenWeather could not find that location.", 404)
            if provider_code in {"401", "403"}:
                raise OpenWeatherProviderError("openweather_auth_failed", "OpenWeather did not accept the configured key or subscription.", 503)
            raise OpenWeatherProviderError("openweather_provider_error", "OpenWeather returned an unexpected error.", 502)

    try:
        current_payload = current_response.json()
        forecast_payload = forecast_response.json()
        local_offset = int(current_payload.get("timezone", 0))
        local_tz = timezone(timedelta(seconds=local_offset))
        current_time = datetime.fromtimestamp(int(current_payload["dt"]), tz=timezone.utc).astimezone(local_tz)
        weather = (current_payload.get("weather") or [{}])[0]
        main = current_payload["main"]
        wind = current_payload.get("wind") or {}
        place = current_payload.get("name") or query
        sys_data = current_payload.get("sys") or {}
        forecast_rows = forecast_payload.get("list") or []
    except (ValueError, TypeError, KeyError, AttributeError) as error:
        raise OpenWeatherProviderError("openweather_invalid_response", "OpenWeather returned an unexpected forecast response.", 502) from error

    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in forecast_rows:
        try:
            local_dt = datetime.fromtimestamp(int(row["dt"]), tz=timezone.utc).astimezone(local_tz)
            grouped[local_dt.date().isoformat()].append(row)
        except (ValueError, TypeError, KeyError):
            continue

    daily: list[dict[str, Any]] = []
    for date_key in sorted(grouped)[: min(max(days, 1), 5)]:
        rows = grouped[date_key]
        temps = [float((row.get("main") or {}).get("temp", 0)) for row in rows]
        conditions = Counter(
            ((row.get("weather") or [{}])[0].get("description") or (row.get("weather") or [{}])[0].get("main") or "Conditions unavailable")
            for row in rows
        )
        representative = max(rows, key=lambda row: float((row.get("pop") or 0)))
        representative_weather = (representative.get("weather") or [{}])[0]
        daily.append({
            "date": date_key,
            "max_c": max(temps) if temps else None,
            "min_c": min(temps) if temps else None,
            "chance_of_rain": round(max((float(row.get("pop") or 0) for row in rows), default=0) * 100),
            "condition": conditions.most_common(1)[0][0] if conditions else "Conditions unavailable",
            "icon": representative_weather.get("icon"),
            "sunrise": None,
            "sunset": None,
        })

    return {
        "location": {
            "name": place,
            "region": None,
            "country": sys_data.get("country"),
            "localtime": current_time.strftime("%Y-%m-%d %H:%M"),
        },
        "current": {
            "temperature_c": main.get("temp"),
            "feels_like_c": main.get("feels_like"),
            "condition": weather.get("description") or weather.get("main"),
            "icon": weather.get("icon"),
            "wind_kph": round(float(wind.get("speed", 0)) * 3.6, 1),
            "humidity": main.get("humidity"),
            "precip_mm": (current_payload.get("rain") or {}).get("1h"),
            "last_updated": current_time.strftime("%Y-%m-%d %H:%M"),
        },
        "forecast": daily,
        "alerts": [],
        "provider": "openweather",
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
        "source_url": "https://openweathermap.org/",
        "freshness_note": "OpenWeather provides a five-day forecast in three-hour steps, aggregated here into daily ranges. Check local conditions before travelling.",
    }
