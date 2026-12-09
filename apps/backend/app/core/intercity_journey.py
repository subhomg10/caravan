from __future__ import annotations

import asyncio
from urllib.parse import urlencode

from app.core.config import settings
from app.providers.google_places import DestinationProviderError, GooglePlacesAdapter, _haversine_metres, extract_address_context, normalise_nearby_place
from app.providers.google_routes import RoutesProviderError, compute_route
from app.schemas.planner import IntercityMode


def _distance(origin: dict, destination: dict) -> int:
    first, last = origin["coordinates"], destination["coordinates"]
    return _haversine_metres(first["latitude"], first["longitude"], last["latitude"], last["longitude"])


def _maps_link(origin: str, destination: str, mode: str) -> str:
    return "https://www.google.com/maps/dir/?" + urlencode({
        "api": 1, "origin": origin, "destination": destination, "travelmode": mode,
    })


async def _nearest_hubs(provider: GooglePlacesAdapter, origin: dict, destination: dict, hub_types: list[str]) -> tuple[dict | None, dict | None]:
    def verified_hub(row: dict, center: dict) -> dict | None:
        hub = normalise_nearby_place(row, center_lat=center["latitude"], center_lng=center["longitude"])
        if not hub or not hub["coordinates"]:
            return None
        # A travel agency or helipad may carry airport as a secondary tag.
        primary = hub["primary_type"]
        return hub if (primary in hub_types if primary else set(hub["types"]).intersection(hub_types)) else None

    async def nearest(place: dict) -> dict | None:
        center = place["coordinates"]
        flight = "airport" in hub_types
        country_only = "country" in place.get("place_types", [])
        if flight and country_only:
            return await airport_in_area(place, country_only=True, center=center)
        rows = await provider.search_nearby(
            latitude=center["latitude"], longitude=center["longitude"], included_types=hub_types,
            radius_m=50_000, max_results=12 if flight else 6, language_code="en", rank_preference="DISTANCE",
        )
        candidates = [hub for row in rows if (hub := verified_hub(row, center)) is not None]
        hub = min(candidates, key=lambda row: row["distance_m"], default=None)
        return await airport_in_area(place, country_only=False, center=center) if hub is None and flight else hub

    async def airport_in_area(place: dict, *, country_only: bool, center: dict) -> dict | None:
        country = place.get("country_code")
        if not country:
            return None
        area = place.get("formatted_address") or place["display_name"]
        airports = []
        for row in await provider.search_airports(area, country):
            components = row.get("addressComponents")
            context = extract_address_context(components if isinstance(components, list) else [])
            if context["country_code"] != country:
                continue
            airport = verified_hub(row, center)
            if airport and (country_only or airport["distance_m"] <= 200_000):
                airports.append(airport)
        if country_only:
            # Text Search ranks airports by relevance for the named country.
            return next((item for item in airports if "international_airport" in item["types"]), airports[0] if airports else None)
        return min(airports, key=lambda row: row["distance_m"], default=None)

    first, last = await asyncio.gather(nearest(origin), nearest(destination))
    return first, last


