from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any

import httpx

from app.core.config import settings


class CurrencyProviderError(RuntimeError):
    def __init__(self, code: str, message: str, http_status: int = 502):
        super().__init__(message)
        self.code = code
        self.message = message
        self.http_status = http_status


async def convert_currency(amount: Decimal, source: str, target: str, on_date: date | None = None) -> dict[str, Any]:
    source = source.upper()
    target = target.upper()
    if source == target:
        return {
            "amount": str(amount), "from_currency": source, "to_currency": target,
            "rate": "1", "converted_amount": str(amount), "rate_date": (on_date or date.today()).isoformat(),
            "provider": "identity", "source_url": None,
        }

    base_url = settings.frankfurter_base_url.rstrip("/")
    endpoint = f"{base_url}/rates"
    params = {"base": source, "quotes": target}
    if on_date is not None:
        params["date"] = on_date.isoformat()
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(15.0, connect=6.0)) as client:
            response = await client.get(endpoint, params=params)
    except httpx.RequestError as error:
        raise CurrencyProviderError("currency_provider_unreachable", "Frankfurter could not be reached. Try again when you are online.", 502) from error
    if response.status_code == 404:
        raise CurrencyProviderError("currency_rate_unavailable", "No exchange rate was found for that currency pair and date.", 404)
    if response.status_code >= 400:
        raise CurrencyProviderError("currency_provider_error", "The exchange-rate provider returned an error.", 502)
    try:
        rows = response.json()
        if not isinstance(rows, list) or not rows:
            raise ValueError("empty rates")
        row = next(item for item in rows if item.get("base") == source and item.get("quote") == target)
        rate = Decimal(str(row["rate"]))
        converted = (amount * rate).quantize(Decimal("0.01"))
        rate_date = row["date"]
    except (ValueError, KeyError, StopIteration, TypeError) as error:
        raise CurrencyProviderError("currency_invalid_response", "The exchange-rate provider returned an unexpected response.", 502) from error
    return {
        "amount": str(amount), "from_currency": source, "to_currency": target,
        "rate": str(rate), "converted_amount": str(converted), "rate_date": rate_date,
        "provider": "frankfurter", "source_url": "https://frankfurter.dev/",
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
        "disclaimer": "Reference exchange rate only. Your bank, card network or cash exchange provider may use a different rate or fee.",
    }


async def list_currencies() -> list[dict[str, str]]:
    """Return the currencies currently supported by Frankfurter v2.

    The catalogue shape is normalised defensively so UI code does not need to
    know whether the provider serialises its mapping as an object or array.
    """
    endpoint = f"{settings.frankfurter_base_url.rstrip('/')}/currencies"
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(15.0, connect=6.0)) as client:
            response = await client.get(endpoint)
    except httpx.RequestError as error:
        raise CurrencyProviderError("currency_provider_unreachable", "The currency catalogue could not be reached. Try again when you are online.", 502) from error
    if response.status_code >= 400:
        raise CurrencyProviderError("currency_catalogue_unavailable", "The currency provider could not load its supported-currency list.", 502)
    try:
        payload = response.json()
        rows: list[dict[str, Any]] = []
        if isinstance(payload, dict):
            for code, details in payload.items():
                if isinstance(details, dict):
                    rows.append({"currency": str(details.get("iso_code") or details.get("code") or code), "name": str(details.get("name") or code), "type": str(details.get("type") or "currency")})
                elif isinstance(details, str):
                    rows.append({"currency": str(code), "name": details, "type": "currency"})
        elif isinstance(payload, list):
            for details in payload:
                if not isinstance(details, dict):
                    continue
                code = details.get("iso_code") or details.get("code") or details.get("currency")
                if code:
                    rows.append({"currency": str(code), "name": str(details.get("name") or code), "type": str(details.get("type") or "currency")})
        cleaned = [row for row in rows if len(row["currency"]) == 3 and row["currency"].isalpha() and row["type"].lower() in {"currency", "fiat", ""}]
        if not cleaned:
            raise ValueError("empty currency catalogue")
        unique = {item["currency"].upper(): {**item, "currency": item["currency"].upper()} for item in cleaned}
        return sorted(unique.values(), key=lambda item: (item["currency"] != "INR", item["currency"] != "USD", item["currency"] != "EUR", item["currency"]))
    except (ValueError, TypeError, AttributeError) as error:
        raise CurrencyProviderError("currency_invalid_response", "The currency provider returned an unexpected currency list.", 502) from error
