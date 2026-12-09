from __future__ import annotations

import asyncio
import json
import uuid
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal, DecimalException, ROUND_CEILING
from typing import Any
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, HTTPException, status

from app.core.config import settings
from app.core.intercity_journey import estimate_intercity_journey
from app.core.itinerary_schedule import schedule_start
from app.core.planning_budget import CENT, MINIMUM_INR, Cost, budget_conflict, classify_journey
from app.core.rate_limit import limit_ai_requests, limit_destination_search
from app.core.smart_plan_costs import PlanCosts
from app.providers.frankfurter import CurrencyProviderError, convert_currency
from app.providers.gemini import GeminiAdapter, GeminiProviderError, parse_json_response
from app.providers.google_places import (
    DestinationProviderError,
    GooglePlacesAdapter,
    _haversine_metres,
    normalise_nearby_place,
    normalise_place_details,
)
from app.providers.google_routes import RoutesProviderError, compute_route
from app.schemas.planner import DestinationRecommendationRequest, JourneyBudgetRequest, JourneyRequest, PlannerGenerateRequest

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
        },
        "required": ["days"],
    }


def _raise_places(error: DestinationProviderError) -> None:
    raise HTTPException(status_code=error.http_status, detail={"code": error.code, "message": error.message}) from error


async def _resolve_place(provider: GooglePlacesAdapter, place_id: str) -> dict:
    try:
        raw = await provider.resolve(place_id=place_id, language_code="en", session_token=None)
    except DestinationProviderError as error:
        _raise_places(error)
    return normalise_place_details(raw, requested_place_id=place_id, requested_language="en")


async def _journey_budget(payload: JourneyBudgetRequest, provider: GooglePlacesAdapter) -> tuple[dict, dict, dict, Decimal]:
    origin, destination = await asyncio.gather(
        _resolve_place(provider, payload.origin_place_id),
        _resolve_place(provider, payload.destination_place_id),
    )
    try:
        classification = classify_journey(origin, destination)
    except ValueError as error:
        raise HTTPException(422, detail={"code": "journey_geography_unresolved", "message": str(error)}) from error

    inr_minimum = MINIMUM_INR[classification]
    currency = payload.budget_currency
    rate = Decimal(1)
    fx_note = None
    if currency != "INR":
        if payload.assumed_inr_rate is not None:
            rate = payload.assumed_inr_rate
            fx_note = f"Traveller-supplied conversion assumption: 1 INR = {rate} {currency}."
        else:
            try:
                conversion = await convert_currency(Decimal(inr_minimum), "INR", currency)
                rate = Decimal(conversion["rate"])
                if not rate.is_finite() or rate <= 0:
                    raise ValueError("Invalid reference exchange rate.")
                fx_note = f"Frankfurter reference rate ({conversion['rate_date']}): 1 INR = {rate} {currency}."
            except (CurrencyProviderError, DecimalException, KeyError, TypeError, ValueError) as error:
                raise HTTPException(422, detail={
                    "code": "journey_budget_fx_unavailable",
                    "message": f"Caravan could not verify the INR to {currency} rate. Enter an explicit conversion rate or use INR.",
                }) from error
    minimum = (inr_minimum * rate).quantize(CENT, rounding=ROUND_CEILING)
    return origin, destination, {
        "journey": classification, "minimum": str(minimum), "minimum_inr": inr_minimum,
        "currency": currency, "fx_note": fx_note,
    }, rate


@router.post("/budget-minimum")
async def journey_budget_minimum(
    payload: JourneyBudgetRequest,
    provider: GooglePlacesAdapter = Depends(_places_provider),
    _rate_limit: None = Depends(limit_destination_search),
) -> dict:
    _, _, minimum, _ = await _journey_budget(payload, provider)
    return minimum


@router.post("/journey")
async def intercity_journey(
    payload: JourneyRequest,
    provider: GooglePlacesAdapter = Depends(_places_provider),
    _rate_limit: None = Depends(limit_destination_search),
) -> dict:
    origin, destination = await asyncio.gather(
        _resolve_place(provider, payload.origin_place_id),
        _resolve_place(provider, payload.destination_place_id),
    )
    return await estimate_intercity_journey(provider, origin, destination, payload.intercity_mode)


