from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Path, status
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.core.dependencies import get_current_user
from app.core.itinerary_schedule import DAY_SECONDS, schedule_start, seconds_since_midnight
from app.core.rate_limit import limit_ai_requests
from app.core.saved_trip_budget import commit_trip_revision, saved_budget_currency, saved_budget_impact, validate_saved_budget
from app.db.session import get_db
from app.models import ItineraryStop, RouteLeg, Trip, TripDay, TripMember, TripRevision, User
from app.providers.gemini import GeminiAdapter, GeminiProviderError, parse_json_response
from app.schemas.itinerary import (
    DayUpdate, GenerateItineraryRequest, ReorderStopsRequest, StopCreate, StopUpdate,
)

router = APIRouter(prefix="/trips", tags=["itinerary"])


def _validate_saved_stop_time(db: Session, stop: ItineraryStop) -> None:
    if stop.local_start_time is None or stop.duration_minutes is None:
        return
    start = seconds_since_midnight(stop.local_start_time)
    end = start + stop.duration_minutes * 60
    if end > DAY_SECONDS:
        raise HTTPException(422, detail={"code": "stop_outside_day", "message": "This visit would finish after the selected day. Change its start time or duration."})
    other_stops = db.scalars(select(ItineraryStop).where(
        ItineraryStop.trip_day_id == stop.trip_day_id,
        ItineraryStop.id != stop.id,
        ItineraryStop.local_start_time.is_not(None),
        ItineraryStop.duration_minutes.is_not(None),
    ))
    for other in other_stops:
        other_start = seconds_since_midnight(other.local_start_time)
        if start < other_start + other.duration_minutes * 60 and other_start < end:
            raise HTTPException(409, detail={
                "code": "itinerary_stop_overlap",
                "message": f"This visit overlaps {other.name}. Change its start time or duration.",
            })


def _get_trip(db: Session, trip_id: str, user: User, *, owner_required: bool = False) -> Trip:
    trip = db.get(Trip, trip_id)
    if trip is None:
        raise HTTPException(status_code=404, detail="Trip not found.")
    is_owner = trip.owner_id == user.id
    is_member = db.scalar(select(TripMember.id).where(TripMember.trip_id == trip.id, TripMember.user_id == user.id)) is not None
    if not is_owner and not is_member:
        raise HTTPException(status_code=404, detail="Trip not found.")
    if owner_required and not is_owner:
        raise HTTPException(status_code=403, detail="Only the trip owner can change this itinerary.")
    return trip


def _day_count(trip: Trip) -> int:
    if not trip.start_date or not trip.end_date:
        raise HTTPException(status_code=422, detail="Set both trip dates before generating an itinerary.")
    days = (trip.end_date - trip.start_date).days + 1
    if days < 1 or days > 21:
        raise HTTPException(status_code=422, detail="AI itinerary generation supports trips of 1 to 21 days. Shorten the trip dates first.")
    return days


def _serialize_itinerary(db: Session, trip: Trip) -> dict[str, Any]:
    days = list(db.scalars(select(TripDay).where(TripDay.trip_id == trip.id).order_by(TripDay.day_number.asc())).all())
    output_days = []
    for day in days:
        stops = list(db.scalars(select(ItineraryStop).where(ItineraryStop.trip_day_id == day.id).order_by(ItineraryStop.sort_order.asc())).all())
        output_days.append({
            "id": day.id,
            "day_number": day.day_number,
            "date": day.local_date.isoformat(),
            "timezone": day.timezone,
            "summary": day.summary,
            "stops": [
                {
                    "id": stop.id, "sort_order": stop.sort_order, "name": stop.name,
                    "category": stop.category, "address": stop.address,
                    "start_time": stop.local_start_time.isoformat(timespec="minutes") if stop.local_start_time else None,
                    "duration_minutes": stop.duration_minutes, "priority": stop.priority,
                    "is_locked": stop.is_locked, "completed": stop.completed,
                    "completed_at": stop.completed_at.isoformat() if stop.completed_at else None,
                    "estimated_cost": str(stop.estimated_cost) if stop.estimated_cost is not None else None,
                    "cost_currency": stop.cost_currency,
                    "notes": stop.user_notes,
                    "source": stop.source_metadata.get("origin", "traveller_input") if isinstance(stop.source_metadata, dict) else "traveller_input",
                    "verification_required": bool(stop.source_metadata.get("verification_required", False)) if isinstance(stop.source_metadata, dict) else False,
                    "description": stop.source_metadata.get("description") if isinstance(stop.source_metadata, dict) else None,
                    "latitude": float(stop.latitude) if stop.latitude is not None else None,
                    "longitude": float(stop.longitude) if stop.longitude is not None else None,
                } for stop in stops
            ],
        })
    return {
        "trip_id": trip.id,
        "destination": _trip_destination(db, trip.id),
        "start_date": trip.start_date.isoformat() if trip.start_date else None,
        "end_date": trip.end_date.isoformat() if trip.end_date else None,
        "days": output_days,
        "total_days": len(output_days),
        "total_stops": sum(len(day["stops"]) for day in output_days),
        "planning_budget": saved_budget_impact(db, trip),
    }


