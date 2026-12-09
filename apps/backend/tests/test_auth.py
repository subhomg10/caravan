def test_register_login_and_current_user(client):
    registration = client.post(
        "/api/v1/auth/register",
        json={"email": "  traveler@example.com ", "display_name": "  Alex Traveller ", "password": "a-very-secure-password"},
    )
    assert registration.status_code == 201
    data = registration.json()
    assert data["user"]["email"] == "traveler@example.com"
    assert data["user"]["display_name"] == "Alex Traveller"
    assert data["token_type"] == "bearer"

    login = client.post(
        "/api/v1/auth/login",
        json={"email": "traveler@example.com", "password": "a-very-secure-password"},
    )
    assert login.status_code == 200
    token = login.json()["access_token"]

    current = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert current.status_code == 200
    assert current.json()["email"] == "traveler@example.com"


def test_duplicate_registration_is_rejected(client):
    payload = {"email": "duplicate@example.com", "display_name": "Traveler", "password": "a-very-secure-password"}
    assert client.post("/api/v1/auth/register", json=payload).status_code == 201
    response = client.post("/api/v1/auth/register", json=payload)
    assert response.status_code == 409


def test_bad_password_is_rejected(client):
    payload = {"email": "nobody@example.com", "password": "not-the-password"}
    response = client.post("/api/v1/auth/login", json=payload)
    assert response.status_code == 401


def test_protected_endpoint_requires_bearer_token(client):
    response = client.get("/api/v1/auth/me")
    assert response.status_code == 401
