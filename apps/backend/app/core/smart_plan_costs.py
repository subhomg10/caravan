from decimal import Decimal, ROUND_CEILING, ROUND_HALF_UP
from typing import Any

from app.core.planning_budget import CENT, Cost, SpendingLimit
from app.schemas.planner import CostRange, PlannerGenerateRequest


INTERCITY = "Intercity travel"
LODGING = "Accommodation"
FOOD = "Food"
LOCAL = "Local transport"
ACTIVITIES = "Activities"
OTHER = "Other"


def _cost(value: CostRange | None, quantity: int = 1) -> Cost | None:
    if quantity == 0:
        return Cost()
    return Cost(value.low, value.typical, value.high) * quantity if value is not None else None


def _sum(costs) -> Cost:
    return sum((cost for cost in costs if cost is not None), Cost())


def _allowance(typical_inr: Decimal, rate: Decimal) -> Cost:
    typical = (typical_inr * rate).quantize(CENT, rounding=ROUND_HALF_UP)
    return Cost((typical * Decimal("0.75")).quantize(CENT, rounding=ROUND_HALF_UP), typical,
                (typical * Decimal("1.35")).quantize(CENT, rounding=ROUND_CEILING))


def _return_transport(request: PlannerGenerateRequest, distance_m: int, international: bool) -> Decimal:
    km = Decimal(distance_m) / 1000
    if request.intercity_mode == "road":
        cars = (request.traveller_count + 3) // 4
        return max(Decimal(200), km * 10) * cars  # Fuel and toll allowance per car, both ways.
    if request.intercity_mode == "train":
        return max(Decimal(150), km * Decimal("2.60")) * request.traveller_count
    base = 12000 if international else 3500
    return (base + km * 6) * request.traveller_count


