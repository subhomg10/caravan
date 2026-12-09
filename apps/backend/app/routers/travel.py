from __future__ import annotations

from datetime import date
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.dependencies import get_current_user
from app.core.rate_limit import limit_destination_search
from app.db.session import get_db
from app.models import BookingReference, Trip, TripChecklistItem, TripMember, User
from app.providers.ticketmaster import EventsProviderError, search_events
from app.providers.weatherapi import WeatherProviderError, get_forecast as get_weatherapi_forecast
from app.providers.openweather import OpenWeatherProviderError, get_forecast as get_openweather_forecast
from app.core.config import settings
from app.schemas.travel import BookingCreate, ChecklistCreate, ChecklistUpdate

router = APIRouter(tags=["weather, events and trip essentials"])


def _get_trip(db: Session, trip_id: str, user: User, *, owner_required: bool = False) -> Trip:
    trip = db.get(Trip, trip_id)
    if trip is None:
        raise HTTPException(status_code=404, detail="Trip not found.")
    is_owner = trip.owner_id == user.id
    is_member = db.scalar(select(TripMember.id).where(TripMember.trip_id == trip.id, TripMember.user_id == user.id)) is not None
    if not is_owner and not is_member:
        raise HTTPException(status_code=404, detail="Trip not found.")
    if owner_required and not is_owner:
        raise HTTPException(status_code=403, detail="Only the trip owner can change these trip details.")
    return trip


@router.get("/travel/weather")
async def weather_lookup(
    query: str = Query(min_length=2, max_length=160),
    days: int = Query(default=5, ge=1, le=14),
    alerts: bool = Query(default=True),
    _rate_limit: None = Depends(limit_destination_search),
) -> dict[str, Any]:
    if settings.openweather_api_key:
        try:
            return await get_openweather_forecast(query, days)
        except OpenWeatherProviderError as openweather_error:
            if settings.weatherapi_key:
                try:
                    fallback = await get_weatherapi_forecast(query, min(days, 14), alerts)
                    fallback["provider_fallback_note"] = "OpenWeather was unavailable for this request; WeatherAPI supplied the displayed forecast instead."
                    return fallback
                except WeatherProviderError as weatherapi_error:
                    raise HTTPException(status_code=weatherapi_error.http_status, detail={"code": weatherapi_error.code, "message": weatherapi_error.message}) from weatherapi_error
            raise HTTPException(status_code=openweather_error.http_status, detail={"code": openweather_error.code, "message": openweather_error.message}) from openweather_error
    try:
        return await get_weatherapi_forecast(query, days, alerts)
    except WeatherProviderError as error:
        raise HTTPException(status_code=error.http_status, detail={"code": error.code, "message": error.message}) from error


@router.get("/travel/events")
async def events_lookup(
    city: str = Query(min_length=2, max_length=100),
    start_date: date | None = None,
    end_date: date | None = None,
    size: int = Query(default=20, ge=1, le=50),
    _rate_limit: None = Depends(limit_destination_search),
) -> dict[str, Any]:
    if start_date and end_date and end_date < start_date:
        raise HTTPException(status_code=422, detail="Event end date must be on or after the start date.")
    try:
        return await search_events(city, start_date.isoformat() if start_date else None, end_date.isoformat() if end_date else None, size)
    except EventsProviderError as error:
        raise HTTPException(status_code=error.http_status, detail={"code": error.code, "message": error.message}) from error


