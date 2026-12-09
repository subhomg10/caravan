from app.core.config import settings
from app.providers.contracts import ProviderStatus


def provider_statuses() -> list[ProviderStatus]:
    """Report adapter availability without exposing credentials or claiming coverage."""
    google_configured = bool(settings.google_maps_server_key_pool)
    providers = [
        (
            "google_places",
            ("destination_autocomplete", "destination_resolution", "nearby_place_search", "place_details"),
            True,
            google_configured,
            "live_adapter_configured" if google_configured else "not_configured",
        ),
        (
            "google_routes",
            ("walking_routes", "cycling_routes", "driving_routes", "public_transit"),
            True,
            bool(settings.google_maps_routes_key_pool),
            "live_adapter_configured" if settings.google_maps_routes_key_pool else "not_configured",
        ),
        ("gemini", ("ai_assistance", "structured_itinerary_drafts"), True, bool(settings.gemini_api_key), "live_adapter_configured" if settings.gemini_api_key else "not_configured"),
        ("openweather", ("current_weather", "five_day_forecasts"), True, bool(settings.openweather_api_key), "live_adapter_configured" if settings.openweather_api_key else "not_configured"),
        ("weatherapi", ("weather_forecasts",), True, bool(settings.weatherapi_key), "live_adapter_configured" if settings.weatherapi_key else "not_configured"),
        ("geoapify", ("city_geocoding", "local_place_discovery"), True, bool(settings.geoapify_api_key), "live_adapter_configured" if settings.geoapify_api_key else "not_configured"),
        ("ticketmaster", ("events",), True, bool(settings.ticketmaster_api_key), "live_adapter_configured" if settings.ticketmaster_api_key else "not_configured"),
        ("frankfurter", ("reference_exchange_rates",), False, None, "live_adapter_available"),
    ]
    return [
        ProviderStatus(
            provider=name,
            capabilities=capabilities,
            credentials_required=credentials_required,
            credentials_configured=credentials_configured,
            adapter_state=adapter_state,
        )
        for name, capabilities, credentials_required, credentials_configured, adapter_state in providers
    ]
