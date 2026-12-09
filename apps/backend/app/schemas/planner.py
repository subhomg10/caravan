from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator


Interest = Literal["food", "culture", "history", "nature", "adventure", "shopping", "art", "photography", "relaxation", "nightlife", "family"]
Pace = Literal["relaxed", "balanced", "packed"]
TravelMode = Literal["drive", "walk", "bicycle", "transit"]


class DestinationRecommendationRequest(BaseModel):
    origin_place_id: str = Field(min_length=1, max_length=512)
    origin_label: str = Field(min_length=2, max_length=200)
    start_date: date
    end_date: date
    traveller_count: int = Field(default=1, ge=1, le=20)
    pace: Pace = "balanced"
    interests: list[Interest] = Field(default_factory=list, max_length=11)
    budget_total: Decimal | None = Field(default=None, gt=0, max_digits=14, decimal_places=2)
    budget_currency: str = Field(default="INR", min_length=3, max_length=3, pattern=r"(?i)^[A-Z]{3}$")
    travel_mode: TravelMode = "drive"

    @field_validator("origin_label")
    @classmethod
    def clean_origin_label(cls, value: str) -> str:
        return " ".join(value.split())

    @field_validator("budget_currency")
    @classmethod
    def uppercase_currency(cls, value: str) -> str:
        return value.upper()

    @field_validator("interests")
    @classmethod
    def unique_interests(cls, value: list[str]) -> list[str]:
        if len(value) != len(set(value)):
            raise ValueError("Choose each interest only once.")
        return value

    @model_validator(mode="after")
    def validate_dates(self):
        if self.end_date < self.start_date:
            raise ValueError("End date must be on or after the start date.")
        if (self.end_date - self.start_date).days > 13:
            raise ValueError("Destination suggestions support trips up to 14 days.")
        return self


class PlannerGenerateRequest(BaseModel):
    destination_place_id: str = Field(min_length=1, max_length=512)
    destination_label: str = Field(min_length=2, max_length=200)
    origin: str = Field(min_length=2, max_length=300)
    start_date: date
    end_date: date
    traveller_count: int = Field(default=1, ge=1, le=20)
    pace: Pace = "balanced"
    interests: list[Interest] = Field(default_factory=list, max_length=11)
    budget_total: Decimal | None = Field(default=None, gt=0, max_digits=14, decimal_places=2)
    budget_currency: str = Field(default="INR", min_length=3, max_length=3, pattern=r"(?i)^[A-Z]{3}$")
    travel_mode: TravelMode = "drive"
    extra_preferences: str | None = Field(default=None, max_length=1500)

    @field_validator("destination_label", "origin")
    @classmethod
    def clean_text(cls, value: str) -> str:
        return " ".join(value.split())

    @field_validator("budget_currency")
    @classmethod
    def uppercase_currency(cls, value: str) -> str:
        return value.upper()

    @field_validator("interests")
    @classmethod
    def unique_interests(cls, value: list[str]) -> list[str]:
        if len(value) != len(set(value)):
            raise ValueError("Choose each interest only once.")
        return value

    @model_validator(mode="after")
    def validate_dates(self):
        if self.end_date < self.start_date:
            raise ValueError("End date must be on or after the start date.")
        if (self.end_date - self.start_date).days > 13:
            raise ValueError("Caravan currently plans trips up to 14 days.")
        return self
