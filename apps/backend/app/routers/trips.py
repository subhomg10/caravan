from __future__ import annotations

from datetime import date
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Path, status
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.dependencies import get_current_user
from app.db.session import get_db
from app.models import Trip, TripDestination, TripMember, TripRevision, User
from app.schemas.trips import TripCreate, TripListResponse, TripResponse, TripUpdate

router = APIRouter(prefix="/trips", tags=["trips"])


def _destination_for(db: Session, trip_id: str) -> TripDestination | None:
    return db.scalar(
        select(TripDestination)
        .where(TripDestination.trip_id == trip_id)
        .order_by(TripDestination.sort_order.asc())
        .limit(1)
    )


def _to_response(db: Session, trip: Trip) -> TripResponse:
    preferences: dict[str, Any] = trip.preferences if isinstance(trip.preferences, dict) else {}
    destination = _destination_for(db, trip.id)
    traveller_count = preferences.get("traveller_count", 1)
    interests = preferences.get("interests", [])
    notes = preferences.get("notes")
    return TripResponse(
        id=trip.id,
        title=trip.title,
        destination=destination.label if destination else "Destination not set",
        status=trip.status,
        start_date=trip.start_date,
        end_date=trip.end_date,
        traveller_count=traveller_count if isinstance(traveller_count, int) and 1 <= traveller_count <= 20 else 1,
        pace=trip.pace,
        interests=interests if isinstance(interests, list) else [],
        budget_total=trip.budget_total,
        budget_currency=trip.budget_currency,
        notes=notes if isinstance(notes, str) else None,
        revision=trip.revision,
        created_at=trip.created_at,
        updated_at=trip.updated_at,
    )


def _get_accessible_trip(db: Session, trip_id: str, user: User) -> Trip:
    trip = db.get(Trip, trip_id)
    if trip is None:
        raise HTTPException(status_code=404, detail="Trip not found.")
    if trip.owner_id == user.id:
        return trip
    membership = db.scalar(
        select(TripMember.id).where(TripMember.trip_id == trip.id, TripMember.user_id == user.id)
    )
    if membership is None:
        # Do not disclose whether another user's trip exists.
        raise HTTPException(status_code=404, detail="Trip not found.")
    return trip


def _validate_date_pair(start_date: date | None, end_date: date | None) -> None:
    if (start_date is None) != (end_date is None):
        raise HTTPException(status_code=422, detail="Provide both trip dates, or clear both dates.")
    if start_date and end_date and end_date < start_date:
        raise HTTPException(status_code=422, detail="Trip end date must be on or after the start date.")