def _trip_destination(db: Session, trip_id: str) -> str:
    from app.models import TripDestination
    destination = db.scalar(select(TripDestination).where(TripDestination.trip_id == trip_id).order_by(TripDestination.sort_order.asc()).limit(1))
    return destination.label if destination else "Unknown destination"


def _gemini_schema() -> dict[str, Any]:
    return {
        "type": "OBJECT",
        "properties": {
            "days": {
                "type": "ARRAY",
                "items": {
                    "type": "OBJECT",
                    "properties": {
                        "day_number": {"type": "INTEGER"},
                        "summary": {"type": "STRING"},
                        "stops": {
                            "type": "ARRAY",
                            "items": {
                                "type": "OBJECT",
                                "properties": {
                                    "name": {"type": "STRING"},
                                    "category": {"type": "STRING", "enum": ["sightseeing", "food", "culture", "nature", "shopping", "activity", "transport", "rest", "other"]},
                                    "start_time": {"type": "STRING"},
                                    "duration_minutes": {"type": "INTEGER"},
                                    "description": {"type": "STRING"},
                                },
                                "required": ["name", "category", "start_time", "duration_minutes", "description"],
                            },
                        },
                    },
                    "required": ["day_number", "summary", "stops"],
                },
            }
        },
        "required": ["days"],
    }


