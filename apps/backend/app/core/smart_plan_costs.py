from decimal import Decimal
from typing import Any

from app.core.planning_budget import Cost, SpendingLimit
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


class PlanCosts:
    def __init__(self, request: PlannerGenerateRequest, days: int):
        self.request = request
        self.limit = SpendingLimit(request.budget_total)
        self.days = days
        quotes = request.costs
        intercity_quote = quotes.intercity_by_mode.get(request.intercity_mode) if quotes.intercity_by_mode else quotes.intercity
        stays = [(None, quotes.room_night), *quotes.lodging_alternatives.items()]
        self.stay, lodging_quote = min(
            stays, key=lambda entry: entry[1].high if entry[1] else Decimal("Infinity")
        )
        self.daily_meals = _cost(quotes.meals_person_day, request.traveller_count)
        self.daily_local = _cost(quotes.local_group_day)
        self.nightly_room = _cost(lodging_quote, quotes.room_count)
        self.baseline = {
            INTERCITY: _cost(intercity_quote),
            LODGING: _cost(lodging_quote, quotes.room_count * (days - 1)),
            FOOD: _cost(quotes.meals_person_day, request.traveller_count * days),
            LOCAL: _cost(quotes.local_group_day, days),
            OTHER: _cost(quotes.other_group),
        }
        self.fixed = _sum(self.baseline.values())

    @staticmethod
    def food_stop(place: dict) -> bool:
        return bool(set(place["types"]) & {"restaurant", "cafe", "coffee_shop", "bakery", "meal_takeaway"})

    def stop_cost(self, place: dict) -> Cost | None:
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
            "assumptions": assumptions,
            "target_budget": float(self.limit.budget),
            "emergency_reserve": float(self.limit.reserve),
            "planned_spend_limit": float(self.limit.available),
            "discretionary_balance": None if unresolved else float(self.limit.available - known.high),
            "budget_fit": "provisional" if unresolved else "within_budget",
            "estimate_note": "Estimates depend on the prices and assumptions you supply. Actual prices and availability may vary.",
        }