@router.post("", response_model=TripResponse, status_code=status.HTTP_201_CREATED)
def create_trip(
    payload: TripCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> TripResponse:
    destination = payload.destination
    title = payload.title or f"A trip to {destination}"[:160]
    preferences = {
        "traveller_count": payload.traveller_count,
        "interests": payload.interests,
        "notes": payload.notes,
    }
    trip = Trip(
        owner_id=user.id,
        title=title,
        status="draft",
        start_date=payload.start_date,
        end_date=payload.end_date,
        budget_total=payload.budget_total,
        budget_currency=payload.budget_currency,
        pace=payload.pace,
        preferences=preferences,
        revision=1,
    )
    db.add(trip)
    db.flush()
    # The destination is explicitly traveller-entered. No Google-sourced names,
    # coordinates, place records or provider payloads are copied into trip storage.
    db.add(
        TripDestination(
            trip_id=trip.id,
            sort_order=0,
            label=destination,
            provider=None,
            provider_place_id=None,
            source_metadata={"source": "traveller_input"},
        )
    )
    db.add(TripMember(trip_id=trip.id, user_id=user.id, role="owner"))
    db.add(
        TripRevision(
            trip_id=trip.id,
            revision_number=1,
            actor_user_id=user.id,
            change_type="created",
            change_payload={"fields": ["title", "destination", "dates", "travellers", "pace", "interests", "budget", "notes"]},
        )
    )
    db.commit()
    db.refresh(trip)
    return _to_response(db, trip)


@router.get("", response_model=TripListResponse)
def list_trips(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> TripListResponse:
    statement = (
        select(Trip)
        .outerjoin(TripMember, TripMember.trip_id == Trip.id)
        .where(or_(Trip.owner_id == user.id, TripMember.user_id == user.id))
        .distinct()
        .order_by(Trip.updated_at.desc(), Trip.created_at.desc())
    )
    trips = list(db.scalars(statement).all())
    return TripListResponse(trips=[_to_response(db, trip) for trip in trips], total=len(trips))


@router.get("/{trip_id}", response_model=TripResponse)
def get_trip(
    trip_id: str = Path(min_length=36, max_length=36),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> TripResponse:
    trip = _get_accessible_trip(db, trip_id, user)
    return _to_response(db, trip)


@router.patch("/{trip_id}", response_model=TripResponse)
def update_trip(
    payload: TripUpdate,
    trip_id: str = Path(min_length=36, max_length=36),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> TripResponse:
    trip = _get_accessible_trip(db, trip_id, user)
    if trip.owner_id != user.id:
        raise HTTPException(status_code=403, detail="Only the trip owner can edit this trip in the current build.")

    changes = payload.model_dump(exclude_unset=True)
    if not changes:
        return _to_response(db, trip)

    next_start = changes.get("start_date", trip.start_date)
    next_end = changes.get("end_date", trip.end_date)
    _validate_date_pair(next_start, next_end)

    if "title" in changes:
        if changes["title"] is None or len(changes["title"]) < 2:
            raise HTTPException(status_code=422, detail="Trip title must contain at least two characters.")
        trip.title = changes["title"]
    if "start_date" in changes:
        trip.start_date = changes["start_date"]
    if "end_date" in changes:
        trip.end_date = changes["end_date"]
    if "pace" in changes:
        if changes["pace"] is None:
            raise HTTPException(status_code=422, detail="Trip pace cannot be cleared.")
        trip.pace = changes["pace"]
    if "budget_total" in changes:
        trip.budget_total = changes["budget_total"]
    if "budget_currency" in changes:
        if changes["budget_currency"] is None:
            raise HTTPException(status_code=422, detail="Budget currency cannot be cleared.")
        trip.budget_currency = changes["budget_currency"]

    preferences: dict[str, Any] = dict(trip.preferences or {})
    for key in ("traveller_count", "interests", "notes"):
        if key in changes:
            if key in {"traveller_count", "interests"} and changes[key] is None:
                raise HTTPException(status_code=422, detail=f"Trip {key.replace('_', ' ')} cannot be cleared.")
            preferences[key] = changes[key]
    if preferences != (trip.preferences or {}):
        trip.preferences = preferences

    if "destination" in changes:
        if changes["destination"] is None or len(changes["destination"]) < 2:
            raise HTTPException(status_code=422, detail="Destination must contain at least two characters.")
        destination = _destination_for(db, trip.id)
        if destination is None:
            destination = TripDestination(trip_id=trip.id, sort_order=0, label=changes["destination"], source_metadata={"source": "traveller_input"})
            db.add(destination)
        else:
            destination.label = changes["destination"]
            destination.provider = None
            destination.provider_place_id = None
            destination.source_metadata = {"source": "traveller_input"}

    if "status" in changes:
        if changes["status"] is None:
            raise HTTPException(status_code=422, detail="Trip status cannot be cleared.")
        trip.status = changes["status"]

    trip.revision += 1
    db.add(
        TripRevision(
            trip_id=trip.id,
            revision_number=trip.revision,
            actor_user_id=user.id,
            change_type="updated",
            change_payload={"fields": sorted(changes.keys())},
        )
    )
    db.commit()
    db.refresh(trip)
    return _to_response(db, trip)
