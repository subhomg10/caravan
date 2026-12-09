from __future__ import annotations

import asyncio
import json
import math
import uuid
from datetime import date, datetime, time, timedelta, timezone
from typing import Any
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, HTTPException, status

from app.core.config import settings
from app.core.rate_limit import limit_ai_requests
from app.providers.gemini import GeminiAdapter, GeminiProviderError, parse_json_response
from app.providers.google_places import (
    DestinationProviderError,
    GooglePlacesAdapter,
    normalise_nearby_place,
    normalise_place_details,
)
from app.providers.google_routes import RoutesProviderError, compute_route
from app.schemas.planner import DestinationRecommendationRequest, PlannerGenerateRequest

router = APIRouter(prefix="/planner", tags=["smart trip planner"])


INTEREST_LABELS = {
    "food": "food and local dining",
    "culture": "culture and museums",
    "history": "history and heritage",
    "nature": "nature and green spaces",
    "adventure": "adventure and active experiences",
    "shopping": "markets and shopping",
    "art": "art and design",
    "photography": "photography-friendly places",
    "relaxation": "slow travel and relaxation",
    "nightlife": "nightlife and evening experiences",
    "family": "family-friendly activities",
}

SIGHT_TYPES = [
    "tourist_attraction", "museum", "art_gallery", "park", "historical_landmark",
    "monument", "beach", "zoo", "aquarium",
]
FOOD_TYPES = ["restaurant", "cafe", "coffee_shop", "bakery"]
EXTRA_TYPES = {
    "nature": ["national_park", "hiking_area", "beach", "park"],
    "adventure": ["amusement_park", "campground", "zoo", "aquarium"],
    "shopping": ["shopping_mall", "market", "book_store", "gift_shop"],
    "culture": ["museum", "art_gallery", "historical_landmark", "monument"],
    "history": ["historical_landmark", "monument", "museum"],
    "art": ["art_gallery", "museum"],
}


def _places_provider() -> GooglePlacesAdapter:
    if not settings.google_maps_server_key_pool:
        raise HTTPException(
            status_code=503,
            detail={"code": "places_not_configured", "message": "Destination search is not configured. Add GOOGLE_MAPS_SERVER_KEY and enable Places API (New)."},
        )
    return GooglePlacesAdapter(settings.google_maps_server_key_pool)


def _days_between(start: date, end: date) -> int:
    return (end - start).days + 1


def _recommendation_schema() -> dict[str, Any]:
    return {
        "type": "OBJECT",
        "properties": {
            "recommendations": {
                "type": "ARRAY",
                "items": {
                    "type": "OBJECT",
                    "properties": {
                        "name": {"type": "STRING"},
                        "region": {"type": "STRING"},
                        "why": {"type": "STRING"},
                        "best_for": {"type": "STRING"},
                    },
                    "required": ["name", "region", "why", "best_for"],
                },
            }
        },
        "required": ["recommendations"],
    }


def _plan_schema() -> dict[str, Any]:
    return {
        "type": "OBJECT",
        "properties": {
            "days": {
                "type": "ARRAY",
                "items": {
                    "type": "OBJECT",
                    "properties": {
                        "day_number": {"type": "INTEGER"},
                        "title": {"type": "STRING"},
                        "summary": {"type": "STRING"},
                        "stops": {
                            "type": "ARRAY",
                            "items": {
                                "type": "OBJECT",
                                "properties": {
                                    "place_id": {"type": "STRING"},
                                    "start_time": {"type": "STRING"},
                                    "duration_minutes": {"type": "INTEGER"},
                                    "category": {"type": "STRING", "enum": ["sightseeing", "food", "culture", "nature", "shopping", "activity"]},
                                    "description": {"type": "STRING"},
                                },
                                "required": ["place_id", "start_time", "duration_minutes", "category", "description"],
                            },
                        },
                    },
                    "required": ["day_number", "title", "summary", "stops"],
                },
            },
            "budget_estimate": {
                "type": "OBJECT",
                "properties": {
                    "per_person_low": {"type": "NUMBER"},
                    "per_person_typical": {"type": "NUMBER"},
                    "per_person_high": {"type": "NUMBER"},
                    "breakdown": {
                        "type": "ARRAY",
                        "items": {
                            "type": "OBJECT",
                            "properties": {
                                "category": {"type": "STRING"},
                                "low": {"type": "NUMBER"},
                                "typical": {"type": "NUMBER"},
                                "high": {"type": "NUMBER"},
                            },
                            "required": ["category", "low", "typical", "high"],
                        },
                    },
                    "assumptions": {"type": "ARRAY", "items": {"type": "STRING"}},
                },
                "required": ["per_person_low", "per_person_typical", "per_person_high", "breakdown", "assumptions"],
            },
        },
        "required": ["days", "budget_estimate"],
    }