@router.get("/{trip_id}/itinerary")
def get_itinerary(
    trip_id: str = Path(min_length=36, max_length=36),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    trip = _get_trip(db, trip_id, user)
    return _serialize_itinerary(db, trip)


@router.post("/{trip_id}/itinerary/generate", status_code=status.HTTP_201_CREATED)
async def generate_itinerary(
    payload: GenerateItineraryRequest,
    trip_id: str = Path(min_length=36, max_length=36),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    _rate_limit: None = Depends(limit_ai_requests),
) -> dict[str, Any]:
    trip = _get_trip(db, trip_id, user, owner_required=True)
    day_count = _day_count(trip)
    existing = db.scalar(select(func.count(TripDay.id)).where(TripDay.trip_id == trip.id)) or 0
    if existing and not payload.replace_existing:
        raise HTTPException(status_code=409, detail={"code": "itinerary_already_exists", "message": "This trip already has an itinerary. Choose replace existing to generate a fresh draft."})
    validate_saved_budget(db, trip)

    interests = trip.preferences.get("interests", []) if isinstance(trip.preferences, dict) else []
    traveller_count = trip.preferences.get("traveller_count", 1) if isinstance(trip.preferences, dict) else 1
    notes = trip.preferences.get("notes", "") if isinstance(trip.preferences, dict) else ""
    destination = _trip_destination(db, trip.id)
    system_instruction = (
        "You are Caravan's itinerary drafting assistant. Create a practical, balanced day-by-day draft, not a verified guide. "
        "Do not invent opening hours, ticket prices, addresses, phone numbers, live availability, coordinates, transport duration, or business details. "
        "Avoid making up obscure business or venue names. Prefer general neighbourhood-level ideas or well-known public landmarks only when highly certain. "
        "Every stop is a suggestion that the traveller must verify. Provide sensible time blocks, breaks and meal windows. "
        "Respect the selected pace and interests. Do not schedule more than six stops per day. Keep travel time between activities realistic without stating exact journey times. "
        "Return only JSON matching the requested schema. Use 24-hour HH:MM start times."
    )
    user_text = (
        f"Draft an itinerary for {destination}. Trip title: {trip.title}. Dates: {trip.start_date} through {trip.end_date} ({day_count} days). "
        f"Travellers: {traveller_count}. Pace: {trip.pace or 'balanced'}. Interests: {', '.join(interests) if interests else 'open to local highlights'}. "
        f"Traveller notes: {notes or 'none'}. Additional preferences: {payload.extra_preferences or 'none'}. "
        "Leave all prices unresolved so the traveller can enter verified estimates. "
        f"Create exactly {day_count} day objects with day_number from 1 to {day_count}. Each day should normally have 3 to 5 stops; no day may exceed 6. "
        "Include meal breaks and some downtime for relaxed pace. Keep stop names honest and non-specific if venue certainty is low."
    )
    try:
        text, model_version = await GeminiAdapter().generate(
            system_instruction=system_instruction,
            user_text=user_text,
            response_schema=_gemini_schema(),
            temperature=0.35,
            max_output_tokens=8192,
        )
        response = parse_json_response(text)
    except GeminiProviderError as error:
        raise HTTPException(status_code=error.http_status, detail={"code": error.code, "message": error.message}) from error

    generated_days = response.get("days")
    if not isinstance(generated_days, list) or len(generated_days) != day_count:
        raise HTTPException(status_code=502, detail={"code": "itinerary_shape_invalid", "message": "The AI response did not contain the expected number of trip days. Please generate it again."})

    clean_days: list[tuple[int, str, list[dict[str, Any]]]] = []
    for index, raw_day in enumerate(generated_days, start=1):
        if not isinstance(raw_day, dict) or raw_day.get("day_number") != index:
            raise HTTPException(status_code=502, detail={"code": "itinerary_shape_invalid", "message": "The AI response contained an invalid day sequence. Please generate it again."})
        raw_stops = raw_day.get("stops")
        if not isinstance(raw_stops, list) or not 1 <= len(raw_stops) <= 6:
            raise HTTPException(status_code=502, detail={"code": "itinerary_shape_invalid", "message": "The AI response contained an invalid number of stops. Please generate it again."})
        day_stops = []
        for raw_stop in raw_stops:
            if not isinstance(raw_stop, dict):
                continue
            name = " ".join(str(raw_stop.get("name", "")).split())[:200]
            if len(name) < 2:
                continue
            category = raw_stop.get("category")
            if category not in {"sightseeing", "food", "culture", "nature", "shopping", "activity", "transport", "rest", "other"}:
                category = "activity"
            try:
                start_time = time.fromisoformat(str(raw_stop.get("start_time", "09:00"))[:5])
            except ValueError:
                start_time = time(9, 0)
            try:
                duration = max(15, min(360, int(raw_stop.get("duration_minutes", 60))))
            except (TypeError, ValueError):
                duration = 60
            description = " ".join(str(raw_stop.get("description", "")).split())[:1000]
            day_stops.append({"name": name, "category": category, "start_time": start_time, "duration": duration, "description": description})
        if not day_stops:
            raise HTTPException(status_code=502, detail={"code": "itinerary_shape_invalid", "message": "The AI response did not contain usable activities for every day."})
        day_stops.sort(key=lambda stop: stop["start_time"])
        earliest = 0
        for stop in day_stops:
            try:
                stop["start_time"], earliest = schedule_start(stop["start_time"], earliest, stop["duration"])
            except ValueError as error:
                raise HTTPException(422, detail={
                    "code": "itinerary_schedule_infeasible",
                    "message": f"Day {index} cannot fit the proposed visits. Try a lighter pace or a longer trip.",
                }) from error
        summary = " ".join(str(raw_day.get("summary", "")).split())[:500]
        clean_days.append((index, summary, day_stops))

    if existing:
        old_day_ids = list(db.scalars(select(TripDay.id).where(TripDay.trip_id == trip.id)).all())
        old_stop_ids = list(db.scalars(select(ItineraryStop.id).where(ItineraryStop.trip_day_id.in_(old_day_ids))).all()) if old_day_ids else []
        locked_count = db.scalar(
            select(func.count(ItineraryStop.id)).where(
                ItineraryStop.trip_day_id.in_(old_day_ids), ItineraryStop.is_locked.is_(True)
            )
        ) if old_day_ids else 0
        if locked_count:
            raise HTTPException(
                status_code=409,
                detail={"code": "locked_itinerary_stops", "message": "Unlock every stop before replacing this itinerary. Locked stops are protected from accidental deletion."},
            )
        if db.scalar(select(ItineraryStop.id).where(
            ItineraryStop.id.in_(old_stop_ids),
            (ItineraryStop.priority == "must_do") | (ItineraryStop.estimated_cost.is_not(None)),
        ).limit(1)):
            raise HTTPException(409, detail="This draft has required stops or entered price estimates. Edit those stops individually to preserve the itinerary.")
        if old_stop_ids:
            db.execute(delete(RouteLeg).where(
                (RouteLeg.from_stop_id.in_(old_stop_ids)) | (RouteLeg.to_stop_id.in_(old_stop_ids))
            ))
            db.execute(delete(ItineraryStop).where(ItineraryStop.id.in_(old_stop_ids)))
        db.execute(delete(TripDay).where(TripDay.id.in_(old_day_ids)))
        db.flush()

    for day_number, summary, stops in clean_days:
        local_date = trip.start_date + timedelta(days=day_number - 1)
        day = TripDay(trip_id=trip.id, local_date=local_date, timezone=trip.destination_timezone or "UTC", day_number=day_number, summary=summary)
        db.add(day)
        db.flush()
        for sort_order, stop in enumerate(stops):
            db.add(ItineraryStop(
                trip_day_id=day.id,
                sort_order=sort_order,
                name=stop["name"],
                category=stop["category"],
                local_start_time=stop["start_time"],
                duration_minutes=stop["duration"],
                priority="preferred",
                source_metadata={"origin": "gemini_generated", "verification_required": True, "description": stop["description"], "model_version": model_version},
            ))
    trip.revision += 1
    db.add(TripRevision(
        trip_id=trip.id, revision_number=trip.revision, actor_user_id=user.id,
        change_type="itinerary_generated", change_payload={"days": day_count, "provider": "gemini", "model_version": model_version},
    ))
    commit_trip_revision(db)
    return {**_serialize_itinerary(db, trip), "generated_by": "gemini", "model_version": model_version,
            "notice": "Provisional itinerary. Verify places, transport, bookings and prices before relying on the draft."}


@router.post("/{trip_id}/itinerary/stops", status_code=status.HTTP_201_CREATED)
def create_stop(
    payload: StopCreate,
    trip_id: str = Path(min_length=36, max_length=36),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    trip = _get_trip(db, trip_id, user, owner_required=True)
    if not trip.start_date or not trip.end_date or payload.day_number > (trip.end_date - trip.start_date).days + 1:
        raise HTTPException(status_code=422, detail="Choose a day within this trip's date range.")
    local_date = trip.start_date + timedelta(days=payload.day_number - 1)
    day = db.scalar(select(TripDay).where(TripDay.trip_id == trip.id, TripDay.local_date == local_date))
    if day is None:
        day = TripDay(trip_id=trip.id, local_date=local_date, timezone=trip.destination_timezone or "UTC", day_number=payload.day_number)
        db.add(day)
        db.flush()
    current_count = db.scalar(select(func.count(ItineraryStop.id)).where(ItineraryStop.trip_day_id == day.id)) or 0
    if current_count >= 20:
        raise HTTPException(status_code=422, detail="A day can contain at most 20 stops.")
    max_order = db.scalar(select(func.max(ItineraryStop.sort_order)).where(ItineraryStop.trip_day_id == day.id))
    stop = ItineraryStop(
        trip_day_id=day.id, sort_order=(max_order if max_order is not None else -1) + 1,
        name=payload.name, category=payload.category, address=payload.address,
        local_start_time=payload.start_time, duration_minutes=payload.duration_minutes,
        priority=payload.priority, user_notes=payload.user_notes,
        estimated_cost=payload.estimated_cost,
        cost_currency=saved_budget_currency(db, trip) if payload.estimated_cost is not None else None,
        source_metadata={"origin": "traveller_input", "verification_required": False},
    )
    db.add(stop)
    db.flush()
    _validate_saved_stop_time(db, stop)
    validate_saved_budget(db, trip)
    trip.revision += 1
    db.add(TripRevision(trip_id=trip.id, revision_number=trip.revision, actor_user_id=user.id, change_type="stop_added", change_payload={"stop_name": payload.name}))
    commit_trip_revision(db)
    db.refresh(stop)
    return {"id": stop.id, "day_number": day.day_number, "name": stop.name, "category": stop.category, "sort_order": stop.sort_order}


@router.patch("/{trip_id}/itinerary/days/{day_id}")
def update_day(
    payload: DayUpdate,
    trip_id: str = Path(min_length=36, max_length=36),
    day_id: str = Path(min_length=36, max_length=36),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    trip = _get_trip(db, trip_id, user, owner_required=True)
    day = db.scalar(select(TripDay).where(TripDay.id == day_id, TripDay.trip_id == trip.id))
    if day is None:
        raise HTTPException(status_code=404, detail="Itinerary day not found.")
    day.summary = payload.summary
    trip.revision += 1
    db.add(TripRevision(trip_id=trip.id, revision_number=trip.revision, actor_user_id=user.id, change_type="day_updated", change_payload={"day_number": day.day_number}))
    commit_trip_revision(db)
    return {"id": day.id, "day_number": day.day_number, "summary": day.summary}


@router.patch("/{trip_id}/itinerary/stops/{stop_id}")
def update_stop(
    payload: StopUpdate,
    trip_id: str = Path(min_length=36, max_length=36),
    stop_id: str = Path(min_length=36, max_length=36),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    trip = _get_trip(db, trip_id, user, owner_required=True)
    stop = db.scalar(select(ItineraryStop).join(TripDay, TripDay.id == ItineraryStop.trip_day_id).where(ItineraryStop.id == stop_id, TripDay.trip_id == trip.id))
    if stop is None:
        raise HTTPException(status_code=404, detail="Itinerary stop not found.")
    changes = payload.model_dump(exclude_unset=True)
    for required_field in ("name", "category", "priority", "completed", "is_locked"):
        if required_field in changes and changes[required_field] is None:
            raise HTTPException(status_code=422, detail=f"{required_field.replace('_', ' ').title()} cannot be cleared.")
    if stop.is_locked and any(field not in {"is_locked", "completed"} for field in changes):
        raise HTTPException(status_code=409, detail="This stop is locked. Unlock it before editing or moving it.")
    if "estimated_cost" in changes:
        stop.estimated_cost = changes["estimated_cost"]
        stop.cost_currency = saved_budget_currency(db, trip) if stop.estimated_cost is not None else None
    elif any(field in changes and changes[field] != getattr(stop, field) for field in ("name", "address", "category")):
        stop.estimated_cost = None
        stop.cost_currency = None
    financial_edit = bool(changes.keys() - {"user_notes", "completed", "is_locked", "priority"})
    previous_schedule = (stop.trip_day_id, stop.local_start_time, stop.duration_minutes)
    if "day_number" in changes:
        day_number = changes.pop("day_number")
        if day_number is None or not trip.start_date or not trip.end_date or day_number > (trip.end_date - trip.start_date).days + 1:
            raise HTTPException(status_code=422, detail="Choose a day within this trip's date range.")
        target_date = trip.start_date + timedelta(days=day_number - 1)
        target_day = db.scalar(select(TripDay).where(TripDay.trip_id == trip.id, TripDay.local_date == target_date))
        if target_day is None:
            target_day = TripDay(trip_id=trip.id, local_date=target_date, timezone=trip.destination_timezone or "UTC", day_number=day_number)
            db.add(target_day)
            db.flush()
        if target_day.id != stop.trip_day_id:
            if stop.is_locked:
                raise HTTPException(status_code=409, detail="Unlock this stop before moving it to another day.")
            target_count = db.scalar(select(func.count(ItineraryStop.id)).where(ItineraryStop.trip_day_id == target_day.id)) or 0
            if target_count >= 20:
                raise HTTPException(status_code=422, detail="A day can contain at most 20 stops.")
            stop.trip_day_id = target_day.id
            max_order = db.scalar(select(func.max(ItineraryStop.sort_order)).where(ItineraryStop.trip_day_id == target_day.id))
            stop.sort_order = (max_order if max_order is not None else -1) + 1
    for field in ("name", "category", "address", "duration_minutes", "priority", "user_notes", "is_locked"):
        if field in changes:
            setattr(stop, field, changes[field])
    if "start_time" in changes:
        stop.local_start_time = changes["start_time"]
    if "completed" in changes:
        stop.completed = changes["completed"]
        stop.completed_at = datetime.now(timezone.utc) if changes["completed"] else None
    if previous_schedule != (stop.trip_day_id, stop.local_start_time, stop.duration_minutes):
        _validate_saved_stop_time(db, stop)
    if financial_edit:
        validate_saved_budget(db, trip)
    trip.revision += 1
    db.add(TripRevision(trip_id=trip.id, revision_number=trip.revision, actor_user_id=user.id, change_type="stop_updated", change_payload={"stop_id": stop.id, "fields": sorted(changes.keys())}))
    commit_trip_revision(db)
    db.refresh(stop)
    return {"id": stop.id, "name": stop.name, "completed": stop.completed, "sort_order": stop.sort_order, "day_id": stop.trip_day_id}


@router.delete("/{trip_id}/itinerary/stops/{stop_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_stop(
    trip_id: str = Path(min_length=36, max_length=36),
    stop_id: str = Path(min_length=36, max_length=36),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> None:
    trip = _get_trip(db, trip_id, user, owner_required=True)
    stop = db.scalar(select(ItineraryStop).join(TripDay, TripDay.id == ItineraryStop.trip_day_id).where(ItineraryStop.id == stop_id, TripDay.trip_id == trip.id))
    if stop is None:
        raise HTTPException(status_code=404, detail="Itinerary stop not found.")
    if stop.is_locked:
        raise HTTPException(status_code=409, detail="This stop is locked. Unlock it before deleting it.")
    if stop.priority == "must_do":
        raise HTTPException(status_code=409, detail="Change this stop's must-do priority before removing it.")
    db.delete(stop)
    trip.revision += 1
    db.add(TripRevision(trip_id=trip.id, revision_number=trip.revision, actor_user_id=user.id, change_type="stop_deleted", change_payload={"stop_id": stop_id}))
    commit_trip_revision(db)
    return None


@router.put("/{trip_id}/itinerary/days/{day_id}/reorder")
def reorder_stops(
    payload: ReorderStopsRequest,
    trip_id: str = Path(min_length=36, max_length=36),
    day_id: str = Path(min_length=36, max_length=36),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    trip = _get_trip(db, trip_id, user, owner_required=True)
    day = db.scalar(select(TripDay).where(TripDay.id == day_id, TripDay.trip_id == trip.id))
    if day is None:
        raise HTTPException(status_code=404, detail="Itinerary day not found.")
    stops = list(db.scalars(select(ItineraryStop).where(ItineraryStop.trip_day_id == day.id)).all())
    if any(stop.is_locked for stop in stops):
        raise HTTPException(status_code=409, detail="Unlock every stop in this day before reordering the list.")
    existing_ids = {stop.id for stop in stops}
    if len(payload.stop_ids) != len(existing_ids) or set(payload.stop_ids) != existing_ids:
        raise HTTPException(status_code=422, detail="The reorder list must contain every stop in this day exactly once.")
    by_id = {stop.id: stop for stop in stops}
    for index, stop_id in enumerate(payload.stop_ids):
        by_id[stop_id].sort_order = -100 - index
    db.flush()
    for index, stop_id in enumerate(payload.stop_ids):
        by_id[stop_id].sort_order = index
    trip.revision += 1
    db.add(TripRevision(trip_id=trip.id, revision_number=trip.revision, actor_user_id=user.id, change_type="stops_reordered", change_payload={"day_number": day.day_number}))
    commit_trip_revision(db)
    return {"day_id": day.id, "stop_ids": payload.stop_ids}