def _drop_unaffordable_stops(days: list[dict], costs: PlanCosts, required: set[str]) -> list[dict]:
    known = costs.fixed
    optional = []
    for day in days:
        anchors = [stop for stop in day["stops"] if costs.food_stop(stop) or stop["place_id"] in required]
        for stop in day["stops"]:
            quote = costs.stop_cost(stop)
            if stop["place_id"] in required or costs.food_stop(stop):
                if quote is not None:
                    known += quote
                continue
            local_anchors = [anchor["coordinates"] for anchor in anchors if anchor.get("coordinates")]
            coordinates = stop.get("coordinates")
            proximity = min(
                (_haversine_metres(coordinates["latitude"], coordinates["longitude"], anchor["latitude"], anchor["longitude"])
                 for anchor in local_anchors),
                default=stop.get("distance_m") or 0,
            ) if coordinates else float("inf")
            optional.append((quote, proximity, stop))

    if known.high > costs.limit.available:
        raise HTTPException(422, detail=budget_conflict(
            costs.limit, known.high, costs.request.budget_currency, "Required expenses and selected meal stops exceed the spending limit."
        ))
    excluded = {}
    for quote, _, stop in sorted(
        optional, key=lambda row: (row[0] is None, row[0].high if row[0] is not None else 0, row[1])
    ):
        if quote is None and all(amount is not None for amount in costs.baseline.values()):
            excluded[stop["place_id"]] = (stop, "Cost unavailable")
        elif quote is not None and known.high + quote.high > costs.limit.available:
            excluded[stop["place_id"]] = (stop, "Budget")
        elif quote is not None:
            known += quote

    for day in days:
        if any(stop["place_id"] in excluded for stop in day["stops"]):
            day["stops"] = [stop for stop in day["stops"] if stop["place_id"] not in excluded]
            day["title"] = f"Day {day['day_number']} in {costs.request.destination_label}"[:100]
            day["summary"] = "Optional stops were limited by the available budget and cost estimates."
    return [
        {"place_id": place_id, "name": stop["display_name"], "reason": reason}
        for place_id, (stop, reason) in excluded.items()
    ]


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
        f"Intercity travel mode: {payload.intercity_mode or 'unspecified'}. Prioritise reachable places in the same country or nearby region; "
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
        if payload.intercity_mode in {"train", "flight"}:
            return {**item, "arrival_route": {
                "status": "pending_selection", "mode": payload.intercity_mode,
                "distance_meters": None, "duration_seconds": None, "google_maps_url": None,
            }}
        route = await _limited_safe_route(
            route_semaphore,
            origin.get("formatted_address") or origin["display_name"],
            f"{item['name']}, {item['address']}" if item.get("address") else item["name"],
            "drive",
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
    required = set(payload.must_visit_place_ids)
    excluded = set(payload.excluded_place_ids)
    if required & excluded:
        raise HTTPException(422, detail={"code": "conflicting_place_choices", "message": "A must-visit stop cannot also be excluded."})
    origin, destination, minimum, rate = await _journey_budget(payload, provider)
    if payload.budget_total < Decimal(minimum["minimum"]):
        raise HTTPException(422, detail={
            "code": "budget_below_minimum", **minimum,
            "message": f"Your minimum budget for this journey is {minimum['currency']} {Decimal(minimum['minimum']):,.2f}.",
        })
    coordinates = destination.get("coordinates")
    if not coordinates:
        raise HTTPException(status_code=422, detail={"code": "destination_coordinates_missing", "message": "Caravan could not locate the selected destination. Choose a city or town result with a mapped location."})

    days = _days_between(payload.start_date, payload.end_date)
    arrival_route = await estimate_intercity_journey(provider, origin, destination, payload.intercity_mode)
    costs = PlanCosts(payload, days, rate=rate, distance_m=arrival_route["distance_meters"],
                      destination_country=destination["country_code"], international=minimum["journey"] == "international")
    route_semaphore = asyncio.Semaphore(4)
    if costs.fixed.high > costs.limit.available:
        conflict = budget_conflict(
            costs.limit, costs.fixed.high, payload.budget_currency, "Baseline travel, stay and daily expenses exceed the spending limit."
        )
        chosen_quote = payload.costs.intercity_by_mode.get(payload.intercity_mode)
        if chosen_quote:
            affordable_modes = [
                mode for mode, quote in payload.costs.intercity_by_mode.items()
                if mode != payload.intercity_mode and costs.fixed.high - chosen_quote.high + quote.high <= costs.limit.available
            ]
            if affordable_modes:
                conflict["message"] += f" Your current quotes leave room in the baseline budget if you select {' or '.join(affordable_modes)}. Check availability for that mode."
        raise HTTPException(422, detail=conflict)
    if not settings.gemini_api_key:
        raise HTTPException(status_code=503, detail={"code": "gemini_not_configured", "message": "Smart itinerary generation needs GEMINI_API_KEY in the root .env file."})
    travel_seconds = arrival_route["total_duration_seconds"]
    if arrival_route.get("reason_code") == "routes_not_found" and payload.intercity_mode == "road":
        raise HTTPException(422, detail={
            "code": "intercity_route_unavailable", "journey": arrival_route,
            "message": "Google Maps found no road route for these locations. Check the endpoints or choose train or flight.",
        })
    if travel_seconds is not None and travel_seconds >= days * 86400:
        raise HTTPException(422, detail={
            "code": "intercity_duration_infeasible", "journey": arrival_route,
            "message": "The outbound journey estimate fills the selected trip dates. Allow more time or choose a faster available mode.",
        })
    journey_context = (
        f"Estimated outbound door-to-door journey: about {round(travel_seconds / 3600, 1)} hours. "
        if travel_seconds is not None else "Intercity duration is unresolved. "
    )
    if arrival_route["destination_hub"]:
        journey_context += f"Candidate destination hub: {arrival_route['destination_hub']}. "
    country_airport = arrival_route.get("destination_airport_coordinates") if "country" in destination.get("place_types", []) else None
    if country_airport:
        coordinates = country_airport
        journey_context += "A country was selected. Focus sightseeing in the area served by that arrival airport. "
    journey_context += (
        "The first date is the leaving date and the last date is the return date. "
        "Keep sightseeing flexible on both travel days, especially for a long trip or a hub transfer. "
        "Retain all required stops and do not invent departure or arrival times. "
    )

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
            radius_m=30_000 if country_airport else 10_000,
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
    requested_exclusions = [
        {"place_id": place_id, "name": candidates_by_id[place_id]["display_name"], "reason": "Excluded in your trip brief"}
        for place_id in payload.excluded_place_ids if place_id in candidates_by_id
    ]
    for place_id in excluded:
        candidates_by_id.pop(place_id, None)

    async def verify_required(place_id: str) -> dict[str, Any] | None:
        async with route_semaphore:
            try:
                raw = await provider.resolve(place_id=place_id, language_code="en", session_token=None)
            except DestinationProviderError as error:
                if error.http_status == 404:
                    return None
                _raise_places(error)
        place = normalise_nearby_place(raw, center_lat=coordinates["latitude"], center_lng=coordinates["longitude"])
        if place and place["place_id"] == place_id and place["distance_m"] is not None and place["distance_m"] <= 50_000:
            return place
        return None

    if required - candidates_by_id.keys():
        verified = await asyncio.gather(*(verify_required(place_id) for place_id in sorted(required - candidates_by_id.keys())))
        candidates_by_id.update({place["place_id"]: place for place in verified if place is not None})
    if required - candidates_by_id.keys():
        raise HTTPException(422, detail={
            "code": "must_visit_unresolved",
            "message": "Caravan could not verify every required stop within 50 km of the destination. Review the places or change the destination.",
            "unresolved_place_ids": sorted(required - candidates_by_id.keys()),
        })
    required_cost = sum(
        (costs.stop_cost(candidates_by_id[place_id]) or Cost() for place_id in required), Cost()
    )
    committed = costs.fixed + required_cost
    if committed.high > costs.limit.available:
        raise HTTPException(422, detail=budget_conflict(
            costs.limit, committed.high, payload.budget_currency, "Required stops and baseline expenses exceed the spending limit."
        ))
    if not candidates_by_id:
        raise HTTPException(status_code=404, detail={"code": "not_enough_local_places", "message": "Google Maps returned too few nearby visitor places to build a reliable itinerary for this destination. Try a larger city or a nearby town centre."})

    candidates = []
    exclusions = requested_exclusions
    for place_id, place in candidates_by_id.items():
        quote = costs.stop_cost(place)
        if place_id not in required and quote is not None and committed.high + quote.high > costs.limit.available:
            exclusions.append({"place_id": place_id, "name": place["display_name"], "reason": "Budget"})
        else:
            candidates.append(place)
    if not candidates:
        raise HTTPException(422, detail={
            "code": "budget_infeasible",
            "message": "No verified stop fits after estimated baseline expenses and the emergency reserve. Review the estimates or reduce baseline costs.",
            "currency": payload.budget_currency,
            "planned_spend_limit": float(costs.limit.available),
        })

    interests = ", ".join(INTEREST_LABELS[item] for item in payload.interests) if payload.interests else "a balanced mix of local highlights"
    candidate_brief = [
        {
            "place_id": item["place_id"],
            "name": item["display_name"],
            "address": item.get("formatted_address"),
            "types": item.get("types", []),
            "primary_type": item.get("primary_type"),
            "distance_from_destination_centre_m": item.get("distance_m"),
            "price_level": item.get("price_level"),
            "required": item["place_id"] in required,
            "known_group_upper_activity_cost": float(quote.high) if (quote := costs.stop_cost(item)) is not None else None,
        }
        for item in candidates
    ]
    user_text = (
        f"Create a practical {days}-day itinerary for {destination['display_name']} ({destination.get('formatted_address') or ''}). "
        f"Dates: {payload.start_date} to {payload.end_date}; travellers: {payload.traveller_count}; pace: {payload.pace}; "
        f"interests: {interests}; intercity mode: {payload.intercity_mode}; local mode: {payload.travel_mode}; "
        f"{journey_context}"
        f"remaining limit after reserve, known baseline and required stops: {costs.limit.available - committed.high} {payload.budget_currency}; "
        f"extra preferences: {payload.extra_preferences or 'none'}.\n\n"
        "IMPORTANT: You may ONLY select places from the supplied Google Maps candidate list. Copy each selected place_id exactly. "
        "Never invent a venue, attraction or place_id. Include every required stop. Aim for 2 to 4 distinct verified candidates per day, grouped geographically and without repeating a place. "
        "Leave a day open when there are too few eligible stops. Favor affordable dining tiers among venues that meet dietary requirements. "
        "Prefer inexpensive candidates consistent with the traveller's preferences and prioritize activities whose provided upper costs together fit the remaining limit. "
        "Arrange a sensible chronological day: start around 09:00, include meal time by selecting a real food place where appropriate, "
        "leave breathing room, and avoid criss-crossing the destination. Keep the descriptions specific to the candidate's type and location. "
        "Do not state opening hours, live availability, ticket prices, financial totals or transport times.\n\n"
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
        # Sparse days are allowed when affordability limits the candidate pool.
        stops.sort(key=lambda stop: stop["start_time"])
        if not stops and raw_stops:
            raise HTTPException(status_code=502, detail={"code": "itinerary_invalid", "message": f"Caravan could not verify the places returned for day {day_number}. Please try again."})
        clean_days.append({
            "day_number": day_number,
            "date": (payload.start_date + timedelta(days=day_number - 1)).isoformat(),
            "title": " ".join(str(raw_day.get("title", f"Day {day_number}")).split())[:100],
            "summary": " ".join(str(raw_day.get("summary", "")).split())[:450],
            "stops": stops,
        })

    if required - used_ids:
        raise HTTPException(422, detail={
            "code": "must_visit_unscheduled",
            "message": "Caravan could not schedule all required stops. Your required stops have been preserved in the request.",
            "unresolved_place_ids": sorted(required - used_ids),
        })
    exclusions.extend(_drop_unaffordable_stops(clean_days, costs, required))
    if not any(day["stops"] for day in clean_days):
        raise HTTPException(422, detail={
            "code": "budget_itinerary_unresolved",
            "message": "Caravan could not schedule a verified stop with the available cost estimates. Confirm activity prices or review the trip budget and preferences.",
        })
    budget = costs.report(clean_days, minimum["fx_note"])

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

    route_results = await asyncio.gather(*(
        _limited_safe_route(route_semaphore, origin, destination, payload.travel_mode)
        for _, _, origin, destination in route_tasks
    )) if route_tasks else []
    for (day_index, stop_index, _, _), route in zip(route_tasks, route_results):
        clean_days[day_index]["stops"][stop_index]["route_to_next"] = route
    for day in clean_days:
        if day["stops"]:
            day["stops"][-1]["route_to_next"] = None
        earliest = 0
        for stop in day["stops"]:
            try:
                start, end = schedule_start(time.fromisoformat(stop["start_time"]), earliest, stop["duration_minutes"])
            except ValueError as error:
                raise HTTPException(422, detail={
                    "code": "itinerary_schedule_infeasible",
                    "message": f"Day {day['day_number']} cannot fit the scheduled visits and known travel times. Try a lighter pace or allow another day.",
                }) from error
            stop["start_time"] = start.strftime("%H:%M")
            route = stop["route_to_next"]
            travel_seconds = route.get("duration_seconds") if route and route["status"] == "computed" else None
            earliest = end + (travel_seconds if type(travel_seconds) is int and travel_seconds > 0 else 0)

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
            "origin": origin["display_name"],
            "origin_place_id": payload.origin_place_id,
            "start_date": payload.start_date.isoformat(),
            "end_date": payload.end_date.isoformat(),
            "days": days,
            "traveller_count": payload.traveller_count,
            "pace": payload.pace,
            "interests": payload.interests,
            "travel_mode": payload.travel_mode,
            "intercity_mode": payload.intercity_mode,
            "budget_target": str(payload.budget_total),
        },
        "arrival_route": arrival_route,
        "days": clean_days,
        "budget_estimate": budget,
        "exclusions": exclusions,
        "sources": ["Google Places", "Google Routes" if any(result.get("status") == "computed" for result in route_results) or arrival_route.get("status") == "computed" else "Google Maps directions links", "Gemini"],
        "notice": (
            (f"Sightseeing is planned around {arrival_route['destination_hub']}. Choose a destination city to change the area. " if country_airport else "")
            + "Stops come from Google Maps. Verify opening hours, pricing and availability before travelling."
        ),
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "model_version": model_version,
    }