def _raise_places(error: DestinationProviderError) -> None:
    raise HTTPException(status_code=error.http_status, detail={"code": error.code, "message": error.message}) from error


def _maps_url(origin: str, destination: str, travel_mode: str) -> str:
    mode = {"drive": "driving", "walk": "walking", "bicycle": "bicycling", "transit": "transit"}[travel_mode]
    query = urlencode({"api": 1, "origin": origin, "destination": destination, "travelmode": mode})
    return f"https://www.google.com/maps/dir/?{query}"


async def _safe_route(origin: str, destination: str, travel_mode: str) -> dict[str, Any]:
    try:
        route = await compute_route(origin, destination, travel_mode)
        return {"status": "computed", **route}
    except RoutesProviderError as error:
        return {
            "status": "external_map_only",
            "mode": travel_mode,
            "origin": origin,
            "destination": destination,
            "distance_meters": None,
            "duration_seconds": None,
            "google_maps_url": _maps_url(origin, destination, travel_mode),
            "route_metrics_available": False,
            "message": error.message,
        }


async def _limited_safe_route(
    semaphore: asyncio.Semaphore,
    origin: str,
    destination: str,
    travel_mode: str,
) -> dict[str, Any]:
    """Keep route-provider concurrency bounded for multi-stop trips."""
    async with semaphore:
        return await _safe_route(origin, destination, travel_mode)


def _validate_money(value: Any, label: str) -> float:
    try:
        amount = float(value)
    except (TypeError, ValueError, OverflowError) as error:
        raise HTTPException(status_code=502, detail={"code": "budget_estimate_invalid", "message": f"The budget model returned an invalid {label} estimate. Please try again."}) from error
    if not math.isfinite(amount) or amount < 0 or amount > 1_000_000_000:
        raise HTTPException(status_code=502, detail={"code": "budget_estimate_invalid", "message": f"The budget model returned an invalid {label} estimate. Please try again."})
    return round(amount, 2)


def _clean_budget(raw: Any, currency: str, traveller_count: int, target: float | None) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise HTTPException(status_code=502, detail={"code": "budget_estimate_missing", "message": "The planner did not return a usable budget estimate. Please generate the plan again."})
    low = _validate_money(raw.get("per_person_low"), "low")
    typical = _validate_money(raw.get("per_person_typical"), "typical")
    high = _validate_money(raw.get("per_person_high"), "high")
    if not (low <= typical <= high) or high <= 0:
        raise HTTPException(status_code=502, detail={"code": "budget_estimate_invalid", "message": "The planner returned budget ranges in the wrong order. Please generate the plan again."})
    breakdown: list[dict[str, Any]] = []
    raw_breakdown = raw.get("breakdown", [])
    if isinstance(raw_breakdown, list):
        for entry in raw_breakdown[:8]:
            if not isinstance(entry, dict):
                continue
            category = " ".join(str(entry.get("category", "")).split())[:60]
            if not category:
                continue
            cat_low = _validate_money(entry.get("low"), f"{category} low")
            cat_typical = _validate_money(entry.get("typical"), f"{category} typical")
            cat_high = _validate_money(entry.get("high"), f"{category} high")
            if cat_low <= cat_typical <= cat_high:
                breakdown.append({
                    "category": category,
                    "per_person": {"low": cat_low, "typical": cat_typical, "high": cat_high},
                    "group": {"low": round(cat_low * traveller_count, 2), "typical": round(cat_typical * traveller_count, 2), "high": round(cat_high * traveller_count, 2)},
                })
    assumptions = [" ".join(str(item).split())[:280] for item in raw.get("assumptions", []) if str(item).strip()][:6] if isinstance(raw.get("assumptions"), list) else []
    fit = None
    if target is not None:
        group_typical = typical * traveller_count
        fit = "within_budget" if target >= group_typical * 1.05 else ("tight" if target >= low * traveller_count else "above_budget")
    return {
        "currency": currency,
        "traveller_count": traveller_count,
        "per_person": {"low": low, "typical": typical, "high": high},
        "group": {
            "low": round(low * traveller_count, 2),
            "typical": round(typical * traveller_count, 2),
            "high": round(high * traveller_count, 2),
        },
        "breakdown": breakdown,
        "assumptions": assumptions or ["Estimate assumes mid-range choices and shared accommodation where appropriate."],
        "target_budget": target,
        "budget_fit": fit,
        "estimate_note": "Indicative planning estimate, not live fares, hotel quotes, ticket prices or confirmed availability. Category estimates may not sum exactly to the headline total. Check current prices before booking.",
    }


