"""Opt-in provider checks for the user's local machine.

Run from apps/api after configuring the private repository-root .env:
    python scripts/smoke_providers.py

The script never prints API keys or raw provider response bodies. It makes
real requests to configured providers and may consume provider quota.
"""
from __future__ import annotations

import asyncio
from datetime import date
from decimal import Decimal
from pathlib import Path
import sys

if str(Path(__file__).resolve().parents[1]) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import settings  # noqa: E402
from app.providers.frankfurter import CurrencyProviderError, convert_currency  # noqa: E402
from app.providers.gemini import GeminiAdapter, GeminiProviderError  # noqa: E402
from app.providers.weatherapi import WeatherProviderError, get_forecast  # noqa: E402
from app.providers.ticketmaster import EventsProviderError, search_events  # noqa: E402


async def main() -> int:
    failures = 0
    checks = 0

    def report(name: str, state: str, detail: str) -> None:
        print(f"[{state}] {name}: {detail}")

    if settings.gemini_api_key:
        checks += 1
        try:
            text, model = await GeminiAdapter().generate(
                system_instruction="Reply with the exact text CARAVAN_GEMINI_OK and nothing else.",
                user_text="Connectivity check.",
                temperature=0,
                max_output_tokens=32,
            )
            report("Gemini", "PASS", f"model={model or settings.gemini_model or 'provider default'}; response received")
            if "CARAVAN_GEMINI_OK" not in text:
                report("Gemini response", "WARN", "A response arrived but did not match the connectivity phrase exactly.")
        except GeminiProviderError as exc:
            failures += 1
            report("Gemini", "FAIL", f"{exc.code}: {exc.message}")
    else:
        report("Gemini", "SKIP", "GEMINI_API_KEY is not configured")

    if settings.weatherapi_key:
        checks += 1
        try:
            weather = await get_forecast("London", 1, False)
            location = weather.get("location", {}).get("name") or "provider location"
            current = weather.get("current", {}).get("temperature_c")
            report("WeatherAPI", "PASS", f"forecast received for {location}; current temperature={current}")
        except WeatherProviderError as exc:
            failures += 1
            report("WeatherAPI", "FAIL", f"{exc.code}: {exc.message}")
    else:
        report("WeatherAPI", "SKIP", "WEATHERAPI_KEY is not configured")

    checks += 1
    try:
        rate = await convert_currency(Decimal("1"), "USD", "EUR")
        report("Frankfurter", "PASS", f"1 USD = {rate['rate']} EUR; rate date={rate['rate_date']}")
    except CurrencyProviderError as exc:
        failures += 1
        report("Frankfurter", "FAIL", f"{exc.code}: {exc.message}")

    if settings.ticketmaster_api_key:
        checks += 1
        try:
            events = await search_events("London", date.today().isoformat(), None, 1)
            report("Ticketmaster", "PASS", f"event lookup responded; returned={len(events.get('results', []))}")
        except EventsProviderError as exc:
            failures += 1
            report("Ticketmaster", "FAIL", f"{exc.code}: {exc.message}")
    else:
        report("Ticketmaster", "SKIP", "TICKETMASTER_API_KEY is not configured")

    if not settings.google_maps_routes_key and not settings.google_maps_server_key:
        report("Google Routes", "SKIP", "No Routes/server key is configured; no route request was made")
    else:
        report("Google Routes", "SKIP", "Key is configured. Use a real trip in Caravan to verify Routes without hard-coded test addresses.")

    print(f"\nConfigured provider checks attempted: {checks}; failures: {failures}.")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
