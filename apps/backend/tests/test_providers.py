def test_provider_status_does_not_expose_secrets(client):
    response = client.get("/api/v1/providers/status")
    assert response.status_code == 200
    payload = response.json()
    assert isinstance(payload["providers"], list)
    assert all("credentials_configured" in item for item in payload["providers"])
    assert "api_key" not in response.text.lower()


def test_routes_provider_reports_configuration_without_claiming_live_connectivity(client):
    response = client.get("/api/v1/providers/status")
    payload = response.json()
    routes = next(item for item in payload["providers"] if item["provider"] == "google_routes")
    from app.core.config import settings
    configured = bool(settings.google_maps_routes_key_pool)
    assert routes["adapter_state"] == ("live_adapter_configured" if configured else "not_configured")
    assert routes["credentials_configured"] is configured
