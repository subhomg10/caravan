import json
from urllib.parse import urlparse

import httpx
import pytest

from app.providers.google_places import (
    AUTOCOMPLETE_FIELD_MASK,
    PLACE_DETAILS_FIELD_MASK,
    DestinationProviderError,
    GooglePlacesAdapter,
    extract_address_context,
    normalise_place_details,
)


@pytest.mark.asyncio
async def test_autocomplete_uses_places_new_endpoint_session_and_field_mask():
    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["method"] = request.method
        captured["url"] = str(request.url)
        captured["headers"] = request.headers
        captured["body"] = json.loads(request.content.decode())
        return httpx.Response(
            200,
            json={
                "suggestions": [
                    {
                        "placePrediction": {
                            "placeId": "fixture-rome-place-id",
                            "text": {"text": "Rome, Italy"},
                            "structuredFormat": {
                                "mainText": {"text": "Rome"},
                                "secondaryText": {"text": "Italy"},
                            },
                            "types": ["locality", "political"],
                        }
                    }
                ]
            },
        )

    adapter = GooglePlacesAdapter("test-server-key", transport=httpx.MockTransport(handler))
    results = await adapter.autocomplete(
        query="Rome",
        language_code="en",
        session_token="session-123",
    )

    assert captured["method"] == "POST"
    assert urlparse(captured["url"]).path == "/v1/places:autocomplete"
    assert captured["headers"]["x-goog-api-key"] == "test-server-key"
    assert captured["headers"]["x-goog-fieldmask"] == AUTOCOMPLETE_FIELD_MASK
    assert captured["body"] == {
        "input": "Rome",
        "languageCode": "en",
        "sessionToken": "session-123",
        "includeQueryPredictions": False,
    }
    assert results == [
        {
            "place_id": "fixture-rome-place-id",
            "text": "Rome, Italy",
            "main_text": "Rome",
            "secondary_text": "Italy",
            "types": ["locality", "political"],
        }
    ]


@pytest.mark.asyncio
async def test_resolve_requests_only_selected_context_fields_and_session_token():
    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["headers"] = request.headers
        return httpx.Response(
            200,
            json={
                "id": "fixture-dubai-place-id",
                "displayName": {"text": "Dubai", "languageCode": "en"},
                "formattedAddress": "Dubai - United Arab Emirates",
                "location": {"latitude": 25.2048, "longitude": 55.2708},
                "addressComponents": [
                    {"longText": "Dubai", "shortText": "Dubai", "types": ["locality"]},
                    {"longText": "Dubai", "shortText": "DU", "types": ["administrative_area_level_1"]},
                    {"longText": "United Arab Emirates", "shortText": "AE", "types": ["country"]},
                ],
                "types": ["locality", "political"],
                "timeZone": {"id": "Asia/Dubai", "version": "fixture-tzdb"},
                "googleMapsUri": "https://maps.google.com/?q=Dubai",
            },
        )

    adapter = GooglePlacesAdapter("test-server-key", transport=httpx.MockTransport(handler))
    payload = await adapter.resolve(
        place_id="fixture-dubai-place-id",
        language_code="en",
        session_token="session-456",
    )
    assert urlparse(captured["url"]).path == "/v1/places/fixture-dubai-place-id"
    assert "sessionToken=session-456" in captured["url"]
    assert captured["headers"]["x-goog-fieldmask"] == PLACE_DETAILS_FIELD_MASK
    assert payload["timeZone"]["id"] == "Asia/Dubai"

    normalised = normalise_place_details(
        payload,
        requested_place_id="fixture-dubai-place-id",
        requested_language="en",
    )
    assert normalised["country"] == "United Arab Emirates"
    assert normalised["country_code"] == "AE"
    assert normalised["locality"] == "Dubai"
    assert normalised["timezone"] == "Asia/Dubai"
    assert normalised["coordinates"] == {"latitude": 25.2048, "longitude": 55.2708}


@pytest.mark.asyncio
async def test_resolve_allows_direct_place_details_without_autocomplete_session():
    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        return httpx.Response(200, json={"id": "persistent-place-id", "displayName": {"text": "A town"}})

    adapter = GooglePlacesAdapter("test-server-key", transport=httpx.MockTransport(handler))
    await adapter.resolve(place_id="persistent-place-id", language_code="en", session_token=None)
    assert "sessionToken" not in captured["url"]


@pytest.mark.asyncio
async def test_empty_google_suggestions_return_empty_list_not_invented_places():
    adapter = GooglePlacesAdapter(
        "test-server-key",
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json={"suggestions": []})),
    )
    assert await adapter.autocomplete(query="Xyznope", language_code="en", session_token="session") == []


