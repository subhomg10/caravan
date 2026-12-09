"""Budget checks for the existing saved-trip draft and revision endpoints."""

from collections import defaultdict
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.planning_budget import SpendingLimit, ZERO, budget_conflict
from app.models import Budget, BudgetCategory, ItineraryStop, RouteLeg, Trip, TripDay


def saved_budget_currency(db: Session, trip: Trip) -> str:
    budget = db.scalar(select(Budget).where(Budget.trip_id == trip.id))
    return budget.currency if budget is not None else trip.budget_currency


def saved_budget_impact(db: Session, trip: Trip) -> dict:
    budget = db.scalar(select(Budget).where(Budget.trip_id == trip.id))
    currency = budget.currency if budget is not None else trip.budget_currency
    target = budget.total_amount if budget is not None and budget.total_amount is not None else trip.budget_total
    if budget is not None and budget.is_per_person and target is not None:
        target *= budget.people_count
    limit = SpendingLimit(target) if target is not None else None

    allocations = {
        row.category: row.planned_amount
        for row in db.scalars(select(BudgetCategory).where(BudgetCategory.budget_id == budget.id))
        if row.planned_amount is not None and row.currency == currency
    } if budget else {}
    itemized = defaultdict(Decimal)
    stop_costs = db.execute(
        select(ItineraryStop.category, ItineraryStop.estimated_cost)
        .join(TripDay).where(TripDay.trip_id == trip.id, ItineraryStop.cost_currency == currency)
    )
    for category, amount in stop_costs:
        if amount is not None:
            itemized[category if category in {"food", "transport", "shopping", "other"} else "activities"] += amount
    fares = db.execute(select(RouteLeg.fare_amount, RouteLeg.from_stop_id, RouteLeg.to_stop_id).where(
        RouteLeg.trip_id == trip.id, RouteLeg.fare_currency == currency,
    ))
    local_fares = ZERO
    other_fares = ZERO
    for amount, from_stop, to_stop in fares:
        if amount is None:
            continue
        if from_stop and to_stop:
            local_fares += amount
        else:
            other_fares += amount
    journey = (trip.preferences or {}).get("journey") or {}
    quote = journey.get("intercity_by_mode", {}).get(journey.get("intercity_mode")) if journey.get("quote_currency") == currency else None
    # Stop-to-stop fares are local. Legacy fares without stop links may already
    # be covered by an entered round-trip quote.
    itemized["transport"] += local_fares + max(other_fares, Decimal(quote["high"]) if quote else ZERO)
    # Category allowances cover itemized costs in the same category. Adding both
    # would charge a stop or fare twice. Actual expenses are tracked separately.
    known = sum((max(allocations.get(key, ZERO), itemized.get(key, ZERO)) for key in allocations.keys() | itemized.keys()), ZERO)
    conflict = budget_conflict(limit, known, currency, "This saved trip's known planned costs exceed its spending limit.") if limit and known > limit.available else None
    return {
        "currency": currency,
        "known_planned_spend": str(known),
        "emergency_reserve": str(limit.reserve) if limit else None,
        "planned_spend_limit": str(limit.available) if limit else None,
        "status": "infeasible" if conflict else "provisional",
        "conflict": conflict,
    }


def validate_saved_budget(db: Session, trip: Trip) -> dict:
    db.flush()
    impact = saved_budget_impact(db, trip)
    if impact["conflict"]:
        raise HTTPException(409, detail=impact["conflict"])
    return impact


def commit_trip_revision(db: Session) -> None:
    try:
        db.commit()
    except IntegrityError as error:
        db.rollback()
        message = str(error.orig)
        if "uq_trip_revisions_trip_revision" in message or "trip_revisions.trip_id, trip_revisions.revision_number" in message:
            raise HTTPException(409, detail="The trip changed while this edit was being saved. Reload it and try again.") from error
        raise
