from __future__ import annotations

import json
from typing import Any

import httpx

from app.core.config import settings


class GeminiProviderError(RuntimeError):
    def __init__(self, code: str, message: str, http_status: int = 502):
        super().__init__(message)
        self.code = code
        self.message = message
        self.http_status = http_status


class GeminiAdapter:
    """Small server-side REST adapter for Gemini generateContent."""

    def __init__(self, api_key: str | None = None, model: str | None = None):
        self.api_key = api_key if api_key is not None else settings.gemini_api_key
        self.model = model or settings.gemini_model or "gemini-3.1-flash-lite"

    async def generate(
        self,
        *,
        system_instruction: str,
        user_text: str,
        response_schema: dict[str, Any] | None = None,
        temperature: float = 0.35,
        max_output_tokens: int = 8192,
    ) -> tuple[str, str | None]:
        if not self.api_key:
            raise GeminiProviderError(
                "gemini_not_configured",
                "AI assistance is not configured yet. Add GEMINI_API_KEY to the private root .env file.",
                503,
            )

        generation_config: dict[str, Any] = {
            "temperature": temperature,
            "maxOutputTokens": max_output_tokens,
        }
        if response_schema:
            generation_config["responseMimeType"] = "application/json"
            generation_config["responseSchema"] = response_schema

        body = {
            "systemInstruction": {"parts": [{"text": system_instruction}]},
            "contents": [{"role": "user", "parts": [{"text": user_text}]}],
            "generationConfig": generation_config,
        }
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent"
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(60.0, connect=10.0)) as client:
                response = await client.post(
                    url,
                    headers={"Content-Type": "application/json", "X-goog-api-key": self.api_key},
                    json=body,
                )
        except httpx.TimeoutException as error:
            raise GeminiProviderError("gemini_timeout", "Gemini did not respond in time. Please try again.", 504) from error
        except httpx.RequestError as error:
            raise GeminiProviderError("gemini_unreachable", "Gemini could not be reached from the API server.", 502) from error

        if response.status_code >= 400:
            status_map = {
                400: ("gemini_bad_request", "Gemini rejected the request. Check the model and request configuration."),
                401: ("gemini_auth_failed", "Gemini did not accept the configured API key."),
                403: ("gemini_access_denied", "The configured Gemini key does not have permission to use this model."),
                404: ("gemini_model_unavailable", "The configured Gemini model is not available for this API key."),
                429: ("gemini_rate_limited", "Gemini rate limits were reached. Please wait and try again."),
            }
            code, message = status_map.get(
                response.status_code,
                ("gemini_provider_error", "Gemini returned an unexpected error."),
            )
            http_status = 429 if response.status_code == 429 else (503 if response.status_code in {401, 403, 404} else 502)
            raise GeminiProviderError(code, message, http_status)

        try:
            payload = response.json()
            parts = payload["candidates"][0]["content"]["parts"]
            text = "".join(part.get("text", "") for part in parts)
            model_version = payload.get("modelVersion")
        except (ValueError, KeyError, IndexError, TypeError) as error:
            raise GeminiProviderError("gemini_invalid_response", "Gemini returned an unreadable response.", 502) from error
        if not text.strip():
            raise GeminiProviderError("gemini_empty_response", "Gemini returned an empty response. Please try again.", 502)
        return text.strip(), model_version


def parse_json_response(text: str) -> dict[str, Any]:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.split("\n", 1)[-1]
        if cleaned.endswith("```"):
            cleaned = cleaned[:-3]
    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError as error:
        raise GeminiProviderError("gemini_invalid_json", "Gemini's itinerary response could not be parsed. Try generating it again.", 502) from error
    if not isinstance(parsed, dict):
        raise GeminiProviderError("gemini_invalid_json", "Gemini returned an unexpected itinerary structure.", 502)
    return parsed
