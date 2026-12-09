from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Path, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.dependencies import get_current_user
from app.core.rate_limit import limit_destination_search
from app.core.saved_trip_budget import commit_trip_revision, saved_budget_impact, validate_saved_budget
from app.db.session import get_db
from app.models import Budget, BudgetCategory, Expense, Trip, TripMember, TripRevision, User
from app.providers.frankfurter import CurrencyProviderError, convert_currency, list_currencies
from app.schemas.budget import BudgetUpdate, ExpenseCreate
from app.schemas.travel import CurrencyConversionRequest

router = APIRouter(tags=["budget and currency"])


def _get_trip(db: Session, trip_id: str, user: User, *, owner_required: bool = False) -> Trip:
    trip = db.get(Trip, trip_id)
    if trip is None:
        raise HTTPException(status_code=404, detail="Trip not found.")
    is_owner = trip.owner_id == user.id
    is_member = db.scalar(select(TripMember.id).where(TripMember.trip_id == trip.id, TripMember.user_id == user.id)) is not None
    if not is_owner and not is_member:
        raise HTTPException(status_code=404, detail="Trip not found.")
    if owner_required and not is_owner:
        raise HTTPException(status_code=403, detail="Only the trip owner can update this budget.")
    return trip


def _budget_payload(db: Session, trip: Trip) -> dict[str, Any]:
    budget = db.scalar(select(Budget).where(Budget.trip_id == trip.id))
    categories = list(db.scalars(select(BudgetCategory).where(BudgetCategory.budget_id == budget.id).order_by(BudgetCategory.category.asc())).all()) if budget else []
    expenses = list(db.scalars(select(Expense).where(Expense.trip_id == trip.id).order_by(Expense.expense_date.desc(), Expense.created_at.desc())).all())
    totals: dict[str, Decimal] = {}
    for expense in expenses:
        totals[expense.currency] = totals.get(expense.currency, Decimal("0")) + expense.amount
    total_amount = budget.total_amount if budget and budget.total_amount is not None else trip.budget_total
    currency = budget.currency if budget else trip.budget_currency
    is_per_person = budget.is_per_person if budget else False
    people_count = budget.people_count if budget else int((trip.preferences or {}).get("traveller_count", 1))
    target_total = (total_amount * people_count if is_per_person and total_amount is not None else total_amount)
    spent_same_currency = totals.get(currency, Decimal("0")) if currency else Decimal("0")
    remaining = target_total - spent_same_currency if target_total is not None else None
    return {
        "trip_id": trip.id,
        "total_amount": str(total_amount) if total_amount is not None else None,
        "currency": currency,
        "is_per_person": is_per_person,
        "people_count": people_count,
        "budget_target_total": str(target_total.quantize(Decimal("0.01"))) if target_total is not None else None,
        "spent_in_budget_currency": str(spent_same_currency.quantize(Decimal("0.01"))) if currency else None,
        "categories": [{"category": item.category, "planned_amount": str(item.planned_amount) if item.planned_amount is not None else None, "currency": item.currency} for item in categories],
        "expenses": [{"id": expense.id, "category": expense.category, "amount": str(expense.amount), "currency": expense.currency, "expense_date": expense.expense_date.isoformat(), "note": expense.note} for expense in expenses],
        "spent_by_currency": {item_currency: str(amount.quantize(Decimal("0.01"))) for item_currency, amount in totals.items()},
        "remaining_in_budget_currency": str(remaining.quantize(Decimal("0.01"))) if remaining is not None else None,
        "planning_budget": saved_budget_impact(db, trip),
        "calculation_note": "Expenses are grouped by their original currency. The remaining amount only subtracts expenses in the budget currency; other currencies are not combined without a dated exchange rate.",
    }


