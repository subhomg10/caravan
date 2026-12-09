import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.routers.destinations import get_destination_provider


class FakeDestinationProvider:
    async def autocomplete(self, *, query: str, language_code: str, session_token: str):
        if query.casefold() == "none":
            return []
        return [
            {
                "place_id": "fixture-rome-id",
                "text": "Rome, Italy",
                "main_text": "Rome",
                "secondary_text": "Italy",
                "types": ["locality", "political"],
            }
        ]

    async def resolve(self, *, place_id: str, language_code: str, session_token: str | None):
        assert place_id == "fixture-rome-id"
        return {
            "id": place_id,
            "displayName": {"text": "Rome", "languageCode": "en"},
            "formattedAddress": "Rome, Italy",
            "location": {"latitude": 41.9028, "longitude": 12.4964},
            "addressComponents": [
                {"longText": "Rome", "types": ["locality"]},
                {"longText": "Lazio", "types": ["administrative_area_level_1"]},
                {"longText": "Italy", "shortText": "IT", "types": ["country"]},
            ],
            "types": ["locality", "political"],
            "timeZone": {"id": "Europe/Rome", "version": "fixture-tzdb"},
        }


@pytest.fixture()
def client_with_provider():
    app.dependency_overrides[get_destination_provider] = lambda: FakeDestinationProvider()
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.clear()


def test_destination_autocomplete_returns_provider_predictions(client_with_provider):
    response = client_with_provider.get(
        "/api/v1/destinations/autocomplete",
        params={"query": "Rome", "language_code": "en", "session_token": "test-session"},
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "results"
    assert payload["provider"] == "google_places"
    assert payload["attribution"] == "Google Maps"
    assert payload["suggestions"][0]["main_text"] == "Rome"


def test_destination_autocomplete_preserves_no_results_as_no_results(client_with_provider):
    response = client_with_provider.get(
        "/api/v1/destinations/autocomplete",
        params={"query": "none", "language_code": "en", "session_token": "test-session"},
    )
    assert response.status_code == 200
    assert response.json()["status"] == "no_results"
    assert response.json()["suggestions"] == []


def test_destination_resolve_returns_country_timezone_and_honest_capabilities(client_with_provider):
    response = client_with_provider.post(
        "/api/v1/destinations/resolve",
        json={"place_id": "fixture-rome-id", "language_code": "en", "session_token": "test-session"},
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["display_name"] == "Rome"
    assert payload["country"] == "Italy"
    assert payload["country_code"] == "IT"
    assert payload["timezone"] == "Europe/Rome"
    assert payload["coordinates"] == {"latitude": 41.9028, "longitude": 12.4964}
    assert payload["capabilities"]["destination_resolution"]["status"] == "available"
    assert payload["capabilities"]["routing"]["status"] == "not_implemented"
    assert payload["capabilities"]["public_transit"]["status"] == "not_checked"
    assert "provider coverage varies" in payload["coverage_note"]


def test_search_requires_two_characters_and_session_token(client_with_provider):
    response = client_with_provider.get("/api/v1/destinations/autocomplete", params={"query": "R", "session_token": "x"})
    assert response.status_code == 422
    response = client_with_provider.get("/api/v1/destinations/autocomplete", params={"query": "Rome"})
    assert response.status_code == 422


def test_unconfigured_provider_returns_setup_error():
    app.dependency_overrides[get_destination_provider] = lambda: None
    with TestClient(app) as client:
        response = client.get(
            "/api/v1/destinations/autocomplete",
            params={"query": "Rome", "language_code": "en", "session_token": "session"},
        )
    app.dependency_overrides.clear()
    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "destination_provider_not_configured"


def test_resolve_allows_refresh_without_an_old_session_token(client_with_provider):
    response = client_with_provider.post(
        "/api/v1/destinations/resolve",
        json={"place_id": "fixture-rome-id", "language_code": "en"},
    )
    assert response.status_code == 200


def test_invalid_language_code_is_rejected(client_with_provider):
    response = client_with_provider.post(
        "/api/v1/destinations/resolve",
        json={"place_id": "fixture-rome-id", "language_code": "en/../../bad"},
    )
    assert response.status_code == 422


def test_invalid_autocomplete_language_code_is_rejected(client_with_provider):
    response = client_with_provider.get(
        "/api/v1/destinations/autocomplete",
        params={"query": "Rome", "language_code": "en/../../bad", "session_token": "test-session"},
    )
    assert response.status_code == 422


def test_destination_autocomplete_rate_limit_is_enforced(client_with_provider, monkeypatch):
    from app.core import rate_limit

    rate_limit._LOCAL_COUNTS.clear()
    monkeypatch.setattr(rate_limit, "DESTINATION_SEARCH_LIMIT", 2)
    params = {"query": "Rome", "language_code": "en", "session_token": "test-session"}
    assert client_with_provider.get("/api/v1/destinations/autocomplete", params=params).status_code == 200
    assert client_with_provider.get("/api/v1/destinations/autocomplete", params=params).status_code == 200
    limited = client_with_provider.get("/api/v1/destinations/autocomplete", params=params)
    assert limited.status_code == 429
    assert limited.json()["detail"]["code"] == "destination_search_rate_limited"
    rate_limit._LOCAL_COUNTS.clear()


def test_autocomplete_rejects_session_tokens_outside_google_format(client_with_provider):
    params = {"query": "Rome", "language_code": "en", "session_token": "bad token with spaces"}
    response = client_with_provider.get("/api/v1/destinations/autocomplete", params=params)
    assert response.status_code == 422


def test_resolve_rejects_session_tokens_longer_than_google_limit(client_with_provider):
    response = client_with_provider.post(
        "/api/v1/destinations/resolve",
        json={"place_id": "fixture-rome-id", "session_token": "x" * 37},
    )
    assert response.status_code == 422
