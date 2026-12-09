from datetime import date, time
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field, field_validator


StopCategory = Literal["sightseeing", "food", "culture", "nature", "shopping", "activity", "transport", "rest", "other"]
StopPriority = Literal["must_do", "preferred", "optional"]


class GenerateItineraryRequest(BaseModel):
    replace_existing: bool = False
    extra_preferences: str | None = Field(default=None, max_length=1500)


class StopCreate(BaseModel):
    day_number: int = Field(ge=1, le=31)
    name: str = Field(min_length=2, max_length=200)
    category: StopCategory = "activity"
    address: str | None = Field(default=None, max_length=500)
    start_time: time | None = None
    duration_minutes: int | None = Field(default=None, ge=5, le=1440)
    priority: StopPriority = "preferred"
    user_notes: str | None = Field(default=None, max_length=3000)
    estimated_cost: Decimal | None = Field(default=None, ge=0, max_digits=10, decimal_places=2)

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        return " ".join(value.split())


class StopUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=200)
    category: StopCategory | None = None
    address: str | None = Field(default=None, max_length=500)
    start_time: time | None = None
    duration_minutes: int | None = Field(default=None, ge=5, le=1440)
    priority: StopPriority | None = None
    user_notes: str | None = Field(default=None, max_length=3000)
    completed: bool | None = None
    is_locked: bool | None = None
    day_number: int | None = Field(default=None, ge=1, le=31)
    estimated_cost: Decimal | None = Field(default=None, ge=0, max_digits=10, decimal_places=2)


class DayUpdate(BaseModel):
    summary: str | None = Field(default=None, max_length=500)


class ReorderStopsRequest(BaseModel):
    stop_ids: list[str] = Field(min_length=1, max_length=20)


class RouteRequest(BaseModel):
    origin: str = Field(min_length=2, max_length=300)
    destination: str = Field(min_length=2, max_length=300)
    mode: Literal["drive", "walk", "bicycle", "transit"] = "drive"