@router.get("/currency/currencies")
async def currency_catalogue(
    _rate_limit: None = Depends(limit_destination_search),
) -> dict[str, Any]:
    try:
        currencies = await list_currencies()
        return {"currencies": currencies, "provider": "frankfurter", "source_url": "https://frankfurter.dev/"}
    except CurrencyProviderError as error:
        raise HTTPException(status_code=error.http_status, detail={"code": error.code, "message": error.message}) from error


@router.post("/currency/convert")
async def currency_convert(
    payload: CurrencyConversionRequest,
    _rate_limit: None = Depends(limit_destination_search),
) -> dict[str, Any]:
    try:
        return await convert_currency(payload.amount, payload.from_currency, payload.to_currency, payload.date)
    except CurrencyProviderError as error:
        raise HTTPException(status_code=error.http_status, detail={"code": error.code, "message": error.message}) from error


@router.get("/trips/{trip_id}/budget")
def get_budget(
    trip_id: str = Path(min_length=36, max_length=36),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    trip = _get_trip(db, trip_id, user)
    return _budget_payload(db, trip)


@router.put("/trips/{trip_id}/budget")
def update_budget(
    payload: BudgetUpdate,
    trip_id: str = Path(min_length=36, max_length=36),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    trip = _get_trip(db, trip_id, user, owner_required=True)
    budget = db.scalar(select(Budget).where(Budget.trip_id == trip.id))
    if budget is None:
        budget = Budget(trip_id=trip.id)
        db.add(budget)
        db.flush()
    budget.total_amount = payload.total_amount
    budget.currency = payload.currency
    budget.is_per_person = payload.is_per_person
    budget.people_count = payload.people_count
    db.query(BudgetCategory).filter(BudgetCategory.budget_id == budget.id).delete(synchronize_session=False)
    seen: set[str] = set()
    for category in payload.categories:
        if category.category in seen:
            raise HTTPException(status_code=422, detail="Each budget category can only be added once.")
        seen.add(category.category)
        db.add(BudgetCategory(budget_id=budget.id, category=category.category, planned_amount=category.planned_amount, currency=payload.currency))
    trip.budget_total = payload.total_amount
    trip.budget_currency = payload.currency
    validate_saved_budget(db, trip)
    trip.revision += 1
    db.add(TripRevision(
        trip_id=trip.id, revision_number=trip.revision, actor_user_id=user.id,
        change_type="budget_updated", change_payload={"currency": payload.currency},
    ))
    commit_trip_revision(db)
    return _budget_payload(db, trip)


@router.post("/trips/{trip_id}/expenses", status_code=status.HTTP_201_CREATED)
def add_expense(
    payload: ExpenseCreate,
    trip_id: str = Path(min_length=36, max_length=36),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    trip = _get_trip(db, trip_id, user, owner_required=True)
    if trip.start_date and payload.expense_date < trip.start_date - date.resolution * 365:
        raise HTTPException(status_code=422, detail="Expense date is too far before the trip start date.")
    if trip.end_date and payload.expense_date > trip.end_date + date.resolution * 30:
        raise HTTPException(status_code=422, detail="Expense date is too far after the trip end date.")
    expense = Expense(trip_id=trip.id, category=payload.category, amount=payload.amount, currency=payload.currency, expense_date=payload.expense_date, paid_by_user_id=user.id, note=payload.note)
    db.add(expense)
    db.commit()
    db.refresh(expense)
    return {"id": expense.id, "category": expense.category, "amount": str(expense.amount), "currency": expense.currency, "expense_date": expense.expense_date.isoformat(), "note": expense.note}


@router.delete("/trips/{trip_id}/expenses/{expense_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_expense(
    trip_id: str = Path(min_length=36, max_length=36),
    expense_id: str = Path(min_length=36, max_length=36),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> None:
    trip = _get_trip(db, trip_id, user, owner_required=True)
    expense = db.scalar(select(Expense).where(Expense.id == expense_id, Expense.trip_id == trip.id))
    if expense is None:
        raise HTTPException(status_code=404, detail="Expense not found.")
    db.delete(expense)
    db.commit()
    return None
