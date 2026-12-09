from datetime import date as DateValue
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field


class CurrencyConversionRequest(BaseModel):
    amount: Decimal = Field(gt=0, max_digits=14, decimal_places=4)
    from_currency: str = Field(min_length=3, max_length=3, pattern=r"(?i)^[A-Z]{3}$")
    to_currency: str = Field(min_length=3, max_length=3, pattern=r"(?i)^[A-Z]{3}$")
    date: DateValue | None = None


class ChecklistCreate(BaseModel):
    title: str = Field(min_length=2, max_length=200)
    category: Literal["documents", "health", "packing", "money", "connectivity", "home", "general"] = "general"


class ChecklistUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=2, max_length=200)
    is_checked: bool | None = None
    category: Literal["documents", "health", "packing", "money", "connectivity", "home", "general"] | None = None
    sort_order: int | None = Field(default=None, ge=0, le=200)


class BookingCreate(BaseModel):
    category: Literal["flight", "train", "bus", "stay", "activity", "rental", "other"]
    label: str = Field(min_length=2, max_length=200)
    confirmation_reference: str | None = Field(default=None, max_length=160)
    starts_at: str | None = Field(default=None, max_length=40)
    ends_at: str | None = Field(default=None, max_length=40)
    timezone: str | None = Field(default=None, max_length=64)
    notes: str | None = Field(default=None, max_length=3000)

