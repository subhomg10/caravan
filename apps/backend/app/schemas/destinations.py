from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class DestinationSuggestion(BaseModel):
    place_id: str
    text: str
    main_text: str
    secondary_text: str = ""
    types: list[str] = Field(default_factory=list)


class DestinationAutocompleteResponse(BaseModel):
    status: Literal["results", "no_results"]
    query: str
    provider: Literal["google_places"]
    attribution: str = "Google Maps"
    retrieved_at: str
    suggestions: list[DestinationSuggestion]


class DestinationResolveRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    place_id: str = Field(min_length=1, max_length=512)
    session_token: str | None = Field(default=None, min_length=1, max_length=36, pattern=r"^[A-Za-z0-9_-]+$")
    language_code: str = Field(default="en", min_length=2, max_length=35)

    @field_validator("language_code")
    @classmethod
    def validate_language_code(cls, value: str) -> str:
        # Accept common BCP-47 tags while rejecting empty or malformed values.
        import re

        if not re.fullmatch(r"[A-Za-z]{2,3}(?:-[A-Za-z0-9]{2,8})*", value):
            raise ValueError("language_code must be a valid BCP-47 language tag")
        return value


class CapabilityStatus(BaseModel):
    status: Literal["available", "unavailable", "not_implemented", "not_checked"]
    source: str | None = None
    note: str | None = None


class DestinationCapabilities(BaseModel):
    destination_resolution: CapabilityStatus
    coordinates: CapabilityStatus
    local_time_zone: CapabilityStatus
    place_discovery: CapabilityStatus
    routing: CapabilityStatus
    public_transit: CapabilityStatus
    weather: CapabilityStatus
    events: CapabilityStatus


class DestinationContext(BaseModel):
    place_id: str
    display_name: str
    formatted_address: str | None = None
    coordinates: dict[str, float] | None = None
    locality: str | None = None
    region: str | None = None
    region_code: str | None = None
    country: str | None = None
    country_code: str | None = None
    administrative_hierarchy: list[str] = Field(default_factory=list)
    timezone: str | None = None
    timezone_version: str | None = None
    language_hint: str
    place_types: list[str] = Field(default_factory=list)
    google_maps_uri: str | None = None
    source: Literal["Google Maps"]
    provider: Literal["google_places"]
    retrieved_at: str
    capabilities: DestinationCapabilities
    coverage_note: str


class DestinationProviderStatus(BaseModel):
    configured: bool
    adapter_state: Literal["live_adapter_configured", "not_configured"]
    provider: Literal["google_places"]
    capabilities: list[str]
