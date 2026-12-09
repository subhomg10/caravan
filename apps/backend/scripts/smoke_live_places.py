"""Opt-in Google Places Nearby Search smoke check.

Example:
  python scripts/smoke_live_places.py --latitude 26.7271 --longitude 88.3953 --category food_drink

This issues a live, potentially billable request. It prints a small summary and
never writes Google Places content to disk.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

REPOSITORY_ROOT = Path(__file__).resolve().parents[3]
load_dotenv(REPOSITORY_ROOT / ".env")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.providers.google_places import GooglePlacesAdapter, normalise_nearby_place
from app.providers.place_catalog import CATEGORY_BY_ID


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Smoke-test Google Places Nearby Search (New).")
    parser.add_argument("--latitude", type=float, required=True, help="Latitude of the test search centre")
    parser.add_argument("--longitude", type=float, required=True, help="Longitude of the test search centre")
    parser.add_argument("--category", choices=sorted(CATEGORY_BY_ID), default="food_drink")
    parser.add_argument("--radius-m", type=int, choices=[1000, 3000, 5000, 10000], default=3000)
    return parser.parse_args()


async def main() -> int:
    args = parse_args()
    api_key = os.getenv("GOOGLE_MAPS_SERVER_KEY", "").strip()
    if not api_key:
        print("SKIP: GOOGLE_MAPS_SERVER_KEY is not configured in the environment.")
        return 2
    if not -90 <= args.latitude <= 90 or not -180 <= args.longitude <= 180:
        print("ERROR: Latitude must be between -90 and 90 and longitude between -180 and 180.")
        return 2

    category = CATEGORY_BY_ID[args.category]
    adapter = GooglePlacesAdapter(api_key)
    try:
        raw_results = await adapter.search_nearby(
            latitude=args.latitude,
            longitude=args.longitude,
            included_types=list(category["google_types"]),
            radius_m=args.radius_m,
            max_results=10,
            language_code="en",
            rank_preference="DISTANCE",
        )
    except Exception as error:  # provider error is printed through its safe message only
        message = getattr(error, "message", "The provider request failed.")
        code = getattr(error, "code", "place_smoke_test_failed")
        print(f"FAIL: {code}: {message}")
        return 1

    normalised = [
        item for raw in raw_results
        if (item := normalise_nearby_place(raw, center_lat=args.latitude, center_lng=args.longitude)) is not None
    ]
    print(f"PASS: Google Places Nearby Search returned {len(normalised)} valid result(s) for {args.category}.")
    for item in normalised[:5]:
        distance = f"{item['distance_m']} m" if item["distance_m"] is not None else "distance unavailable"
        print(f"- {item['display_name']} · {distance}")
    if not normalised:
        print("Coverage note: the provider returned no valid matching records for this search centre/category.")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
