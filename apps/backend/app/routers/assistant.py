from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import decode_access_token
from app.core.rate_limit import limit_ai_requests
from app.db.session import get_db
from app.models import ItineraryStop, Trip, TripDay, TripMember, User
from app.providers.gemini import GeminiAdapter, GeminiProviderError
from app.schemas.assistant import AssistantChatRequest

router = APIRouter(prefix="/assistant", tags=["Ask Caravan"])
optional_bearer = HTTPBearer(auto_error=False)


def _optional_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(optional_bearer),
    db: Session = Depends(get_db),
) -> User | None:
    if not credentials or credentials.scheme.lower() != "bearer":
        return None
    user_id = decode_access_token(credentials.credentials)
    if not user_id:
        return None
    user = db.get(User, user_id)
    return user if user and user.is_active else None


def _trip_context(db: Session, trip: Trip) -> dict[str, Any]:
    from app.models import TripDestination
    destination = db.scalar(select(TripDestination).where(TripDestination.trip_id == trip.id).order_by(TripDestination.sort_order.asc()).limit(1))
    days = list(db.scalars(select(TripDay).where(TripDay.trip_id == trip.id).order_by(TripDay.day_number.asc())).all())
    itinerary = []
    for day in days:
        stops = list(db.scalars(select(ItineraryStop).where(ItineraryStop.trip_day_id == day.id).order_by(ItineraryStop.sort_order.asc())).all())
        itinerary.append({
            "date": day.local_date.isoformat(), "day_number": day.day_number,
            "summary": day.summary,
            "stops": [{"name": stop.name, "category": stop.category, "time": stop.local_start_time.isoformat() if stop.local_start_time else None, "completed": stop.completed} for stop in stops],
        })
    return {
        "title": trip.title, "destination": destination.label if destination else None,
        "dates": {"start": trip.start_date.isoformat() if trip.start_date else None, "end": trip.end_date.isoformat() if trip.end_date else None},
        "pace": trip.pace, "traveller_count": (trip.preferences or {}).get("traveller_count", 1),
        "interests": (trip.preferences or {}).get("interests", []),
        "budget": {"amount": str(trip.budget_total) if trip.budget_total is not None else None, "currency": trip.budget_currency},
        "itinerary": itinerary,
    }


@router.post("/chat")
async def ask_caravan(
    payload: AssistantChatRequest,
    db: Session = Depends(get_db),
    user: User | None = Depends(_optional_user),
    _rate_limit: None = Depends(limit_ai_requests),
) -> dict[str, Any]:
    context: dict[str, Any] | None = None
    if payload.trip_id:
        if user is None:
            raise HTTPException(status_code=401, detail="Sign in to ask Caravan about a saved trip.")
        trip = db.get(Trip, payload.trip_id)
        if trip is None:
            raise HTTPException(status_code=404, detail="Trip not found.")
        is_owner = trip.owner_id == user.id
        is_member = db.scalar(select(TripMember.id).where(TripMember.trip_id == trip.id, TripMember.user_id == user.id)) is not None
        if not is_owner and not is_member:
            raise HTTPException(status_code=404, detail="Trip not found.")
        context = _trip_context(db, trip)

    system_instruction = (
        "You are Caravan, a thoughtful, practical travel companion. Speak warmly, clearly and without generic hype. "
        "Help with planning, decisions, packing, pacing, local etiquette and interpreting the traveller's saved itinerary. "
        "Never invent current opening hours, prices, ticket availability, weather, event listings, visa rules, safety alerts, transit status or route duration. "
        "When current or local facts are not included in the supplied context, say you cannot verify them and point the traveller to Caravan's relevant live-data panel or an official source. "
        "Do not claim you searched places or maps unless that information is explicitly in the supplied context. "
        "Do not claim that you changed, saved, booked or cancelled anything. You can suggest edits, but the traveller must make them in the trip editor. "
        "If the question is ambiguous, ask one focused follow-up. Keep answers useful and readable."
    )
    history = "\n".join(f"{message.role.upper()}: {message.content}" for message in payload.history[-8:])
    user_text = ""
    if context:
        user_text += "SAVED TRIP CONTEXT (user-owned data; not a live provider feed):\n" + str(context) + "\n\n"
    if history:
        user_text += "RECENT CONVERSATION:\n" + history + "\n\n"
    user_text += "LATEST USER MESSAGE:\n" + payload.message
    try:
        response, model_version = await GeminiAdapter().generate(
            system_instruction=system_instruction,
            user_text=user_text,
            temperature=0.55,
            max_output_tokens=1400,
        )
    except GeminiProviderError as error:
        raise HTTPException(status_code=error.http_status, detail={"code": error.code, "message": error.message}) from error
    return {
        "answer": response,
        "provider": "gemini",
        "model_version": model_version,
        "trip_context_attached": context is not None,
        "notice": "Caravan's answer is AI-generated. Verify time-sensitive or safety-critical details with current official sources.",
    }
