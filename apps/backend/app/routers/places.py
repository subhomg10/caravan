from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query

from app.core.config import settings
from app.core.rate_limit import limit_destination_search
from app.providers.google_places import (
    DestinationProviderError,
    GooglePlacesAdapter,
    normalise_nearby_place,
    normalise_place_guide_details,
)
from app.providers.place_catalog import CATEGORY_BY_ID, public_categories
from app.schemas.places import (
    NearbyPlacesResponse,
    PlaceCategoryList,
    PlaceDetails,
)

router = APIRouter(prefix="/places", tags=["local place discovery"])


def get_places_provider() -> GooglePlacesAdapter | None:
    if not settings.google_maps_server_key_pool:
        return None
    return GooglePlacesAdapter(settings.google_maps_server_key_pool)


def require_places_provider(
    provider: GooglePlacesAdapter | None = Depends(get_places_provider),
) -> GooglePlacesAdapter:
    if provider is None:
        raise HTTPException(
            status_code=503,
            detail={
                "code": "place_provider_not_configured",
                "message": "Local place discovery is not configured yet. Add GOOGLE_MAPS_SERVER_KEY to the root .env file and enable Places API (New) in Google Cloud Console.",
            },
        )
    return provider


def raise_provider_http_error(error: DestinationProviderError) -> None:
    raise HTTPException(
        status_code=error.http_status,
        detail={"code": error.code, "message": error.message},
    ) from error


@router.get("/categories", response_model=PlaceCategoryList)
def list_place_categories() -> PlaceCategoryList:
    """Return Caravan's fixed, transparent discovery categories."""
    return PlaceCategoryList(categories=public_categories())


@router.get("/nearby", response_model=NearbyPlacesResponse)
async def search_nearby_places(
    latitude: float = Query(ge=-90, le=90),
    longitude: float = Query(ge=-180, le=180),
    category: str = Query(min_length=3, max_length=32, pattern=r"^[a-z_]+$"),
    radius_m: int = Query(default=3000, ge=500, le=10000),
    max_results: int = Query(default=20, ge=1, le=20),
    language_code: str = Query(default="en", min_length=2, max_length=35, pattern=r"^[A-Za-z]{2,3}(?:-[A-Za-z0-9]{2,8})*$"),
    rank_preference: Literal["POPULARITY", "DISTANCE"] = Query(default="POPULARITY"),
    provider: GooglePlacesAdapter = Depends(require_places_provider),
    _rate_limit: None = Depends(limit_destination_search),
) -> NearbyPlacesResponse:
    category_config = CATEGORY_BY_ID.get(category)
    if category_config is None:
        raise HTTPException(
            status_code=422,
            detail={"code": "unknown_place_category", "message": "Choose one of Caravan's supported place categories."},
        )

    try:
        raw_places = await provider.search_nearby(
            latitude=latitude,
            longitude=longitude,
            included_types=list(category_config["google_types"]),
            radius_m=radius_m,
            max_results=max_results,
            language_code=language_code,
            rank_preference=rank_preference,
        )
    except DestinationProviderError as error:
        raise_provider_http_error(error)

    results = [
        normalised
        for raw in raw_places
        if (normalised := normalise_nearby_place(raw, center_lat=latitude, center_lng=longitude)) is not None
    ]
    if rank_preference == "DISTANCE":
        results.sort(key=lambda item: item["distance_m"] if item["distance_m"] is not None else float("inf"))

    return NearbyPlacesResponse(
        status="results" if results else "no_results",
        category=category,
        center={"latitude": latitude, "longitude": longitude},
        radius_m=radius_m,
        rank_preference=rank_preference,
        provider="google_places",
        retrieved_at=datetime.now(timezone.utc).isoformat(),
        results=results,
        coverage_note=(
            "Results are provider-supplied places within the requested search area. "
            "Shown distances are approximate straight-line distances, not walking, driving or transit routes. "
            "A place may be missing because of provider coverage, category classification or the result limit."
        ),
    )


@router.get("/{place_id}", response_model=PlaceDetails)
async def get_place_details(
    place_id: str = Path(min_length=1, max_length=512),
    language_code: str = Query(default="en", min_length=2, max_length=35, pattern=r"^[A-Za-z]{2,3}(?:-[A-Za-z0-9]{2,8})*$"),
    provider: GooglePlacesAdapter = Depends(require_places_provider),
    _rate_limit: None = Depends(limit_destination_search),
) -> PlaceDetails:
    try:
        payload = await provider.get_place_details(place_id=place_id, language_code=language_code)
    except DestinationProviderError as error:
        raise_provider_http_error(error)

    details = normalise_place_guide_details(payload, requested_place_id=place_id)
    return PlaceDetails(
        **details,
        provider="google_places",
        coverage_note=(
            "Details are the fields currently returned by Google Places. Ratings, review counts, opening hours, "
            "phone numbers and websites are shown only when supplied; their absence does not mean a place is closed or unavailable."
        ),
    )