@router.get("/trips/{trip_id}/essentials")
def get_essentials(
    trip_id: str = Path(min_length=36, max_length=36),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    trip = _get_trip(db, trip_id, user)
    items = list(db.scalars(select(TripChecklistItem).where(TripChecklistItem.trip_id == trip.id, TripChecklistItem.user_id == user.id).order_by(TripChecklistItem.sort_order.asc(), TripChecklistItem.created_at.asc())).all())
    return {"trip_id": trip.id, "items": [{"id": item.id, "title": item.title, "category": item.category, "is_checked": item.is_checked, "sort_order": item.sort_order} for item in items], "total": len(items), "completed": sum(1 for item in items if item.is_checked)}


@router.post("/trips/{trip_id}/essentials", status_code=status.HTTP_201_CREATED)
def add_essential(
    payload: ChecklistCreate,
    trip_id: str = Path(min_length=36, max_length=36),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    trip = _get_trip(db, trip_id, user)
    count = db.scalar(select(func.count(TripChecklistItem.id)).where(TripChecklistItem.trip_id == trip.id, TripChecklistItem.user_id == user.id)) or 0
    if count >= 100:
        raise HTTPException(status_code=422, detail="A trip checklist can contain at most 100 items.")
    item = TripChecklistItem(trip_id=trip.id, user_id=user.id, title=payload.title.strip(), category=payload.category, sort_order=count)
    db.add(item)
    db.commit()
    db.refresh(item)
    return {"id": item.id, "title": item.title, "category": item.category, "is_checked": item.is_checked, "sort_order": item.sort_order}


@router.patch("/trips/{trip_id}/essentials/{item_id}")
def update_essential(
    payload: ChecklistUpdate,
    trip_id: str = Path(min_length=36, max_length=36),
    item_id: str = Path(min_length=36, max_length=36),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    trip = _get_trip(db, trip_id, user)
    item = db.scalar(select(TripChecklistItem).where(TripChecklistItem.id == item_id, TripChecklistItem.trip_id == trip.id, TripChecklistItem.user_id == user.id))
    if item is None:
        raise HTTPException(status_code=404, detail="Checklist item not found.")
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(item, field, value)
    db.commit()
    db.refresh(item)
    return {"id": item.id, "title": item.title, "category": item.category, "is_checked": item.is_checked, "sort_order": item.sort_order}


@router.delete("/trips/{trip_id}/essentials/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_essential(
    trip_id: str = Path(min_length=36, max_length=36),
    item_id: str = Path(min_length=36, max_length=36),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> None:
    trip = _get_trip(db, trip_id, user)
    item = db.scalar(select(TripChecklistItem).where(TripChecklistItem.id == item_id, TripChecklistItem.trip_id == trip.id, TripChecklistItem.user_id == user.id))
    if item is None:
        raise HTTPException(status_code=404, detail="Checklist item not found.")
    db.delete(item)
    db.commit()
    return None


@router.get("/trips/{trip_id}/bookings")
def list_bookings(
    trip_id: str = Path(min_length=36, max_length=36),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    trip = _get_trip(db, trip_id, user)
    items = list(db.scalars(select(BookingReference).where(BookingReference.trip_id == trip.id).order_by(BookingReference.starts_at.asc().nullslast())).all())
    return {"trip_id": trip.id, "bookings": [{"id": item.id, "category": item.category, "label": item.label, "confirmation_reference": item.confirmation_reference, "starts_at": item.starts_at.isoformat() if item.starts_at else None, "ends_at": item.ends_at.isoformat() if item.ends_at else None, "timezone": item.timezone, "notes": item.notes} for item in items]}


@router.post("/trips/{trip_id}/bookings", status_code=status.HTTP_201_CREATED)
def add_booking(
    payload: BookingCreate,
    trip_id: str = Path(min_length=36, max_length=36),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    trip = _get_trip(db, trip_id, user, owner_required=True)
    from datetime import datetime
    try:
        starts_at = datetime.fromisoformat(payload.starts_at.replace("Z", "+00:00")) if payload.starts_at else None
        ends_at = datetime.fromisoformat(payload.ends_at.replace("Z", "+00:00")) if payload.ends_at else None
    except ValueError as error:
        raise HTTPException(status_code=422, detail="Use an ISO-8601 date and time for booking dates.") from error
    if starts_at and ends_at and ends_at < starts_at:
        raise HTTPException(status_code=422, detail="Booking end time must be after its start time.")
    item = BookingReference(trip_id=trip.id, category=payload.category, label=payload.label.strip(), confirmation_reference=payload.confirmation_reference, starts_at=starts_at, ends_at=ends_at, timezone=payload.timezone, notes=payload.notes)
    db.add(item)
    db.commit()
    db.refresh(item)
    return {"id": item.id, "category": item.category, "label": item.label, "confirmation_reference": item.confirmation_reference, "starts_at": item.starts_at.isoformat() if item.starts_at else None, "ends_at": item.ends_at.isoformat() if item.ends_at else None, "timezone": item.timezone, "notes": item.notes}


@router.delete("/trips/{trip_id}/bookings/{booking_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_booking(
    trip_id: str = Path(min_length=36, max_length=36),
    booking_id: str = Path(min_length=36, max_length=36),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> None:
    trip = _get_trip(db, trip_id, user, owner_required=True)
    item = db.scalar(select(BookingReference).where(BookingReference.id == booking_id, BookingReference.trip_id == trip.id))
    if item is None:
        raise HTTPException(status_code=404, detail="Booking reference not found.")
    db.delete(item)
    db.commit()
    return None