@router.post("/destinations", status_code=status.HTTP_200_OK)
async def recommend_destinations(
    payload: DestinationRecommendationRequest,
    provider: GooglePlacesAdapter = Depends(_places_provider),
    _rate_limit: None = Depends(limit_ai_requests),
) -> dict[str, Any]:
    """Generate region-aware destination ideas, then verify each suggestion through Places Autocomplete."""
    if not settings.gemini_api_key:
        raise HTTPException(status_code=503, detail={"code": "gemini_not_configured", "message": "Destination recommendations need GEMINI_API_KEY in the root .env file."})
    try:
        origin_raw = await provider.resolve(place_id=payload.origin_place_id, language_code="en", session_token=None)
        origin = normalise_place_details(origin_raw, requested_place_id=payload.origin_place_id, requested_language="en")
    except DestinationProviderError as error:
        _raise_places(error)
    if not origin.get("coordinates"):
        raise HTTPException(status_code=422, detail={"code": "origin_coordinates_missing", "message": "Caravan could not locate that starting point. Choose a city or town result instead."})

    duration = _days_between(payload.start_date, payload.end_date)
    interests = ", ".join(INTEREST_LABELS[item] for item in payload.interests) if payload.interests else "a varied mix of local highlights"
    user_text = (
        f"Suggest exactly 5 real, visitor-friendly trip destinations for a traveller starting in {origin['display_name']}, "
        f"{origin.get('formatted_address') or ''}. The trip is {duration} days, {payload.traveller_count} traveller(s), "
        f"pace {payload.pace}, interests: {interests}. Total trip budget: {payload.budget_total or 'not specified'} {payload.budget_currency}. "
        f"Preferred long-distance travel mode: {payload.travel_mode}. Prioritise reachable places in the same country or nearby region; "
        "offer a sensible mix of distinct destination types. Avoid destinations that require unrealistic travel for this trip length. "
        "Do not invent exact travel times, ticket fares or hotel rates. Each recommendation must be a real, recognisable city, town or destination "
        "and include a concise reason and best-for description. Return only JSON."
    )
    try:
        text, _ = await GeminiAdapter().generate(
            system_instruction="You are Caravan's destination discovery engine. Recommend realistic destinations, not generic attractions. Be conservative about distance and cost claims. Never claim a live fare, hotel price or current opening status.",
            user_text=user_text,
            response_schema=_recommendation_schema(),
            temperature=0.35,
            max_output_tokens=3500,
        )
        model_payload = parse_json_response(text)
    except GeminiProviderError as error:
        raise HTTPException(status_code=error.http_status, detail={"code": error.code, "message": error.message}) from error

    rows = model_payload.get("recommendations")
    if not isinstance(rows, list):
        raise HTTPException(status_code=502, detail={"code": "recommendations_invalid", "message": "The destination engine returned an incomplete result. Please try again."})

    async def verify(row: Any) -> dict[str, Any] | None:
        if not isinstance(row, dict):
            return None
        name = " ".join(str(row.get("name", "")).split())[:120]
        region = " ".join(str(row.get("region", "")).split())[:120]
        if len(name) < 2:
            return None
        query = f"{name}, {region}" if region else name
        try:
            results = await provider.autocomplete(query=query, language_code="en", session_token=str(uuid.uuid4()))
        except DestinationProviderError:
            return None
        if not results:
            return None
        match = results[0]
        return {
            "place_id": match["place_id"],
            "name": match["main_text"],
            "address": match.get("secondary_text") or match.get("text"),
            "why": " ".join(str(row.get("why", "")).split())[:500],
            "best_for": " ".join(str(row.get("best_for", "")).split())[:120],
            "google_maps_attribution": "Google Maps",
        }

    verified = await asyncio.gather(*(verify(row) for row in rows[:5]))
    recommendations = [item for item in verified if item is not None]
    unique: dict[str, dict[str, Any]] = {item["place_id"]: item for item in recommendations}
    if not unique:
        raise HTTPException(status_code=502, detail={"code": "recommendations_unverified", "message": "Caravan could not verify the suggested destinations with Google Maps. Try a broader starting point or search for a destination directly."})

    # Show the traveller how far each idea is from the starting point before
    # asking them to commit to one. When Routes is not configured, return an
    # honest Google Maps link instead of made-up distance/time values.
    route_semaphore = asyncio.Semaphore(4)
    async def attach_route(item: dict[str, Any]) -> dict[str, Any]:
        route = await _limited_safe_route(
            route_semaphore,
            origin.get("formatted_address") or origin["display_name"],
            f"{item['name']}, {item['address']}" if item.get("address") else item["name"],
            payload.travel_mode,
        )
        return {**item, "arrival_route": route}

    routed_recommendations = await asyncio.gather(*(attach_route(item) for item in unique.values()))
    return {
        "origin": {"name": origin["display_name"], "address": origin.get("formatted_address"), "coordinates": origin["coordinates"]},
        "recommendations": routed_recommendations,
        "trip_days": duration,
        "notice": "AI-ranked ideas verified as selectable Google Maps places. Suitability and affordability are planning guidance, not live fare or accommodation quotes.",
        "provider": "Google Places + Gemini",
    }


