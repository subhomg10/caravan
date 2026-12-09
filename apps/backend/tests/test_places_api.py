from app.main import app
from app.routers.places import get_places_provider


class FakePlacesProvider:
    def __init__(self):
        self.last_search = None

    async def search_nearby(self, **kwargs):
        self.last_search = kwargs
        if kwargs["included_types"] == ["tourist_attraction", "museum", "art_gallery", "park", "historical_landmark", "monument", "hindu_temple", "church", "mosque", "synagogue", "zoo", "aquarium", "beach"]:
            return []
        return [
            {
                "id": "fixture-far-place",
                "displayName": {"text": "Far cafe"},
                "formattedAddress": "Far Road",
                "location": {"latitude": 26.73, "longitude": 88.40},
                "primaryType": "cafe",
                "types": ["cafe", "food"],
                "googleMapsUri": "https://maps.google.com/?q=far",
            },
            {
                "id": "fixture-near-place",
                "displayName": {"text": "Near cafe"},
                "formattedAddress": "Near Road",
                "location": {"latitude": 26.728, "longitude": 88.396},
                "primaryType": "coffee_shop",
                "types": ["coffee_shop", "food"],
                "googleMapsUri": "https://maps.google.com/?q=near",
            },
        ]

    async def get_place_details(self, *, place_id, language_code):
        assert place_id == "fixture-near-place"
        assert language_code == "en"
        return {
            "id": place_id,
            "displayName": {"text": "Near cafe", "languageCode": "en"},
            "formattedAddress": "Near Road, Siliguri",
            "location": {"latitude": 26.728, "longitude": 88.396},
            "primaryType": "coffee_shop",
            "types": ["coffee_shop", "food"],
            "rating": 4.4,
            "userRatingCount": 321,
            "priceLevel": "PRICE_LEVEL_INEXPENSIVE",
            "currentOpeningHours": {
                "openNow": True,
                "weekdayDescriptions": ["Monday: 9:00 AM – 8:00 PM"],
            },
            "websiteUri": "https://example.invalid",
            "nationalPhoneNumber": "+91 00000 00000",
            "googleMapsUri": "https://maps.google.com/?q=near",
        }


def setup_provider():
    provider = FakePlacesProvider()
    app.dependency_overrides[get_places_provider] = lambda: provider
    return provider


def teardown_provider():
    app.dependency_overrides.clear()


def test_place_categories_return_only_public_category_metadata():
    from fastapi.testclient import TestClient

    setup_provider()
    try:
        with TestClient(app) as client:
            response = client.get("/api/v1/places/categories")
        assert response.status_code == 200
        payload = response.json()
        ids = [item["id"] for item in payload["categories"]]
        assert ids == ["food_drink", "sights", "essentials", "stays", "shopping", "transport"]
        assert "google_types" not in payload["categories"][0]
    finally:
        teardown_provider()


def test_nearby_search_passes_center_category_and_returns_straight_line_distance():
    from fastapi.testclient import TestClient

    provider = setup_provider()
    try:
        with TestClient(app) as client:
            response = client.get(
                "/api/v1/places/nearby",
                params={
                    "latitude": 26.7271,
                    "longitude": 88.3953,
                    "category": "food_drink",
                    "radius_m": 2000,
                    "rank_preference": "DISTANCE",
                },
            )
        assert response.status_code == 200
        payload = response.json()
        assert payload["status"] == "results"
        assert provider.last_search["included_types"] == ["restaurant", "cafe", "coffee_shop", "bakery", "tea_house"]
        assert provider.last_search["radius_m"] == 2000
        assert payload["results"][0]["place_id"] == "fixture-near-place"
        assert payload["results"][0]["distance_m"] < payload["results"][1]["distance_m"]
        assert "straight-line" in payload["coverage_note"]
        assert payload["attribution"] == "Google Maps"
    finally:
        teardown_provider()


def test_nearby_search_rejects_unknown_category_and_out_of_range_coordinates():
    from fastapi.testclient import TestClient

    setup_provider()
    try:
        with TestClient(app) as client:
            unknown = client.get(
                "/api/v1/places/nearby",
                params={"latitude": 0, "longitude": 0, "category": "made_up"},
            )
            invalid = client.get(
                "/api/v1/places/nearby",
                params={"latitude": 91, "longitude": 0, "category": "food_drink"},
            )
        assert unknown.status_code == 422
        assert unknown.json()["detail"]["code"] == "unknown_place_category"
        assert invalid.status_code == 422
    finally:
        teardown_provider()


def test_nearby_search_preserves_empty_results():
    from fastapi.testclient import TestClient

    setup_provider()
    try:
        with TestClient(app) as client:
            response = client.get(
                "/api/v1/places/nearby",
                params={"latitude": 0, "longitude": 0, "category": "sights"},
            )
        assert response.status_code == 200
        assert response.json()["status"] == "no_results"
        assert response.json()["results"] == []
    finally:
        teardown_provider()


def test_place_details_returns_only_observed_provider_fields():
    from fastapi.testclient import TestClient

    setup_provider()
    try:
        with TestClient(app) as client:
            response = client.get("/api/v1/places/fixture-near-place", params={"language_code": "en"})
        assert response.status_code == 200
        payload = response.json()
        assert payload["display_name"] == "Near cafe"
        assert payload["rating"] == 4.4
        assert payload["user_rating_count"] == 321
        assert payload["opening_hours"]["open_now"] is True
        assert payload["opening_hours"]["weekday_descriptions"] == ["Monday: 9:00 AM – 8:00 PM"]
        assert payload["website_uri"] == "https://example.invalid"
        assert payload["provider"] == "google_places"
    finally:
        teardown_provider()


def test_place_details_does_not_infer_absent_rating_or_opening_hours():
    from fastapi.testclient import TestClient

    class SparseProvider(FakePlacesProvider):
        async def get_place_details(self, *, place_id, language_code):
            return {"id": place_id, "displayName": {"text": "A place"}}

    app.dependency_overrides[get_places_provider] = SparseProvider
    try:
        with TestClient(app) as client:
            response = client.get("/api/v1/places/any-id")
        assert response.status_code == 200
        payload = response.json()
        assert payload["rating"] is None
        assert payload["user_rating_count"] is None
        assert payload["opening_hours"] is None
        assert payload["coordinates"] is None
    finally:
        teardown_provider()


def test_places_provider_missing_key_returns_clear_setup_error():
    from fastapi.testclient import TestClient

    app.dependency_overrides[get_places_provider] = lambda: None
    try:
        with TestClient(app) as client:
            response = client.get(
                "/api/v1/places/nearby",
                params={"latitude": 0, "longitude": 0, "category": "food_drink"},
            )
        assert response.status_code == 503
        assert response.json()["detail"]["code"] == "place_provider_not_configured"
    finally:
        teardown_provider()


def test_provider_content_responses_are_not_cacheable():
    from fastapi.testclient import TestClient

    setup_provider()
    try:
        with TestClient(app) as client:
            response = client.get(
                "/api/v1/places/nearby",
                params={"latitude": 26.7271, "longitude": 88.3953, "category": "food_drink"},
            )
        assert response.status_code == 200
        assert response.headers["cache-control"] == "no-store"
    finally:
        teardown_provider()
