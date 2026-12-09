from datetime import date
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, Field, field_validator, model_validator


Interest = Literal["food", "culture", "history", "nature", "adventure", "shopping", "art", "photography", "relaxation", "nightlife", "family"]
Pace = Literal["relaxed", "balanced", "packed"]
TravelMode = Literal["drive", "walk", "bicycle", "transit"]
IntercityMode = Literal["road", "train", "flight"]
PlaceId = Annotated[str, Field(min_length=1, max_length=512)]
Money = Annotated[Decimal, Field(ge=0, max_digits=12, decimal_places=2)]
ExchangeRate = Annotated[Decimal, Field(gt=0, max_digits=14, decimal_places=8)]


class JourneyPlaces(BaseModel):
    origin_place_id: PlaceId
    destination_place_id: PlaceId


class JourneyRequest(JourneyPlaces):
    intercity_mode: IntercityMode


class JourneyBudgetRequest(JourneyPlaces):
    budget_currency: str = Field(default="INR", pattern=r"(?i)^[A-Z]{3}$")
    assumed_inr_rate: ExchangeRate | None = None

    @field_validator("budget_currency")
    @classmethod
    def uppercase_currency(cls, value: str) -> str:
        return value.upper()


class CostRange(BaseModel):
    low: Money
    typical: Money
    high: Money

    @model_validator(mode="after")
    def validate_order(self):
        if not self.low <= self.typical <= self.high:
            raise ValueError("Enter cost estimates in low, typical, high order.")
        return self


class PlannerCosts(BaseModel):
    intercity: CostRange | None = None
    intercity_by_mode: dict[IntercityMode, CostRange] = Field(default_factory=dict, max_length=3)
    # Kept for older clients. A quote cannot implicitly change the journey mode.
    intercity_alternatives: dict[TravelMode, CostRange] = Field(default_factory=dict, max_length=4)
    room_night: CostRange | None = None
    lodging_alternatives: dict[Annotated[str, Field(min_length=1, max_length=100)], CostRange] = Field(default_factory=dict, max_length=6)
    room_count: int = Field(default=1, ge=1, le=20)
    meals_person_day: CostRange | None = None
    local_group_day: CostRange | None = None
    activity_person: CostRange | None = None
    other_group: CostRange | None = None
    activity_quotes: dict[PlaceId, CostRange] = Field(default_factory=dict, max_length=50)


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
    intercity_mode: IntercityMode | None = None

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


class PlannerGenerateRequest(JourneyBudgetRequest):
    destination_label: str = Field(min_length=2, max_length=200)
    origin: str = Field(min_length=2, max_length=300)
    start_date: date
    end_date: date
    traveller_count: int = Field(default=1, ge=1, le=20)
    pace: Pace = "balanced"
    interests: list[Interest] = Field(default_factory=list, max_length=11)
    budget_total: Decimal = Field(gt=0, max_digits=14, decimal_places=2)
    travel_mode: TravelMode = "drive"
    intercity_mode: IntercityMode
    extra_preferences: str | None = Field(default=None, max_length=1500)
    costs: PlannerCosts = Field(default_factory=PlannerCosts)
    must_visit_place_ids: list[PlaceId] = Field(default_factory=list, max_length=20)
    excluded_place_ids: list[PlaceId] = Field(default_factory=list, max_length=20)

    @field_validator("destination_label", "origin")
    @classmethod
    def clean_text(cls, value: str) -> str:
        return " ".join(value.split())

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
