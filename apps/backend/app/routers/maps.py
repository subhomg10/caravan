from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Path
from sqlalchemy import select
from sqlalchemy.orm import Session
from urllib.parse import urlencode

from app.core.dependencies import get_current_user
from app.core.rate_limit import limit_destination_search
from app.db.session import get_db
from app.models import Trip, TripDestination, TripMember, User
from app.providers.google_routes import RoutesProviderError, compute_route
from app.schemas.itinerary import RouteRequest

router = APIRouter(prefix="/trips", tags=["maps and routing"])


def _get_trip(db: Session, trip_id: str, user: User) -> Trip:
    trip = db.get(Trip, trip_id)
    if trip is None:
        raise HTTPException(status_code=404, detail="Trip not found.")
    member = db.scalar(select(TripMember.id).where(TripMember.trip_id == trip.id, TripMember.user_id == user.id))
    if trip.owner_id != user.id and member is None:
        raise HTTPException(status_code=404, detail="Trip not found.")
    return trip


@router.post("/{trip_id}/route")
async def trip_route(
    payload: RouteRequest,
    trip_id: str = Path(min_length=36, max_length=36),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    _rate_limit: None = Depends(limit_destination_search),
):
    trip = _get_trip(db, trip_id, user)
    try:
        route = await compute_route(payload.origin, payload.destination, payload.mode)
    except RoutesProviderError as error:
        if error.code == "routes_not_configured":
            maps_mode = {"drive": "driving", "walk": "walking", "bicycle": "bicycling", "transit": "transit"}[payload.mode]
            query = urlencode({"api": 1, "origin": payload.origin, "destination": payload.destination, "travelmode": maps_mode})
            return {
                "status": "external_map_only", "trip_id": trip.id, "mode": payload.mode,
                "google_maps_url": f"https://www.google.com/maps/dir/?{query}",
                "message": error.message,
                "route_metrics_available": False,
            }
        raise HTTPException(status_code=error.http_status, detail={"code": error.code, "message": error.message}) from error
    return {"status": "computed", "trip_id": trip.id, **route}