async def estimate_intercity_journey(
    provider: GooglePlacesAdapter, origin: dict, destination: dict, mode: IntercityMode,
) -> dict:
    origin_address = origin.get("formatted_address") or origin["display_name"]
    destination_address = destination.get("formatted_address") or destination["display_name"]
    result = {
        "mode": mode, "origin": origin["display_name"], "destination": destination["display_name"],
        "status": "unavailable", "distance_meters": None, "duration_seconds": None,
        "total_duration_seconds": None, "google_maps_url": None, "encoded_polyline": None,
        "origin_hub": None, "destination_hub": None, "check_in_seconds": None, "transfer_seconds": None,
    }
    if mode != "flight":
        result["google_maps_url"] = _maps_link(origin_address, destination_address, "driving" if mode == "road" else "transit")
    if not origin.get("coordinates") or not destination.get("coordinates"):
        return {**result, "reason_code": "journey_coordinates_missing",
                "message": "Select a mapped city or town at both ends to calculate the journey."}
    if mode != "flight":
        try:
            route = await (
                compute_route(origin_address, destination_address, "drive") if mode == "road"
                else compute_route(origin_address, destination_address, "transit", rail_only=True)
            )
            distance, duration = route.get("distance_meters"), route.get("duration_seconds")
            if type(duration) is not int or duration < 0 or type(distance) is not int or distance < 0:
                raise RoutesProviderError("routes_invalid_response", "Google Routes returned incomplete journey metrics.")
            return {
                **result, **{key: route[key] for key in ("origin_hub", "destination_hub", "encoded_polyline") if key in route},
                "status": "computed", "provider": "google_routes", "distance_meters": distance,
                "duration_seconds": duration, "total_duration_seconds": duration,
                "message": (
                    "Google Maps road route. Driving time uses typical road speeds without live traffic."
                    if mode == "road" else
                    "Google Maps railway segments. Journey time includes walks and transfers. Check services for your travel dates."
                ),
            }
        except RoutesProviderError as error:
            if mode == "road":
                return {**result, "reason_code": error.code, "message": error.message}

    origin_country, destination_country = origin.get("country_code"), destination.get("country_code")
    domestic = bool(origin_country) and origin_country == destination_country
    if mode == "train" and (not domestic or _distance(origin, destination) > settings.rail_estimate_max_km * 1000):
        return {**result, "reason_code": "rail_route_unverified",
                "message": "Caravan could not verify a railway connection or produce a reasonable estimate. Check railway coverage or choose another mode."}
    hub_types = ["train_station"] if mode == "train" else ["airport", "international_airport"]
    try:
        first, last = await _nearest_hubs(provider, origin, destination, hub_types)
    except DestinationProviderError as error:
        return {**result, "reason_code": error.code, "message": error.message}
    if first is None or last is None or first["place_id"] == last["place_id"]:
        hubs = "train stations" if mode == "train" else "airports"
        return {**result, "reason_code": "journey_hubs_missing",
                "message": f"Caravan could not find distinct nearby {hubs}. Try a nearby city or another travel mode."}
    distance = _distance(first, last)
    if distance == 0:
        return {**result, "reason_code": "journey_hubs_missing", "message": "Caravan could not verify two distinct transport hubs."}
    result.update(status="estimated", provider="google_places", origin_hub=first["display_name"], destination_hub=last["display_name"])
    if mode == "train":
        distance = round(distance * settings.rail_estimate_distance_factor)
        duration = round(distance * 3.6 / settings.rail_estimate_speed_kmh)
        return {
            **result, "distance_meters": distance, "duration_seconds": duration, "total_duration_seconds": duration,
            "message": (
                f"Estimate from Google Maps station locations using {settings.rail_estimate_distance_factor:g} times the straight-line "
                f"distance at {settings.rail_estimate_speed_kmh} km/h. Rail service, connections and transfers need verification."
            ),
        }

    airborne = round(distance * 3.6 / settings.flight_estimate_speed_kmh) + settings.flight_climb_and_descent_minutes * 60
    check_in = (settings.flight_domestic_check_in_minutes if domestic else settings.flight_international_check_in_minutes) * 60
    transfers = settings.flight_airport_transfer_minutes * 120
    return {
        **result, "distance_meters": distance, "duration_seconds": airborne, "check_in_seconds": check_in,
        "transfer_seconds": transfers, "total_duration_seconds": airborne + check_in + transfers,
        "destination_airport_coordinates": last["coordinates"],
        "message": (
            f"Straight-line distance between Google Maps airports. Airborne time uses {settings.flight_estimate_speed_kmh} km/h "
            f"plus {settings.flight_climb_and_descent_minutes} minutes for climb and descent. Verify flight service and connections."
        ),
    }
