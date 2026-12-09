from datetime import date


def register(client, email="trip-owner@example.com"):
    response = client.post(
        "/api/v1/auth/register",
        json={"email": email, "display_name": "Trip Owner", "password": "a-very-secure-password"},
    )
    assert response.status_code == 201
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def create_payload(**overrides):
    payload = {
        "destination": "  Kyoto, Japan  ",
        "start_date": "2027-04-10",
        "end_date": "2027-04-15",
        "traveller_count": 2,
        "pace": "balanced",
        "interests": ["food", "culture", "photography"],
        "budget_total": "1250.00",
        "budget_currency": "usd",
        "notes": "  A few quiet mornings.  ",
    }
    payload.update(overrides)
    return payload


def test_trip_endpoints_require_authentication(client):
    assert client.get("/api/v1/trips").status_code == 401
    assert client.post("/api/v1/trips", json=create_payload()).status_code == 401


def test_create_trip_persists_traveller_input_and_trip_preferences(client):
    headers = register(client)
    response = client.post("/api/v1/trips", headers=headers, json=create_payload())
    assert response.status_code == 201
    trip = response.json()
    assert trip["title"] == "A trip to Kyoto, Japan"
    assert trip["destination"] == "Kyoto, Japan"
    assert trip["traveller_count"] == 2
    assert trip["pace"] == "balanced"
    assert trip["interests"] == ["food", "culture", "photography"]
    assert trip["budget_total"] == "1250.00"
    assert trip["budget_currency"] == "USD"
    assert trip["notes"] == "A few quiet mornings."
    assert trip["revision"] == 1

    detail = client.get(f"/api/v1/trips/{trip['id']}", headers=headers)
    assert detail.status_code == 200
    assert detail.json()["destination"] == "Kyoto, Japan"


def test_saved_journey_mode_persists_and_rejects_an_over_budget_mode_change(client):
    headers = register(client)
    trip = client.post("/api/v1/trips", headers=headers, json=create_payload()).json()
    url = f"/api/v1/trips/{trip['id']}"
    assert client.get(url, headers=headers).json()["journey"] is None
    transport_budget = {"total_amount": "1250", "currency": "USD", "categories": [{"category": "transport", "planned_amount": "700"}]}
    assert client.put(f"{url}/budget", headers=headers, json=transport_budget).status_code == 200
    assert client.post(f"{url}/bookings", headers=headers, json={"label": "Existing train booking", "category": "train"}).status_code == 201
    journey = {
        "intercity_mode": "train", "travel_mode": "walk", "origin_place_id": "origin-id",
        "destination_place_id": "destination-id", "quote_currency": "USD", "intercity_by_mode": {
            "train": {"low": "700", "typical": "700", "high": "700"},
            "flight": {"low": "1200", "typical": "1200", "high": "1200"},
        },
    }
    response = client.patch(url, headers=headers, json={"journey": journey})
    assert response.status_code == 200, response.text
    saved = client.get(url, headers=headers).json()
    assert saved["journey"] == journey
    assert client.get(f"{url}/budget", headers=headers).json()["planning_budget"]["known_planned_spend"] == "700.00"
    refused = client.patch(url, headers=headers, json={"journey": {**journey, "intercity_mode": "flight"}})
    assert refused.status_code == 409
    assert refused.json()["detail"]["code"] == "budget_infeasible"
    latest = client.get(url, headers=headers).json()
    assert latest["journey"]["intercity_mode"] == "train"
    assert latest["revision"] == saved["revision"]
    assert client.get(f"{url}/bookings", headers=headers).json()["bookings"][0]["label"] == "Existing train booking"


def test_create_trip_supports_no_dates_or_budget(client):
    headers = register(client)
    response = client.post(
        "/api/v1/trips",
        headers=headers,
        json={"destination": "Lisbon", "budget_total": None},
    )
    assert response.status_code == 201
    trip = response.json()
    assert trip["start_date"] is None
    assert trip["end_date"] is None
    assert trip["budget_total"] is None
    assert trip["traveller_count"] == 1
    assert trip["pace"] == "balanced"


