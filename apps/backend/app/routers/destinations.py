from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query

from app.core.config import settings
from app.core.rate_limit import limit_destination_search
from app.providers.google_places import DestinationProviderError, GooglePlacesAdapter, normalise_place_details
from app.schemas.destinations import (
    CapabilityStatus,
    DestinationAutocompleteResponse,
    DestinationCapabilities,
    DestinationContext,
    DestinationResolveRequest,
)

router = APIRouter(prefix="/destinations", tags=["global destination search"])


def get_destination_provider() -> GooglePlacesAdapter | None:
    """Return the live adapter only when a server-side key is configured."""
    if not settings.google_maps_server_key_pool:
        return None
    return GooglePlacesAdapter(settings.google_maps_server_key_pool)


def require_destination_provider(
    provider: GooglePlacesAdapter | None = Depends(get_destination_provider),
) -> GooglePlacesAdapter:
    if provider is None:
        raise HTTPException(
            status_code=503,
            detail={
                "code": "destination_provider_not_configured",
                "message": "Global destination search is not configured yet. Add GOOGLE_MAPS_SERVER_KEY to the root .env file and enable Places API (New) in Google Cloud Console.",
            },
        )
    return provider


def raise_provider_http_error(error: DestinationProviderError) -> None:
    raise HTTPException(
        status_code=error.http_status,
        detail={"code": error.code, "message": error.message},
    ) from error


@router.get("/autocomplete", response_model=DestinationAutocompleteResponse)
async def autocomplete_destinations(
    query: str = Query(min_length=2, max_length=200, description="City, town, region, country, landmark, address, airport or station."),
    language_code: str = Query(default="en", min_length=2, max_length=35, pattern=r"^[A-Za-z]{2,3}(?:-[A-Za-z0-9]{2,8})*$"),
    session_token: str = Query(min_length=1, max_length=36, pattern=r"^[A-Za-z0-9_-]+$"),
    provider: GooglePlacesAdapter = Depends(require_destination_provider),
    _rate_limit: None = Depends(limit_destination_search),
) -> DestinationAutocompleteResponse:
    clean_query = query.strip()
    if len(clean_query) < 2:
        raise HTTPException(status_code=422, detail={"code": "query_too_short", "message": "Enter at least two characters."})

    try:
        suggestions = await provider.autocomplete(
            query=clean_query,
            language_code=language_code,
            session_token=session_token,
        )
    except DestinationProviderError as error:
        raise_provider_http_error(error)

    return DestinationAutocompleteResponse(
        status="results" if suggestions else "no_results",
        query=clean_query,
        provider="google_places",
        retrieved_at=datetime.now(timezone.utc).isoformat(),
        suggestions=suggestions,
    )


@router.post("/resolve", response_model=DestinationContext)
async def resolve_destination(
    request: DestinationResolveRequest,
    provider: GooglePlacesAdapter = Depends(require_destination_provider),
    _rate_limit: None = Depends(limit_destination_search),
) -> DestinationContext:
    try:
        provider_payload = await provider.resolve(
            place_id=request.place_id,
            language_code=request.language_code,
            session_token=request.session_token,
        )
    except DestinationProviderError as error:
        raise_provider_http_error(error)

    resolved = normalise_place_details(
        provider_payload,
        requested_place_id=request.place_id,
        requested_language=request.language_code,
    )
    coordinates_available = resolved["coordinates"] is not None
    timezone_available = resolved["timezone"] is not None

    # Only capabilities actually implemented or observed by this phase are
    # labelled available. The later feature slices are not inferred from a
    # successful destination lookup.
    capabilities = DestinationCapabilities(
        destination_resolution=CapabilityStatus(status="available", source="Google Places API (New)"),
        coordinates=CapabilityStatus(
            status="available" if coordinates_available else "unavailable",
            source="Google Places API (New)" if coordinates_available else None,
            note=None if coordinates_available else "The selected result did not include coordinates.",
        ),
        local_time_zone=CapabilityStatus(
            status="available" if timezone_available else "unavailable",
            source="Google Places API (New)" if timezone_available else None,
            note=None if timezone_available else "The provider did not return a time-zone identifier for this result.",
        ),
        place_discovery=CapabilityStatus(
            status="available" if coordinates_available else "unavailable",
            source="Google Places Nearby Search (New)" if coordinates_available else None,
            note=None if coordinates_available else "This destination did not return coordinates, so nearby discovery cannot be centered reliably.",
        ),
        routing=CapabilityStatus(status="not_implemented", note="Route coverage is evaluated in Phase 6."),
        public_transit=CapabilityStatus(status="not_checked", note="Local transit feeds are not evaluated in Phase 2."),
        weather=CapabilityStatus(status="not_implemented", note="Weather integration is part of Phase 9."),
        events=CapabilityStatus(status="not_implemented", note="Event discovery is part of Phase 9."),
    )

    return DestinationContext(
        **resolved,
        capabilities=capabilities,
        coverage_note=(
            "A successful destination result confirms that Google Maps resolved this selection. "
            "Nearby place discovery can be queried when coordinates are returned, but provider coverage varies. "
            "This does not establish public-transport, routing, weather or event coverage."
        ),
    )
