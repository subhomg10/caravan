from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas.planner import CostRange, JourneyRequest, IntercityMode, TravelMode


TripPace = Literal["relaxed", "balanced", "packed"]
TripInterest = Literal[
    "food",
    "culture",
    "history",
    "nature",
    "adventure",
    "shopping",
    "art",
    "nightlife",
    "family",
    "photography",
    "relaxation",
]
TripStatus = Literal["draft", "planned", "completed", "cancelled"]


class SavedJourney(JourneyRequest):
    travel_mode: TravelMode = "drive"
    quote_currency: str = Field(pattern=r"^[A-Z]{3}$")
    intercity_by_mode: dict[IntercityMode, CostRange] = Field(default_factory=dict, max_length=3)


class TripCreate(BaseModel):
    title: str | None = Field(default=None, max_length=160)
    destination: str = Field(min_length=2, max_length=180)
    start_date: date | None = None
    end_date: date | None = None
    traveller_count: int = Field(default=1, ge=1, le=20)
    pace: TripPace = "balanced"
    interests: list[TripInterest] = Field(default_factory=list, max_length=11)
    budget_total: Decimal | None = Field(default=None, gt=0, max_digits=12, decimal_places=2)
    budget_currency: str = Field(default="USD", min_length=3, max_length=3, pattern=r"(?i)^[A-Z]{3}$")
    notes: str | None = Field(default=None, max_length=3000)
    journey: SavedJourney | None = None

    @field_validator("title")
    @classmethod
    def clean_title(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = " ".join(value.split())
        return cleaned or None

    @field_validator("destination")
    @classmethod
    def clean_destination(cls, value: str) -> str:
        cleaned = " ".join(value.split())
        if len(cleaned) < 2:
            raise ValueError("Destination must contain at least two characters.")
        return cleaned

    @field_validator("interests")
    @classmethod
    def unique_interests(cls, value: list[str]) -> list[str]:
        if len(value) != len(set(value)):
            raise ValueError("Choose each interest only once.")
        return value

    @field_validator("budget_currency")
    @classmethod
    def normalise_currency(cls, value: str) -> str:
        return value.upper()

    @field_validator("notes")
    @classmethod
    def clean_notes(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None

    @model_validator(mode="after")
    def validate_dates(self) -> "TripCreate":
        if (self.start_date is None) != (self.end_date is None):
            raise ValueError("Provide both trip dates, or leave both unset.")
        if self.start_date and self.end_date and self.end_date < self.start_date:
            raise ValueError("Trip end date must be on or after the start date.")
        return self


class TripUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=2, max_length=160)
    destination: str | None = Field(default=None, min_length=2, max_length=180)
    start_date: date | None = None
    end_date: date | None = None
    traveller_count: int | None = Field(default=None, ge=1, le=20)
    pace: TripPace | None = None
    interests: list[TripInterest] | None = Field(default=None, max_length=11)
    budget_total: Decimal | None = Field(default=None, gt=0, max_digits=12, decimal_places=2)
    budget_currency: str | None = Field(default=None, min_length=3, max_length=3, pattern=r"(?i)^[A-Z]{3}$")
    notes: str | None = Field(default=None, max_length=3000)
    status: TripStatus | None = None
    journey: SavedJourney | None = None

    @field_validator("title", "destination")
    @classmethod
    def clean_text_fields(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return " ".join(value.split())

    @field_validator("interests")
    @classmethod
    def unique_interests(cls, value: list[str] | None) -> list[str] | None:
        if value is not None and len(value) != len(set(value)):
            raise ValueError("Choose each interest only once.")
        return value

    @field_validator("budget_currency")
    @classmethod
    def normalise_currency(cls, value: str | None) -> str | None:
        return value.upper() if value is not None else None

    @field_validator("notes")
    @classmethod
    def clean_notes(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class TripResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    title: str
    destination: str
    status: TripStatus
    start_date: date | None
    end_date: date | None
    traveller_count: int
    pace: TripPace | None
    interests: list[str]
    budget_total: Decimal | None
    budget_currency: str
    notes: str | None
    journey: SavedJourney | None = None
    revision: int
    created_at: datetime
    updated_at: datetime


class TripListResponse(BaseModel):
    trips: list[TripResponse]
    total: int
