from functools import lru_cache
from pathlib import Path

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


REPOSITORY_ROOT = Path(__file__).resolve().parents[4]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=REPOSITORY_ROOT / ".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
        env_ignore_empty=True,
    )

    app_name: str = "Caravan API"
    app_env: str = "development"
    api_v1_prefix: str = "/api/v1"
    database_url: str = "sqlite:///./caravan_dev.db"
    redis_url: str | None = None
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"

    jwt_secret_key: str = "local-development-only-change-this-secret"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 60

    mock_mode: bool = False
    # Legacy single-key variables remain supported. The *_KEYS variables accept
    # comma- or semicolon-separated pools and are attempted in order.
    google_maps_server_key: str | None = None
    google_maps_server_keys: str | None = None
    google_maps_routes_key: str | None = None
    google_maps_routes_keys: str | None = None
    rail_estimate_distance_factor: float = Field(default=1.25, ge=1, le=3)
    rail_estimate_speed_kmh: int = Field(default=65, ge=20, le=350)
    rail_estimate_max_km: int = Field(default=2500, ge=100, le=5000)
    flight_estimate_speed_kmh: int = Field(default=750, ge=300, le=1000)
    flight_climb_and_descent_minutes: int = Field(default=20, ge=0, le=90)
    flight_domestic_check_in_minutes: int = Field(default=90, ge=0, le=240)
    flight_international_check_in_minutes: int = Field(default=180, ge=0, le=360)
    flight_airport_transfer_minutes: int = Field(default=45, ge=0, le=240)
    frankfurter_base_url: str = "https://api.frankfurter.dev/v2"
    gemini_api_key: str | None = None
    gemini_model: str = ""
    weatherapi_key: str | None = None
    openweather_api_key: str | None = None
    geoapify_api_key: str | None = None
    ticketmaster_api_key: str | None = None

    @staticmethod
    def _parse_key_pool(*values: str | None) -> list[str]:
        """Return de-duplicated API keys in configured priority order."""
        result: list[str] = []
        seen: set[str] = set()
        for value in values:
            if not value:
                continue
            for key in value.replace(";", ",").split(","):
                candidate = key.strip()
                if candidate and candidate not in seen:
                    seen.add(candidate)
                    result.append(candidate)
        return result

    @property
    def google_maps_server_key_pool(self) -> list[str]:
        return self._parse_key_pool(self.google_maps_server_keys, self.google_maps_server_key)

    @property
    def google_maps_routes_key_pool(self) -> list[str]:
        return self._parse_key_pool(
            self.google_maps_routes_keys,
            self.google_maps_routes_key,
            self.google_maps_server_keys,
            self.google_maps_server_key,
        )

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @model_validator(mode="after")
    def validate_production_secrets(self) -> "Settings":
        if self.app_env.lower() == "production":
            if (
                self.jwt_secret_key == "local-development-only-change-this-secret"
                or "replace-this" in self.jwt_secret_key.lower()
                or "development-secret" in self.jwt_secret_key.lower()
            ):
                raise ValueError("JWT_SECRET_KEY must be replaced with a unique random secret before production use.")
            if len(self.jwt_secret_key) < 32:
                raise ValueError("JWT_SECRET_KEY must contain at least 32 characters in production.")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