class PlanCosts:
    def __init__(self, request: PlannerGenerateRequest, days: int, *, rate: Decimal | None = None,
                 distance_m: int | None = None, destination_country: str | None = None,
                 international: bool = False):
        self.request = request
        self.limit = SpendingLimit(request.budget_total)
        self.days = days
        self.rate = rate
        self.estimated_categories: set[str] = set()
        quotes = request.costs
        intercity_quote = quotes.intercity_by_mode.get(request.intercity_mode) if quotes.intercity_by_mode else quotes.intercity
        stays = [(None, quotes.room_night), *quotes.lodging_alternatives.items()]
        self.stay, lodging_quote = min(
            stays, key=lambda entry: entry[1].high if entry[1] else Decimal("Infinity")
        )
        # Broad economy planning allowances, independent of the user's budget ceiling.
        local_factor = Decimal(1 if destination_country == "IN" else 2)
        self.local_factor = local_factor

        def use_quote(category: str, quote: CostRange | None, typical_inr: Decimal | None, quantity: int = 1) -> Cost | None:
            if quote is not None or quantity == 0:
                return _cost(quote, quantity)
            if rate is None or typical_inr is None:
                return None
            self.estimated_categories.add(category)
            return _allowance(typical_inr, rate) * quantity

        modes = {"walk": 100, "bicycle": 250, "transit": 300, "drive": 900}
        room_count = quotes.room_count if rate is None or "room_count" in quotes.model_fields_set else (request.traveller_count + 1) // 2
        self.daily_meals = use_quote(FOOD, quotes.meals_person_day, 400 * local_factor, request.traveller_count)
        local = Decimal(modes.get(request.travel_mode, 500)) * local_factor
        local *= (request.traveller_count + 3) // 4 if request.travel_mode == "drive" else request.traveller_count
        self.daily_local = use_quote(LOCAL, quotes.local_group_day, local)
        self.nightly_room = use_quote(LODGING, lodging_quote, 1200 * local_factor, room_count if days > 1 else 0)
        self.baseline = {
            INTERCITY: use_quote(INTERCITY, intercity_quote, _return_transport(request, distance_m, international) if distance_m is not None else None),
            LODGING: self.nightly_room * (days - 1) if self.nightly_room is not None else None,
            FOOD: self.daily_meals * days if self.daily_meals is not None else None,
            LOCAL: self.daily_local * days if self.daily_local is not None else None,
            OTHER: use_quote(OTHER, quotes.other_group, 200 * local_factor * request.traveller_count),
        }
        self.fixed = _sum(self.baseline.values())

    @staticmethod
    def food_stop(place: dict) -> bool:
        return bool(set(place["types"]) & {"restaurant", "cafe", "coffee_shop", "bakery", "meal_takeaway"})

    def _supplied_stop_cost(self, place: dict) -> Cost | None:
        quotes = self.request.costs
        place_id = place["place_id"]
        if place_id in quotes.activity_quotes:
            return _cost(quotes.activity_quotes[place_id])
        if self.food_stop(place):
            # All meals are already included in the daily allowance.
            return Cost()
        if place.get("price_level") == "PRICE_LEVEL_FREE":
            return Cost()
        return _cost(quotes.activity_person, self.request.traveller_count)

    def stop_cost(self, place: dict) -> Cost | None:
        supplied = self._supplied_stop_cost(place)
        if supplied is not None or self.rate is None or place["place_id"] in self.request.must_visit_place_ids:
            return supplied
        price = {"PRICE_LEVEL_INEXPENSIVE": 250, "PRICE_LEVEL_MODERATE": 600,
                 "PRICE_LEVEL_EXPENSIVE": 1400, "PRICE_LEVEL_VERY_EXPENSIVE": 2500}
        typical = price.get(place.get("price_level"), 600) * self.local_factor
        return _allowance(typical, self.rate) * self.request.traveller_count

    def report(self, days: list[dict], fx_note: str | None) -> dict[str, Any]:
        daily = []
        activity_costs = []
        unknown_activities = []
        for index, day in enumerate(days):
            activity_lines = [self.stop_cost(stop) for stop in day["stops"]]
            activity_costs.extend(activity_lines)
            unknown_activities.extend(
                stop["display_name"] for stop, cost in zip(day["stops"], activity_lines) if cost is None
            )
            lines = [
                self.daily_meals,
                self.daily_local,
                self.nightly_room if index < self.days - 1 else Cost(),
                self.baseline[INTERCITY] if index == 0 else Cost(),
                self.baseline[OTHER] if index == 0 else Cost(),
                *activity_lines,
            ]
            daily.append({
                "day_number": day["day_number"],
                "known_group": _sum(lines).amounts(),
                "complete": all(cost is not None for cost in lines),
            })

        known_activities = _sum(activity_costs)
        known = self.fixed + known_activities
        people = self.request.traveller_count
        unresolved = [category for category, cost in self.baseline.items() if cost is None]
        unresolved.extend(unknown_activities)
        assumptions = [
            "Intercity estimates cover the return journey and the whole group. Enter existing transport or stay bookings in those same cost fields once.",
            "Daily meal costs cover all meals. The daily local transport estimate must cover all legs, including transfers and returning to your base.",
            "Activity estimates cover admission and any extra costs beyond the daily meal and local travel estimates.",
        ]
        estimated = self.estimated_categories.copy()
        if any(self._supplied_stop_cost(stop) is None and self.stop_cost(stop) is not None for day in days for stop in day["stops"]):
            estimated.add(ACTIVITIES)
        if estimated:
            assumptions.append("Caravan used economy planning allowances for missing prices. The upper allowance is used to limit spending. Replace assumptions with quotes for your dates.")
        if self.stay is not None:
            assumptions.append(f"Accommodation estimate uses the approved alternative {self.stay}.")
        if fx_note:
            assumptions.append(fx_note)
        if not unresolved:
            assert known.high <= self.limit.available
        return {
            "currency": self.request.budget_currency,
            "traveller_count": people,
            "per_person": None if unresolved else known.amounts(people),
            "group": None if unresolved else known.amounts(),
            "known_group": known.amounts(),
            "breakdown": [
                {
                    "category": name,
                    "group": cost.amounts() if cost is not None else None,
                    "per_person": cost.amounts(people) if cost is not None else None,
                    "known_group": known_activities.amounts() if name == ACTIVITIES and unknown_activities else None,
                }
                for name, cost in {**self.baseline, ACTIVITIES: None if unknown_activities else known_activities}.items()
            ],
            "daily": daily,
            "unresolved": unresolved,
            "estimated_categories": sorted(estimated),
            "assumptions": assumptions,
            "target_budget": float(self.limit.budget),
            "emergency_reserve": float(self.limit.reserve),
            "planned_spend_limit": float(self.limit.available),
            "discretionary_balance": None if unresolved else float(self.limit.available - known.high),
            "budget_fit": "provisional" if unresolved else "within_budget",
            "estimate_note": "These are planning estimates. Check actual prices and availability before booking.",
        }
