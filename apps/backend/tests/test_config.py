import pytest
from pydantic import ValidationError

from app.core.config import Settings


def test_production_rejects_example_jwt_secret() -> None:
    with pytest.raises(ValidationError):
        Settings(
            app_env="production",
            jwt_secret_key="replace-this-with-a-long-random-development-secret-before-deployment",
        )


def test_production_accepts_long_non_placeholder_jwt_secret() -> None:
    settings = Settings(
        app_env="production",
        jwt_secret_key="x" * 64,
    )
    assert settings.app_env == "production"


def test_google_maps_key_pools_parse_delimiters_and_deduplicate() -> None:
    settings = Settings(
        google_maps_server_key="legacy-server",
        google_maps_server_keys="primary, fallback; legacy-server",
        google_maps_routes_key="legacy-routes",
        google_maps_routes_keys="routes-primary; routes-fallback",
    )
    assert settings.google_maps_server_key_pool == ["primary", "fallback", "legacy-server"]
    assert settings.google_maps_routes_key_pool == [
        "routes-primary", "routes-fallback", "legacy-routes", "primary", "fallback", "legacy-server"
    ]
