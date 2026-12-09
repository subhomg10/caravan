from app.core.security import hash_password, verify_password

import httpx
import pytest


def test_password_hash_is_salted_and_verifiable():
    password = "correct-horse-battery-staple"
    first_hash = hash_password(password)
    second_hash = hash_password(password)

    assert password not in first_hash
    assert first_hash != second_hash
    assert verify_password(password, first_hash) is True
    assert verify_password("wrong-password", first_hash) is False


@pytest.mark.asyncio
async def test_outbound_provider_credentials_are_not_logged(caplog):
    caplog.set_level("INFO")
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json={}))
    async with httpx.AsyncClient(transport=transport) as client:
        response = await client.get("https://example.invalid/", params={"apiKey": "private-audit-test-key"})
    assert response.status_code == 200
    assert "private-audit-test-key" not in caplog.text


def test_planner_and_assistant_responses_are_not_cached(client):
    for path in ("/api/v1/planner/generate", "/api/v1/assistant/chat"):
        response = client.post(path, json={})
        assert response.headers["Cache-Control"] == "no-store"