@pytest.mark.asyncio
async def test_google_quota_error_is_mapped_to_safe_provider_error():
    adapter = GooglePlacesAdapter(
        "test-server-key",
        transport=httpx.MockTransport(
            lambda request: httpx.Response(429, json={"error": {"status": "RESOURCE_EXHAUSTED", "message": "private provider details"}})
        ),
    )
    with pytest.raises(DestinationProviderError) as error:
        await adapter.autocomplete(query="Rome", language_code="en", session_token="session")
    assert error.value.code == "destination_provider_quota_exceeded"
    assert "private provider details" not in error.value.message


def test_address_context_handles_international_component_shapes():
    result = extract_address_context(
        [
            {"longText": "Lazio", "types": ["administrative_area_level_1"]},
            {"longText": "Rome", "types": ["locality"]},
            {"longText": "Italy", "shortText": "IT", "types": ["country"]},
        ]
    )
    assert result == {
        "locality": "Rome",
        "region": "Lazio",
        "region_code": None,
        "country": "Italy",
        "country_code": "IT",
        "administrative_hierarchy": ["Lazio"],
    }


def test_address_context_flags_conflicting_regions():
    result = extract_address_context([
        {"shortText": "WB", "longText": "West Bengal", "types": ["administrative_area_level_1"]},
        {"shortText": "MH", "longText": "Maharashtra", "types": ["administrative_area_level_1"]},
        {"shortText": "IN", "longText": "India", "types": ["country"]},
    ])
    assert result["country_code"] == "IN"
    assert result["region"] is None
    assert result["region_code"] is None


def test_normaliser_does_not_invent_missing_coordinates_or_timezone():
    result = normalise_place_details(
        {"id": "place-with-no-context", "displayName": {"text": "Somewhere"}},
        requested_place_id="place-with-no-context",
        requested_language="en",
    )
    assert result["coordinates"] is None
    assert result["timezone"] is None
    assert result["locality"] is None

@pytest.mark.asyncio
@pytest.mark.parametrize(
    "query,country,country_code,locality,region,timezone_id,coordinates",
    [
        ("Siliguri, India", "India", "IN", "Siliguri", "West Bengal", "Asia/Kolkata", (26.7271, 88.3953)),
        ("Rome, Italy", "Italy", "IT", "Rome", "Lazio", "Europe/Rome", (41.9028, 12.4964)),
        ("Dubai, United Arab Emirates", "United Arab Emirates", "AE", "Dubai", "Dubai", "Asia/Dubai", (25.2048, 55.2708)),
        ("Ollantaytambo, Peru", "Peru", "PE", "Ollantaytambo", "Cusco", "America/Lima", (-13.258, -72.263)),
    ],
)
async def test_destination_adapter_passes_arbitrary_global_queries_without_a_city_allowlist(
    query, country, country_code, locality, region, timezone_id, coordinates
):
    """Mocked contract fixture: validates provider pass-through, not live coverage."""
    place_id = "fixture-place-id"
    observed = {"query": None}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            observed["query"] = json.loads(request.content.decode())["input"]
            return httpx.Response(
                200,
                json={
                    "suggestions": [
                        {
                            "placePrediction": {
                                "placeId": place_id,
                                "text": {"text": query},
                                "structuredFormat": {
                                    "mainText": {"text": locality},
                                    "secondaryText": {"text": f"{region}, {country}"},
                                },
                                "types": ["locality", "political"],
                            }
                        }
                    ]
                },
            )
        return httpx.Response(
            200,
            json={
                "id": place_id,
                "displayName": {"text": locality, "languageCode": "en"},
                "formattedAddress": query,
                "location": {"latitude": coordinates[0], "longitude": coordinates[1]},
                "addressComponents": [
                    {"longText": locality, "types": ["locality"]},
                    {"longText": region, "types": ["administrative_area_level_1"]},
                    {"longText": country, "shortText": country_code, "types": ["country"]},
                ],
                "timeZone": {"id": timezone_id},
            },
        )

    adapter = GooglePlacesAdapter("contract-test-key", transport=httpx.MockTransport(handler))
    session_token = "global-contract-session"
    suggestions = await adapter.autocomplete(
        query=query,
        language_code="en",
        session_token=session_token,
    )
    assert observed["query"] == query
    assert suggestions[0]["place_id"] == place_id
    raw_details = await adapter.resolve(
        place_id=place_id,
        language_code="en",
        session_token=session_token,
    )
    context = normalise_place_details(
        raw_details,
        requested_place_id=place_id,
        requested_language="en",
    )
    assert context["country"] == country
    assert context["country_code"] == country_code
    assert context["locality"] == locality
    assert context["region"] == region
    assert context["timezone"] == timezone_id
    assert context["coordinates"] == {"latitude": coordinates[0], "longitude": coordinates[1]}


def test_country_code_is_not_fabricated_from_country_name():
    result = extract_address_context(
        [{"longText": "Italy", "types": ["country"]}]
    )
    assert result["country"] == "Italy"
    assert result["country_code"] is None


