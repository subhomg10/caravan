from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query

from app.core.rate_limit import limit_ai_requests, limit_destination_search
from app.providers.gemini import GeminiAdapter, GeminiProviderError, parse_json_response
from app.providers.geoapify import (
    GeoapifyProviderError,
    public_categories,
    resolve_locality,
    search_local_places,
)

router = APIRouter(prefix="/local", tags=["local city discovery"])


def _raise_provider_error(error: GeoapifyProviderError) -> None:
    raise HTTPException(status_code=error.http_status, detail={"code": error.code, "message": error.message}) from error


@router.get("/categories")
def list_local_categories() -> dict[str, Any]:
    return {"categories": public_categories()}


@router.get("/resolve")
async def resolve_city(
    query: str = Query(min_length=2, max_length=120),
    _rate_limit: None = Depends(limit_destination_search),
) -> dict[str, Any]:
    try:
        return await resolve_locality(query.strip())
    except GeoapifyProviderError as error:
        _raise_provider_error(error)


@router.get("/nearby")
async def nearby_local_places(
    latitude: float = Query(ge=-90, le=90),
    longitude: float = Query(ge=-180, le=180),
    category: str = Query(min_length=3, max_length=24, pattern=r"^[a-z_]+$"),
    radius_m: int = Query(default=5000, ge=500, le=20000),
    limit: int = Query(default=24, ge=1, le=40),
    language: str = Query(default="en", min_length=2, max_length=12),
    _rate_limit: None = Depends(limit_destination_search),
) -> dict[str, Any]:
    try:
        return await search_local_places(
            latitude=latitude,
            longitude=longitude,
            category=category,
            radius_m=radius_m,
            limit=limit,
            language=language,
        )
    except GeoapifyProviderError as error:
        _raise_provider_error(error)


@router.get("/culture")
async def local_culture_notes(
    city: str = Query(min_length=2, max_length=100),
    region: str = Query(default="", max_length=100),
    country: str = Query(default="", max_length=100),
    _rate_limit: None = Depends(limit_ai_requests),
) -> dict[str, Any]:
    """Generate a compact, clearly labelled cultural and food overview for a city."""
    adapter = GeminiAdapter()
    schema = {
        "type": "OBJECT",
        "properties": {
            "culture": {"type": "STRING"},
            "foods": {"type": "ARRAY", "items": {"type": "STRING"}},
            "local_note": {"type": "STRING"},
        },
        "required": ["culture", "foods", "local_note"],
    }
    place = ", ".join(part for part in (city.strip(), region.strip(), country.strip()) if part)
    try:
        raw_text, model_version = await adapter.generate(
            system_instruction=(
                "You are a careful local travel editor. Give concise, useful, culturally respectful travel context. "
                "Only include food or customs that are reasonably established for this exact place. "
                "Do not invent festivals, local dishes, traditions, etiquette rules, or claims. If uncertain, say so briefly. "
                "Write plain English; culture 1-2 short sentences, foods 3-5 short item names, local_note one practical sentence."
            ),
            user_text=f"Prepare quick travel notes for {place}. Mention a distinctive local culture or everyday character, 3-5 foods travellers may encounter, and one respectful practical note. Avoid stereotypes.",
            response_schema=schema,
            temperature=0.2,
            max_output_tokens=420,
        )
        result = parse_json_response(raw_text)
        culture = str(result.get("culture", "")).strip()[:420]
        foods_raw = result.get("foods", [])
        foods = [str(item).strip()[:90] for item in foods_raw if isinstance(item, str) and item.strip()][:5] if isinstance(foods_raw, list) else []
        local_note = str(result.get("local_note", "")).strip()[:260]
        if not culture or not foods:
            raise GeminiProviderError("culture_notes_incomplete", "The culture guide returned incomplete notes. Please try again.", 502)
        return {
            "city": city, "region": region or None, "country": country or None,
            "culture": culture, "foods": foods, "local_note": local_note,
            "provider": "gemini", "model_version": model_version,
            "notice": "AI-generated travel background. Menus, customs and local recommendations vary; verify details locally.",
        }
    except GeminiProviderError as error:
        raise HTTPException(status_code=error.http_status, detail={"code": error.code, "message": error.message}) from error
