"""Google Places API (New) adapter for global destination resolution.

Only the provider's place ID is suitable for indefinite storage. This adapter
returns provider content for the active request and does not cache or persist it.
"""

from __future__ import annotations

import logging
import math
from datetime import datetime, timezone
from typing import Any
from urllib.parse import quote, urlsplit

import httpx

logger = logging.getLogger(__name__)

PLACES_API_BASE = "https://places.googleapis.com/v1"
AUTOCOMPLETE_FIELD_MASK = ",".join(
    [
        "suggestions.placePrediction.placeId",
        "suggestions.placePrediction.text.text",
        "suggestions.placePrediction.structuredFormat.mainText.text",
        "suggestions.placePrediction.structuredFormat.secondaryText.text",
        "suggestions.placePrediction.types",
    ]
)
# The `timeZone` field is a Place Details Pro field. It is requested because
# destination-local time is a first-class Caravan requirement.
PLACE_DETAILS_FIELD_MASK = ",".join(
    [
        "id",
        "displayName",
        "formattedAddress",
        "location",
        "addressComponents",
        "types",
        "timeZone",
        "googleMapsUri",
    ]
)

# Nearby Search requests the compact result-card fields used by the local
# lodging and food catalogue. Opening hours and phone details remain detail-only.
NEARBY_SEARCH_FIELD_MASK = ",".join(
    [
        "places.id",
        "places.displayName",
        "places.formattedAddress",
        "places.location",
        "places.types",
        "places.primaryType",
        "places.googleMapsUri",
        "places.rating",
        "places.userRatingCount",
        "places.priceLevel",
        "places.websiteUri",
    ]
)
PLACE_GUIDE_DETAILS_FIELD_MASK = ",".join(
    [
        "id",
        "displayName",
        "formattedAddress",
        "location",
        "types",
        "primaryType",
        "rating",
        "userRatingCount",
        "priceLevel",
        "currentOpeningHours",
        "websiteUri",
        "nationalPhoneNumber",
        "googleMapsUri",
    ]
)


class DestinationProviderError(RuntimeError):
    """Safe, user-presentable failure returned by a destination provider."""

    def __init__(self, code: str, message: str, http_status: int = 503) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.http_status = http_status


