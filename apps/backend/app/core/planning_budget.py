"""Deterministic whole-party spending limits shared by the planning routes."""

from dataclasses import dataclass
from decimal import Decimal, ROUND_CEILING, ROUND_HALF_UP
from typing import Literal
import re
import unicodedata


CENT = Decimal("0.01")
ZERO = Decimal("0.00")
Journey = Literal["same_state", "interstate", "international"]
MINIMUM_INR: dict[Journey, int] = {"same_state": 5000, "interstate": 20000, "international": 100000}


def _normalize(value: object) -> str:
    return " ".join(unicodedata.normalize("NFKC", str(value or "")).casefold().split())


def classify_journey(origin: dict, destination: dict) -> Journey:
    countries = [_normalize(place.get("country_code")) for place in (origin, destination)]
    if any(not re.fullmatch("[a-z]{2}", code) for code in countries):
        raise ValueError("Choose a more specific starting point or destination so Caravan can verify both countries.")
    if countries[0] != countries[1]:
        return "international"
    codes = [_normalize(place.get("region_code")) for place in (origin, destination)]
    regions = codes if all(codes) else [_normalize(place.get("region")) for place in (origin, destination)]
    if not all(regions):
        raise ValueError("Choose a more specific starting point or destination so Caravan can verify both states or provinces.")
    return "same_state" if regions[0] == regions[1] else "interstate"


@dataclass(frozen=True)
class SpendingLimit:
    budget: Decimal

    @property
    def reserve(self) -> Decimal:
        return (self.budget * Decimal("0.10")).quantize(CENT, rounding=ROUND_HALF_UP)

    @property
    def available(self) -> Decimal:
        return self.budget - self.reserve

    def required_budget(self, high: Decimal) -> Decimal:
        # Find the first cent that covers the cost with the same rounded reserve.
        target = (high / Decimal("0.90")).quantize(CENT, rounding=ROUND_CEILING)
        while high <= SpendingLimit(target - CENT).available:
            target -= CENT
        return target


@dataclass(frozen=True)
class Cost:
    low: Decimal = ZERO
    typical: Decimal = ZERO
    high: Decimal = ZERO

    def __add__(self, other: "Cost") -> "Cost":
        return Cost(self.low + other.low, self.typical + other.typical, self.high + other.high)

    def __mul__(self, quantity: int) -> "Cost":
        return Cost(self.low * quantity, self.typical * quantity, self.high * quantity)

    def amounts(self, people: int = 1) -> dict[str, float]:
        return {
            name: float((getattr(self, name) / people).quantize(CENT, rounding=ROUND_HALF_UP))
            for name in ("low", "typical", "high")
        }


def budget_conflict(limit: SpendingLimit, known_high: Decimal, currency: str, reason: str) -> dict:
    additional = limit.required_budget(known_high) - limit.budget
    return {
        "code": "budget_infeasible",
        "message": (
            f"{reason} Estimated spending of {currency} {known_high:,.2f} exceeds "
            f"the {currency} {limit.available:,.2f} available after the emergency reserve. "
            f"This requires at least {currency} {additional:,.2f} more at the current estimates. "
            "Consider a shorter trip, cheaper transport or accommodation, or fewer optional activities."
        ),
        "currency": currency,
        "planned_spend_limit": float(limit.available),
        "known_high": float(known_high),
        "additional_budget": float(additional),
    }