def test_normaliser_rejects_non_numeric_or_non_finite_coordinates():
    for location in (
        {"latitude": "not-a-number", "longitude": 12.0},
        {"latitude": float("nan"), "longitude": 12.0},
        {"latitude": 91.0, "longitude": 12.0},
        {"latitude": 10.0, "longitude": float("inf")},
    ):
        result = normalise_place_details(
            {"id": "invalid-coordinates", "location": location},
            requested_place_id="invalid-coordinates",
            requested_language="en",
        )
        assert result["coordinates"] is None


@pytest.mark.asyncio
async def test_autocomplete_ignores_malformed_prediction_shape():
    adapter = GooglePlacesAdapter(
        "test-key",
        transport=httpx.MockTransport(
            lambda request: httpx.Response(
                200,
                json={
                    "suggestions": [
                        {"placePrediction": {"placeId": "id", "structuredFormat": "unexpected"}},
                        {"queryPrediction": {"text": {"text": "not a place selection"}}},
                    ]
                },
            )
        ),
    )
    results = await adapter.autocomplete(query="Example", language_code="en", session_token="session")
    assert results == []


@pytest.mark.asyncio
async def test_autocomplete_maps_network_errors_to_safe_provider_error():
    def raise_connection_error(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("private internal host detail", request=request)

    adapter = GooglePlacesAdapter("test-key", transport=httpx.MockTransport(raise_connection_error))
    with pytest.raises(DestinationProviderError) as error:
        await adapter.autocomplete(query="Example", language_code="en", session_token="session")
    assert error.value.code == "destination_provider_unavailable"
    assert "private internal host detail" not in error.value.message

@pytest.mark.asyncio
async def test_nearby_search_uses_places_new_endpoint_field_mask_and_server_key():
    from app.providers.google_places import NEARBY_SEARCH_FIELD_MASK

    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["method"] = request.method
        captured["url"] = str(request.url)
        captured["headers"] = request.headers
        captured["body"] = json.loads(request.content.decode())
        return httpx.Response(200, json={"places": [{"id": "fixture-place"}]})

    adapter = GooglePlacesAdapter("server-only-key", transport=httpx.MockTransport(handler))
    results = await adapter.search_nearby(
        latitude=26.7271,
        longitude=88.3953,
        included_types=["restaurant", "cafe"],
        radius_m=3000,
        max_results=20,
        language_code="en",
        rank_preference="DISTANCE",
    )
    assert captured["method"] == "POST"
    assert urlparse(captured["url"]).path == "/v1/places:searchNearby"
    assert captured["headers"]["x-goog-api-key"] == "server-only-key"
    assert captured["headers"]["x-goog-fieldmask"] == NEARBY_SEARCH_FIELD_MASK
    assert captured["body"]["includedTypes"] == ["restaurant", "cafe"]
    assert captured["body"]["locationRestriction"]["circle"]["radius"] == 3000.0
    assert captured["body"]["rankPreference"] == "DISTANCE"
    assert results == [{"id": "fixture-place"}]


@pytest.mark.asyncio
async def test_place_guide_details_uses_separate_field_mask_and_no_session_token():
    from app.providers.google_places import PLACE_GUIDE_DETAILS_FIELD_MASK

    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["headers"] = request.headers
        return httpx.Response(200, json={"id": "place/encoded-id", "displayName": {"text": "Test place"}})

    adapter = GooglePlacesAdapter("server-only-key", transport=httpx.MockTransport(handler))
    result = await adapter.get_place_details(place_id="place/encoded-id", language_code="en")
    assert urlparse(captured["url"]).path == "/v1/places/place%2Fencoded-id"
    assert captured["headers"]["x-goog-fieldmask"] == PLACE_GUIDE_DETAILS_FIELD_MASK
    assert "sessionToken" not in captured["url"]
    assert result["id"] == "place/encoded-id"


def test_provider_urls_only_allow_http_and_https_schemes():
    from app.providers.google_places import normalise_place_guide_details

    normalised = normalise_place_guide_details(
        {
            "id": "safe-place",
            "displayName": {"text": "Safe Place"},
            "websiteUri": "javascript:alert(1)",
            "googleMapsUri": "https://maps.google.com/?q=safe",
        },
        requested_place_id="safe-place",
    )
    assert normalised["website_uri"] is None
    assert normalised["google_maps_uri"] == "https://maps.google.com/?q=safe"


@pytest.mark.asyncio
async def test_autocomplete_rotates_to_next_key_after_auth_failure():
    observed_keys = []

    def handler(request: httpx.Request) -> httpx.Response:
        observed_keys.append(request.headers.get("x-goog-api-key"))
        if request.headers.get("x-goog-api-key") == "bad-key":
            return httpx.Response(403, json={"error": {"status": "PERMISSION_DENIED"}})
        return httpx.Response(200, json={"suggestions": []})

    adapter = GooglePlacesAdapter(
        ["bad-key", "working-key"],
        transport=httpx.MockTransport(handler),
    )
    results = await adapter.autocomplete(
        query="Kolkata",
        language_code="en",
        session_token="rotation-test",
    )
    assert results == []
    assert observed_keys == ["bad-key", "working-key"]