class GooglePlacesAdapter:
    """Thin, replaceable adapter around Places API (New)."""

    name = "google_places"

    def __init__(
        self,
        api_key: str | list[str],
        *,
        timeout_seconds: float = 8.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        raw_keys = api_key if isinstance(api_key, list) else [api_key]
        self._api_keys = list(dict.fromkeys(key.strip() for key in raw_keys if key and key.strip()))
        if not self._api_keys:
            raise ValueError("At least one Google Places API key is required")
        self._timeout_seconds = timeout_seconds
        self._transport = transport

    def _headers(self, field_mask: str | None = None, api_key: str | None = None) -> dict[str, str]:
        headers = {
            "Content-Type": "application/json",
            "X-Goog-Api-Key": api_key or self._api_keys[0],
        }
        if field_mask:
            headers["X-Goog-FieldMask"] = field_mask
        return headers

    async def _request(
        self,
        method: str,
        url: str,
        *,
        field_mask: str,
        params: dict[str, str] | None = None,
        json_body: dict[str, Any] | None = None,
    ) -> httpx.Response:
        """Try the configured keys in order on auth/quota failures only.

        Invalid user input and not-found responses are returned immediately;
        key rotation is reserved for failures a different credential may fix.
        """
        async with httpx.AsyncClient(
            timeout=self._timeout_seconds,
            transport=self._transport,
        ) as client:
            response: httpx.Response | None = None
            for index, key in enumerate(self._api_keys):
                response = await client.request(
                    method,
                    url,
                    headers=self._headers(field_mask, key),
                    params=params,
                    json=json_body,
                )
                if response.status_code not in {401, 403, 429} or index == len(self._api_keys) - 1:
                    return response
                logger.warning(
                    "Google Places key candidate rejected; trying fallback: status=%s candidate=%s/%s",
                    response.status_code,
                    index + 1,
                    len(self._api_keys),
                )
            assert response is not None
            return response

    async def _raise_for_provider_response(self, response: httpx.Response) -> None:
        if response.is_success:
            return

        provider_status = response.status_code
        provider_code: str | None = None
        try:
            payload = response.json()
            error = payload.get("error", {}) if isinstance(payload, dict) else {}
            provider_code = error.get("status") or error.get("code")
        except ValueError:
            payload = None

        # Do not forward Google's raw message or response: provider payloads may
        # contain implementation detail and must never leak credentials.
        logger.warning(
            "Google Places request failed: http_status=%s provider_code=%s",
            provider_status,
            provider_code,
        )

        if provider_status == 404:
            raise DestinationProviderError(
                "destination_not_found",
                "Google Maps could not find details for that selection. Search again and choose another result.",
                404,
            )
        if provider_status == 400:
            raise DestinationProviderError(
                "destination_request_invalid",
                "The destination request was not accepted. Please search again.",
                422,
            )
        if provider_status in (401, 403):
            raise DestinationProviderError(
                "destination_provider_configuration_error",
                "Google Maps rejected the server request. Check the Places API (New), billing, and server-key restrictions in Google Cloud Console.",
                503,
            )
        if provider_status == 429:
            raise DestinationProviderError(
                "destination_provider_quota_exceeded",
                "Destination search has reached a provider rate or quota limit. Please try again later.",
                503,
            )
        if provider_status >= 500:
            raise DestinationProviderError(
                "destination_provider_unavailable",
                "Google Maps is temporarily unavailable. Please try again shortly.",
                503,
            )
        raise DestinationProviderError(
            "destination_provider_error",
            "Destination search could not be completed. Please try again.",
            502,
        )

    async def autocomplete(
        self,
        *,
        query: str,
        language_code: str,
        session_token: str,
    ) -> list[dict[str, Any]]:
        body = {
            "input": query,
            "languageCode": language_code,
            "sessionToken": session_token,
            "includeQueryPredictions": False,
        }
        try:
            response = await self._request(
                "POST",
                f"{PLACES_API_BASE}/places:autocomplete",
                field_mask=AUTOCOMPLETE_FIELD_MASK,
                json_body=body,
            )
        except httpx.TimeoutException as exc:
            raise DestinationProviderError(
                "destination_provider_timeout",
                "Destination search took too long. Please try again.",
                504,
            ) from exc
        except httpx.RequestError as exc:
            raise DestinationProviderError(
                "destination_provider_unavailable",
                "We could not reach the destination search provider. Check your connection and try again.",
                503,
            ) from exc

        await self._raise_for_provider_response(response)
        try:
            payload = response.json()
        except ValueError as exc:
            raise DestinationProviderError(
                "destination_provider_invalid_response",
                "The destination provider returned an unreadable response.",
                502,
            ) from exc

        suggestions = payload.get("suggestions", []) if isinstance(payload, dict) else []
        results: list[dict[str, Any]] = []
        for suggestion in suggestions:
            prediction = suggestion.get("placePrediction") if isinstance(suggestion, dict) else None
            if not isinstance(prediction, dict):
                continue

            place_id = prediction.get("placeId")
            text_value = prediction.get("text", {})
            structured = prediction.get("structuredFormat")
            if not isinstance(structured, dict):
                structured = {}
            main_text_payload = structured.get("mainText")
            secondary_text_payload = structured.get("secondaryText")
            main_text = (main_text_payload.get("text") if isinstance(main_text_payload, dict) else None)
            secondary_text = (secondary_text_payload.get("text") if isinstance(secondary_text_payload, dict) else None)
            full_text = text_value.get("text") if isinstance(text_value, dict) else None
            if not place_id or not (main_text or full_text):
                continue

            results.append(
                {
                    "place_id": str(place_id),
                    "text": str(full_text or main_text),
                    "main_text": str(main_text or full_text),
                    "secondary_text": str(secondary_text or ""),
                    "types": prediction.get("types", []) if isinstance(prediction.get("types"), list) else [],
                }
            )
        return results

    async def resolve(
        self,
        *,
        place_id: str,
        language_code: str,
        session_token: str | None,
    ) -> dict[str, Any]:
        safe_place_id = quote(place_id, safe="")
        params = {"languageCode": language_code}
        if session_token:
            params["sessionToken"] = session_token
        try:
            response = await self._request(
                "GET",
                f"{PLACES_API_BASE}/places/{safe_place_id}",
                field_mask=PLACE_DETAILS_FIELD_MASK,
                params=params,
            )
        except httpx.TimeoutException as exc:
            raise DestinationProviderError(
                "destination_provider_timeout",
                "Loading this destination took too long. Please try again.",
                504,
            ) from exc
        except httpx.RequestError as exc:
            raise DestinationProviderError(
                "destination_provider_unavailable",
                "We could not reach the destination details provider. Check your connection and try again.",
                503,
            ) from exc

        await self._raise_for_provider_response(response)
        try:
            payload = response.json()
        except ValueError as exc:
            raise DestinationProviderError(
                "destination_provider_invalid_response",
                "The destination provider returned an unreadable response.",
                502,
            ) from exc
        if not isinstance(payload, dict) or not payload.get("id"):
            raise DestinationProviderError(
                "destination_provider_invalid_response",
                "The destination provider did not return a valid destination record.",
                502,
            )
        return payload



    async def search_nearby(
        self,
        *,
        latitude: float,
        longitude: float,
        included_types: list[str],
        radius_m: int,
        max_results: int,
        language_code: str,
        rank_preference: str,
    ) -> list[dict[str, Any]]:
        body: dict[str, Any] = {
            "maxResultCount": max_results,
            "locationRestriction": {
                "circle": {
                    "center": {"latitude": latitude, "longitude": longitude},
                    "radius": float(radius_m),
                }
            },
            "languageCode": language_code,
            "rankPreference": rank_preference,
        }
        if included_types:
            body["includedTypes"] = included_types

        return await self._search_places("searchNearby", body, NEARBY_SEARCH_FIELD_MASK)

    async def search_airports(self, area: str, country_code: str) -> list[dict[str, Any]]:
        return await self._search_places("searchText", {
            "textQuery": f"International airports near {area}",
            "includedType": "airport",
            "strictTypeFiltering": True,
            "regionCode": "uk" if country_code == "GB" else country_code.lower(),
            "languageCode": "en",
            "pageSize": 8,
        }, f"{NEARBY_SEARCH_FIELD_MASK},places.addressComponents")

    async def _search_places(self, operation: str, body: dict[str, Any], field_mask: str) -> list[dict[str, Any]]:
        try:
            response = await self._request(
                "POST",
                f"{PLACES_API_BASE}/places:{operation}",
                field_mask=field_mask,
                json_body=body,
            )
        except httpx.TimeoutException as exc:
            raise DestinationProviderError(
                "place_search_timeout",
                "Finding nearby places took too long. Please try again.",
                504,
            ) from exc
        except httpx.RequestError as exc:
            raise DestinationProviderError(
                "place_provider_unavailable",
                "We could not reach the local-place provider. Check your connection and try again.",
                503,
            ) from exc

        await self._raise_for_provider_response(response)
        try:
            payload = response.json()
        except ValueError as exc:
            raise DestinationProviderError(
                "place_provider_invalid_response",
                "The local-place provider returned an unreadable response.",
                502,
            ) from exc
        if not isinstance(payload, dict):
            raise DestinationProviderError(
                "place_provider_invalid_response",
                "The local-place provider returned an invalid response.",
                502,
            )
        places = payload.get("places", [])
        if not isinstance(places, list):
            raise DestinationProviderError(
                "place_provider_invalid_response",
                "The local-place provider returned an invalid place list.",
                502,
            )
        return [place for place in places if isinstance(place, dict)]

    async def get_place_details(self, *, place_id: str, language_code: str) -> dict[str, Any]:
        safe_place_id = quote(place_id, safe="")
        try:
            response = await self._request(
                "GET",
                f"{PLACES_API_BASE}/places/{safe_place_id}",
                field_mask=PLACE_GUIDE_DETAILS_FIELD_MASK,
                params={"languageCode": language_code},
            )
        except httpx.TimeoutException as exc:
            raise DestinationProviderError(
                "place_details_timeout",
                "Loading this place took too long. Please try again.",
                504,
            ) from exc
        except httpx.RequestError as exc:
            raise DestinationProviderError(
                "place_provider_unavailable",
                "We could not reach the place details provider. Check your connection and try again.",
                503,
            ) from exc

        await self._raise_for_provider_response(response)
        try:
            payload = response.json()
        except ValueError as exc:
            raise DestinationProviderError(
                "place_provider_invalid_response",
                "The place details provider returned an unreadable response.",
                502,
            ) from exc
        if not isinstance(payload, dict) or not payload.get("id"):
            raise DestinationProviderError(
                "place_provider_invalid_response",
                "The place details provider did not return a valid place record.",
                502,
            )
        return payload



def _safe_http_url(value: Any) -> str | None:
    """Only expose provider URLs that use a normal web scheme."""
    if not isinstance(value, str) or not value.strip():
        return None
    candidate = value.strip()
    try:
        parsed = urlsplit(candidate)
    except ValueError:
        return None
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
        return None
    return candidate


def extract_address_context(components: list[dict[str, Any]]) -> dict[str, Any]:
    """Extract common administrative components without assuming one address format."""
    by_type: dict[str, dict[str, Any]] = {}
    administrative: list[tuple[int, str]] = []
    geographic_identifiers: dict[str, set[str]] = {"country": set(), "administrative_area_level_1": set()}
    for component in components:
        if not isinstance(component, dict):
            continue
        types = component.get("types", [])
        if not isinstance(types, list):
            continue
        for component_type in types:
            kind = str(component_type)
            by_type[kind] = component
            if kind in geographic_identifiers:
                identity = component.get("shortText") or component.get("longText")
                if identity:
                    geographic_identifiers[kind].add(" ".join(str(identity).casefold().split()))
            if kind.startswith("administrative_area_level_"):
                try:
                    rank = int(str(component_type).rsplit("_", 1)[1])
                except ValueError:
                    rank = 99
                label = component.get("longText") or component.get("shortText")
                if label:
                    administrative.append((rank, str(label)))

    for kind, identities in geographic_identifiers.items():
        if len(identities) > 1:
            by_type.pop(kind, None)

    def component_text(kind: str, short: bool = False) -> str | None:
        item = by_type.get(kind)
        if not item:
            return None
        key = "shortText" if short else "longText"
        value = item.get(key) or item.get("longText") or item.get("shortText")
        return str(value) if value else None

    locality = (
        component_text("locality")
        or component_text("postal_town")
        or component_text("sublocality_level_1")
    )
    country = component_text("country")
    country_component = by_type.get("country", {})
    country_code = country_component.get("shortText") if isinstance(country_component, dict) else None
    region = component_text("administrative_area_level_1")
    region_code = by_type.get("administrative_area_level_1", {}).get("shortText")
    admin_hierarchy = [label for _, label in sorted(set(administrative), key=lambda entry: entry[0])]

    return {
        "locality": locality,
        "region": region,
        "region_code": str(region_code).strip().upper() if region_code else None,
        "country": country,
        "country_code": str(country_code).strip().upper() if country_code else None,
        "administrative_hierarchy": admin_hierarchy,
    }


def normalise_place_details(
    payload: dict[str, Any],
    *,
    requested_place_id: str,
    requested_language: str,
) -> dict[str, Any]:
    location = payload.get("location") if isinstance(payload.get("location"), dict) else {}

    def valid_coordinate(value: Any, *, minimum: float, maximum: float) -> float | None:
        try:
            number = float(value)
        except (TypeError, ValueError, OverflowError):
            return None
        if not math.isfinite(number) or not minimum <= number <= maximum:
            return None
        return number

    lat = valid_coordinate(location.get("latitude"), minimum=-90, maximum=90)
    lng = valid_coordinate(location.get("longitude"), minimum=-180, maximum=180)
    coordinates = (
        {"latitude": lat, "longitude": lng}
        if lat is not None and lng is not None
        else None
    )

    display_name = payload.get("displayName") if isinstance(payload.get("displayName"), dict) else {}
    timezone_payload = payload.get("timeZone") if isinstance(payload.get("timeZone"), dict) else {}
    components = payload.get("addressComponents") if isinstance(payload.get("addressComponents"), list) else []
    address_context = extract_address_context(components)
    retrieved_at = datetime.now(timezone.utc).isoformat()
    place_id = str(payload.get("id") or requested_place_id)
    timezone_id = timezone_payload.get("id") or timezone_payload.get("timeZoneId")

    return {
        "place_id": place_id,
        "display_name": display_name.get("text") or payload.get("formattedAddress") or "Selected destination",
        "formatted_address": payload.get("formattedAddress"),
        "coordinates": coordinates,
        **address_context,
        "timezone": str(timezone_id) if timezone_id else None,
        "timezone_version": timezone_payload.get("version"),
        "language_hint": display_name.get("languageCode") or requested_language,
        "place_types": payload.get("types", []) if isinstance(payload.get("types"), list) else [],
        "google_maps_uri": _safe_http_url(payload.get("googleMapsUri")),
        "source": "Google Maps",
        "provider": "google_places",
        "retrieved_at": retrieved_at,
    }


def _extract_display_text(value: Any) -> str | None:
    if isinstance(value, dict):
        text_value = value.get("text")
        return str(text_value) if text_value else None
    return str(value) if isinstance(value, str) and value else None


def _valid_rating(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) and 0 <= number <= 5 else None


def _valid_rating_count(value: Any) -> int | None:
    try:
        number = int(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if number >= 0 else None


def normalise_nearby_place(payload: dict[str, Any], *, center_lat: float, center_lng: float) -> dict[str, Any] | None:
    """Normalise a Google Place record and compute approximate straight-line distance."""
    place_id = payload.get("id")
    if not place_id:
        return None

    display_name = _extract_display_text(payload.get("displayName"))
    if not display_name:
        return None

    location = payload.get("location") if isinstance(payload.get("location"), dict) else {}
    latitude = location.get("latitude")
    longitude = location.get("longitude")
    coordinates: dict[str, float] | None = None
    distance_m: int | None = None
    try:
        lat = float(latitude)
        lng = float(longitude)
        if math.isfinite(lat) and math.isfinite(lng) and -90 <= lat <= 90 and -180 <= lng <= 180:
            coordinates = {"latitude": lat, "longitude": lng}
            distance_m = _haversine_metres(center_lat, center_lng, lat, lng)
    except (TypeError, ValueError, OverflowError):
        pass

    types = payload.get("types") if isinstance(payload.get("types"), list) else []
    primary_type = payload.get("primaryType")
    return {
        "place_id": str(place_id),
        "display_name": display_name,
        "formatted_address": payload.get("formattedAddress"),
        "coordinates": coordinates,
        "primary_type": str(primary_type) if primary_type else None,
        "types": [str(item) for item in types if isinstance(item, str)],
        "google_maps_uri": _safe_http_url(payload.get("googleMapsUri")),
        "distance_m": distance_m,
        "rating": _valid_rating(payload.get("rating")),
        "user_rating_count": _valid_rating_count(payload.get("userRatingCount")),
        "price_level": str(payload.get("priceLevel")) if payload.get("priceLevel") else None,
        "website_uri": _safe_http_url(payload.get("websiteUri")),
    }


def _haversine_metres(lat1: float, lng1: float, lat2: float, lng2: float) -> int:
    """Great-circle distance; intentionally not presented as a walking/driving route."""
    from math import asin, cos, radians, sin, sqrt

    radius = 6_371_000.0
    phi1, phi2 = radians(lat1), radians(lat2)
    delta_phi = radians(lat2 - lat1)
    delta_lambda = radians(lng2 - lng1)
    value = sin(delta_phi / 2) ** 2 + cos(phi1) * cos(phi2) * sin(delta_lambda / 2) ** 2
    return round(2 * radius * asin(min(1.0, sqrt(value))))


def normalise_place_guide_details(payload: dict[str, Any], *, requested_place_id: str) -> dict[str, Any]:
    display_name = _extract_display_text(payload.get("displayName")) or payload.get("formattedAddress") or "Selected place"
    location = payload.get("location") if isinstance(payload.get("location"), dict) else {}
    coordinates: dict[str, float] | None = None
    try:
        lat = float(location.get("latitude"))
        lng = float(location.get("longitude"))
        if math.isfinite(lat) and math.isfinite(lng) and -90 <= lat <= 90 and -180 <= lng <= 180:
            coordinates = {"latitude": lat, "longitude": lng}
    except (TypeError, ValueError, OverflowError):
        pass

    opening_hours_payload = payload.get("currentOpeningHours")
    opening_hours: dict[str, Any] | None = None
    if isinstance(opening_hours_payload, dict):
        descriptions = opening_hours_payload.get("weekdayDescriptions")
        opening_hours = {
            "open_now": opening_hours_payload.get("openNow") if isinstance(opening_hours_payload.get("openNow"), bool) else None,
            "weekday_descriptions": [str(line) for line in descriptions if isinstance(line, str)] if isinstance(descriptions, list) else [],
        }

    rating: float | None = None
    try:
        candidate_rating = float(payload.get("rating"))
        if math.isfinite(candidate_rating) and 0 <= candidate_rating <= 5:
            rating = candidate_rating
    except (TypeError, ValueError, OverflowError):
        pass

    rating_count: int | None = None
    try:
        candidate_count = int(payload.get("userRatingCount"))
        if candidate_count >= 0:
            rating_count = candidate_count
    except (TypeError, ValueError, OverflowError):
        pass

    types = payload.get("types") if isinstance(payload.get("types"), list) else []
    return {
        "place_id": str(payload.get("id") or requested_place_id),
        "display_name": str(display_name),
        "formatted_address": payload.get("formattedAddress"),
        "coordinates": coordinates,
        "primary_type": payload.get("primaryType"),
        "types": [str(item) for item in types if isinstance(item, str)],
        "rating": rating,
        "user_rating_count": rating_count,
        "price_level": payload.get("priceLevel"),
        "opening_hours": opening_hours,
        "website_uri": _safe_http_url(payload.get("websiteUri")),
        "phone_number": payload.get("nationalPhoneNumber"),
        "google_maps_uri": _safe_http_url(payload.get("googleMapsUri")),
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
    }