def test_create_trip_rejects_incomplete_or_reversed_dates(client):
    headers = register(client)
    incomplete = client.post(
        "/api/v1/trips", headers=headers,
        json={"destination": "Osaka", "start_date": "2027-04-10"},
    )
    assert incomplete.status_code == 422

    reversed_dates = client.post(
        "/api/v1/trips", headers=headers,
        json={"destination": "Osaka", "start_date": "2027-04-15", "end_date": "2027-04-10"},
    )
    assert reversed_dates.status_code == 422


def test_list_trips_is_scoped_to_current_user(client):
    owner_headers = register(client, "owner-one@example.com")
    other_headers = register(client, "owner-two@example.com")
    created = client.post("/api/v1/trips", headers=owner_headers, json=create_payload())
    assert created.status_code == 201

    owner_list = client.get("/api/v1/trips", headers=owner_headers)
    other_list = client.get("/api/v1/trips", headers=other_headers)
    assert owner_list.status_code == 200
    assert owner_list.json()["total"] == 1
    assert other_list.status_code == 200
    assert other_list.json()["total"] == 0


def test_trip_update_increments_revision_and_records_changes(client):
    headers = register(client)
    created = client.post("/api/v1/trips", headers=headers, json=create_payload())
    trip_id = created.json()["id"]

    updated = client.patch(
        f"/api/v1/trips/{trip_id}",
        headers=headers,
        json={"title": "Kyoto, slowly", "traveller_count": 3, "status": "planned"},
    )
    assert updated.status_code == 200
    assert updated.json()["title"] == "Kyoto, slowly"
    assert updated.json()["traveller_count"] == 3
    assert updated.json()["status"] == "planned"
    assert updated.json()["revision"] == 2


def test_trip_update_rejects_partial_date_pair(client):
    headers = register(client)
    created = client.post("/api/v1/trips", headers=headers, json=create_payload())
    response = client.patch(
        f"/api/v1/trips/{created.json()['id']}",
        headers=headers,
        json={"start_date": None},
    )
    assert response.status_code == 422


def test_trip_is_not_visible_to_another_user(client):
    owner_headers = register(client, "trip-private@example.com")
    other_headers = register(client, "not-the-owner@example.com")
    created = client.post("/api/v1/trips", headers=owner_headers, json=create_payload())
    trip_id = created.json()["id"]

    response = client.get(f"/api/v1/trips/{trip_id}", headers=other_headers)
    assert response.status_code == 404


def test_trip_update_changes_destination_as_user_input(client):
    headers = register(client)
    created = client.post("/api/v1/trips", headers=headers, json=create_payload())
    response = client.patch(
        f"/api/v1/trips/{created.json()['id']}",
        headers=headers,
        json={"destination": "Nara, Japan"},
    )
    assert response.status_code == 200
    assert response.json()["destination"] == "Nara, Japan"


def test_generated_trip_title_respects_storage_limit(client):
    headers = register(client)
    destination = "A" * 180
    response = client.post("/api/v1/trips", headers=headers, json={"destination": destination})
    assert response.status_code == 201
    assert len(response.json()["title"]) == 160
    assert response.json()["destination"] == destination


def test_trip_update_rejects_clearing_required_preferences(client):
    headers = register(client)
    created = client.post("/api/v1/trips", headers=headers, json=create_payload())
    trip_id = created.json()["id"]

    traveller_response = client.patch(
        f"/api/v1/trips/{trip_id}", headers=headers, json={"traveller_count": None}
    )
    interests_response = client.patch(
        f"/api/v1/trips/{trip_id}", headers=headers, json={"interests": None}
    )
    assert traveller_response.status_code == 422
    assert interests_response.status_code == 422