@router.post("/generate", status_code=status.HTTP_200_OK)
async def generate_smart_plan(
    payload: PlannerGenerateRequest,
    provider: GooglePlacesAdapter = Depends(_places_provider),
    _rate_limit: None = Depends(limit_ai_requests),
) -> dict[str, Any]:
    """Build a place-grounded itinerary, compute the main routes and estimate the overall trip budget."""
    if not settings.gemini_api_key:
        raise HTTPException(status_code=503, detail={"code": "gemini_not_configured", "message": "Smart itinerary generation needs GEMINI_API_KEY in the root .env file."})

    try:
        destination_raw = await provider.resolve(place_id=payload.destination_place_id, language_code="en", session_token=None)
        destination = normalise_place_details(destination_raw, requested_place_id=payload.destination_place_id, requested_language="en")
    except DestinationProviderError as error:
        _raise_places(error)
    coordinates = destination.get("coordinates")
    if not coordinates:
        raise HTTPException(status_code=422, detail={"code": "destination_coordinates_missing", "message": "Caravan could not locate the selected destination. Choose a city or town result with a mapped location."})

    type_groups = [SIGHT_TYPES, FOOD_TYPES]
    extra = []
    for interest in payload.interests:
        extra.extend(EXTRA_TYPES.get(interest, []))
    if extra:
        type_groups.append(list(dict.fromkeys(extra)))

    async def search_group(types: list[str]) -> list[dict[str, Any]]:
        raw_places = await provider.search_nearby(
            latitude=coordinates["latitude"],
            longitude=coordinates["longitude"],
            included_types=types,
            radius_m=10000,
            max_results=20,
            language_code="en",
            rank_preference="POPULARITY",
        )
        return [
            place for raw in raw_places
            if (place := normalise_nearby_place(raw, center_lat=coordinates["latitude"], center_lng=coordinates["longitude"])) is not None
        ]

    try:
        place_groups = await asyncio.gather(*(search_group(types) for types in type_groups))
    except DestinationProviderError as error:
        _raise_places(error)

    candidates_by_id: dict[str, dict[str, Any]] = {}
    for group in place_groups:
        for place in group:
            candidates_by_id[place["place_id"]] = place
    candidates = list(candidates_by_id.values())
    if len(candidates) < 3:
        raise HTTPException(status_code=404, detail={"code": "not_enough_local_places", "message": "Google Maps returned too few nearby visitor places to build a reliable itinerary for this destination. Try a larger city or a nearby town centre."})

    days = _days_between(payload.start_date, payload.end_date)
    interests = ", ".join(INTEREST_LABELS[item] for item in payload.interests) if payload.interests else "a balanced mix of local highlights"
    candidate_brief = [
        {
            "place_id": item["place_id"],
            "name": item["display_name"],
            "address": item.get("formatted_address"),
            "types": item.get("types", []),
            "primary_type": item.get("primary_type"),
            "distance_from_destination_centre_m": item.get("distance_m"),
        }
        for item in candidates
    ]
    user_text = (
        f"Create a practical {days}-day itinerary for {destination['display_name']} ({destination.get('formatted_address') or ''}). "
        f"Dates: {payload.start_date} to {payload.end_date}; travellers: {payload.traveller_count}; pace: {payload.pace}; "
        f"interests: {interests}; preferred local/long-distance mode: {payload.travel_mode}; "
        f"total target budget: {payload.budget_total or 'not specified'} {payload.budget_currency}; "
        f"extra preferences: {payload.extra_preferences or 'none'}.\n\n"
        "IMPORTANT: You may ONLY select places from the supplied Google Maps candidate list. Copy each selected place_id exactly. "
        "Never invent a venue, attraction or place_id. Use 2 to 4 distinct verified places per day, preferably grouped geographically and without repeating a place. "
        "Arrange a sensible chronological day: start around 09:00, include meal time by selecting a real food place where appropriate, "
        "leave breathing room, and avoid criss-crossing the destination. Keep the descriptions specific to the candidate's type and location. "
        "Do not state opening hours, live availability, exact ticket prices or transport times.\n\n"
        "Also estimate the overall trip spend in the requested currency. Provide per-person low, typical and high totals for the entire trip, "
        "and a breakdown for intercity travel, accommodation, food, local transport, activities and other. Use plausible destination-level planning ranges, "
        "shared accommodation where appropriate, and the supplied traveller count as context. Do not pretend these are live quotes or guaranteed prices. "
        "Keep low <= typical <= high for every number. Include concise assumptions.\n\n"
        f"Google Maps candidate places (the only valid stop catalogue): {json.dumps(candidate_brief, ensure_ascii=False)}"
    )
    try:
        text, model_version = await GeminiAdapter().generate(
            system_instruction=(
                "You are Caravan's practical tourist planner. Build day plans that respect geography, realistic pacing and the traveller's interests. "
                "You are not a booking engine. Never invent places, exact route durations, current prices, availability or opening hours. "
                "Every itinerary stop must be selected from the provided Google Maps candidates. Return only valid JSON matching the schema."
            ),
            user_text=user_text,
            response_schema=_plan_schema(),
            temperature=0.25,
            max_output_tokens=8192,
        )
        model_payload = parse_json_response(text)
    except GeminiProviderError as error:
        raise HTTPException(status_code=error.http_status, detail={"code": error.code, "message": error.message}) from error

    raw_days = model_payload.get("days")
    if not isinstance(raw_days, list) or len(raw_days) != days:
        raise HTTPException(status_code=502, detail={"code": "itinerary_invalid", "message": "The planner did not return a complete day-by-day itinerary. Please try generating it again."})

    candidate_lookup = {item["place_id"]: item for item in candidates}
    used_ids: set[str] = set()
    clean_days: list[dict[str, Any]] = []
    for day_number, raw_day in enumerate(raw_days, start=1):
        if not isinstance(raw_day, dict) or raw_day.get("day_number") != day_number:
            raise HTTPException(status_code=502, detail={"code": "itinerary_invalid", "message": "The planner returned an invalid day sequence. Please try again."})
        raw_stops = raw_day.get("stops")
        if not isinstance(raw_stops, list):
            raise HTTPException(status_code=502, detail={"code": "itinerary_invalid", "message": "One of the planned days is missing its stops."})
        stops: list[dict[str, Any]] = []
        for raw_stop in raw_stops[:4]:
            if not isinstance(raw_stop, dict):
                continue
            place_id = str(raw_stop.get("place_id", ""))
            place = candidate_lookup.get(place_id)
            if not place or place_id in used_ids:
                continue
            try:
                start_time = time.fromisoformat(str(raw_stop.get("start_time", "09:00"))[:5])
            except ValueError:
                start_time = time(9, 0)
            try:
                duration_minutes = max(30, min(240, int(raw_stop.get("duration_minutes", 75))))
            except (TypeError, ValueError):
                duration_minutes = 75
            category = str(raw_stop.get("category", "activity"))
            if category not in {"sightseeing", "food", "culture", "nature", "shopping", "activity"}:
                category = "activity"
            stops.append({
                **place,
                "start_time": start_time.strftime("%H:%M"),
                "duration_minutes": duration_minutes,
                "category": category,
                "description": " ".join(str(raw_stop.get("description", "")).split())[:500],
                "verification_required": True,
            })
            used_ids.add(place_id)
        # Do not pass a one-stop stub off as a complete sightseeing day.
        # Sorting protects the timeline if the model returns stops out of order.
        stops.sort(key=lambda stop: stop["start_time"])
        if len(stops) < 2:
            raise HTTPException(status_code=502, detail={"code": "itinerary_invalid", "message": f"Caravan could not verify enough distinct places for day {day_number}. Please try again or choose a larger destination."})
        clean_days.append({
            "day_number": day_number,
            "date": (payload.start_date + timedelta(days=day_number - 1)).isoformat(),
            "title": " ".join(str(raw_day.get("title", f"Day {day_number}")).split())[:100],
            "summary": " ".join(str(raw_day.get("summary", "")).split())[:450],
            "stops": stops,
        })

    budget = _clean_budget(
        model_payload.get("budget_estimate"),
        payload.budget_currency,
        payload.traveller_count,
        float(payload.budget_total) if payload.budget_total is not None else None,
    )

    # Route estimates are computed for every successive pair within each day.
    # If Routes is unavailable, the itinerary remains usable with honest Maps links.
    route_tasks: list[tuple[int, int, str, str]] = []
    for day_index, day in enumerate(clean_days):
        for stop_index in range(len(day["stops"]) - 1):
            first = day["stops"][stop_index]
            second = day["stops"][stop_index + 1]
            first_label = first.get("formatted_address") or first["display_name"]
            second_label = second.get("formatted_address") or second["display_name"]
            route_tasks.append((day_index, stop_index, first_label, second_label))

    route_semaphore = asyncio.Semaphore(4)
    route_results = await asyncio.gather(*(
        _limited_safe_route(route_semaphore, origin, destination, payload.travel_mode)
        for _, _, origin, destination in route_tasks
    )) if route_tasks else []
    for (day_index, stop_index, _, _), route in zip(route_tasks, route_results):
        clean_days[day_index]["stops"][stop_index]["route_to_next"] = route
    for day in clean_days:
        if day["stops"]:
            day["stops"][-1]["route_to_next"] = None

    arrival_destination = destination.get("formatted_address") or destination["display_name"]
    arrival_route = await _limited_safe_route(route_semaphore, payload.origin, arrival_destination, payload.travel_mode)
    return {
        "destination": {
            "place_id": destination["place_id"],
            "name": destination["display_name"],
            "address": destination.get("formatted_address"),
            "coordinates": destination["coordinates"],
            "google_maps_url": destination.get("google_maps_uri"),
            "attribution": "Google Maps",
        },
        "trip": {
            "origin": payload.origin,
            "start_date": payload.start_date.isoformat(),
            "end_date": payload.end_date.isoformat(),
            "days": days,
            "traveller_count": payload.traveller_count,
            "pace": payload.pace,
            "interests": payload.interests,
            "travel_mode": payload.travel_mode,
            "budget_target": str(payload.budget_total) if payload.budget_total is not None else None,
        },
        "arrival_route": arrival_route,
        "days": clean_days,
        "budget_estimate": budget,
        "sources": ["Google Places", "Google Routes" if any(result.get("status") == "computed" for result in route_results) or arrival_route.get("status") == "computed" else "Google Maps directions links", "Gemini"],
        "notice": "Stops are selected from live Google Maps place results. AI summaries and budget ranges are planning guidance; verify current opening hours, ticket prices and availability before travelling.",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "model_version": model_version,
    }
