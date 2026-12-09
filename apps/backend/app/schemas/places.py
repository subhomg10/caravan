from typing import Literal

from pydantic import BaseModel, Field


class PlaceCategory(BaseModel):
    id: str
    label: str
    description: str
    icon: str


class PlaceCategoryList(BaseModel):
    categories: list[PlaceCategory]


class NearbyPlace(BaseModel):
    place_id: str
    display_name: str
    formatted_address: str | None = None
    coordinates: dict[str, float] | None = None
    primary_type: str | None = None
    types: list[str] = Field(default_factory=list)
    google_maps_uri: str | None = None
    distance_m: int | None = None
    rating: float | None = None
    user_rating_count: int | None = None
    price_level: str | None = None
    website_uri: str | None = None


class NearbyPlacesResponse(BaseModel):
    status: Literal["results", "no_results"]
    category: str
    center: dict[str, float]
    radius_m: int
    rank_preference: Literal["POPULARITY", "DISTANCE"]
    provider: Literal["google_places"]
    attribution: str = "Google Maps"
    retrieved_at: str
    results: list[NearbyPlace]
    coverage_note: str


class PlaceOpeningHours(BaseModel):
    open_now: bool | None = None
    weekday_descriptions: list[str] = Field(default_factory=list)


class PlaceDetails(BaseModel):
    place_id: str
    display_name: str
    formatted_address: str | None = None
    coordinates: dict[str, float] | None = None
    primary_type: str | None = None
    types: list[str] = Field(default_factory=list)
    rating: float | None = None
    user_rating_count: int | None = None
    price_level: str | None = None
    opening_hours: PlaceOpeningHours | None = None
    website_uri: str | None = None
    phone_number: str | None = None
    google_maps_uri: str | None = None
    provider: Literal["google_places"]
    attribution: str = "Google Maps"
    retrieved_at: str
    coverage_note: str
