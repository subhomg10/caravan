"""Opt-in live smoke test for the configured Google Places API key.

Run from apps/api after installing requirements:
    python scripts/smoke_live_destinations.py

This issues real billable provider requests. It does not write returned provider
content to disk. Use it only after configuring GOOGLE_MAPS_SERVER_KEY and billing.
"""

import asyncio
import os
import sys
import uuid
from pathlib import Path

from dotenv import load_dotenv

REPOSITORY_ROOT = Path(__file__).resolve().parents[3]
load_dotenv(REPOSITORY_ROOT / ".env")

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.providers.google_places import GooglePlacesAdapter, normalise_place_details  # noqa: E402

TEST_DESTINATIONS = [
    "Siliguri, India",
    "Rome, Italy",
    "Dubai, United Arab Emirates",
    "Ollantaytambo, Peru",  # smaller-town example; results still depend on live provider coverage
]


async def main() -> int:
    api_key = os.getenv("GOOGLE_MAPS_SERVER_KEY", "").strip()
    if not api_key:
        print("SKIP: GOOGLE_MAPS_SERVER_KEY is not configured in the environment.")
        return 2

    provider = GooglePlacesAdapter(api_key)
    request_failures = False
    coverage_gaps: list[str] = []
    for query in TEST_DESTINATIONS:
        token = str(uuid.uuid4())
        print(f"\n[{query}]")
        try:
            suggestions = await provider.autocomplete(
                query=query,
                language_code="en",
                session_token=token,
            )
            if not suggestions:
                print("NO MATCH: Google Places returned no prediction for this query; this is a provider coverage outcome, not proof the destination has no places.")
                coverage_gaps.append(query)
                continue
            selected = suggestions[0]
            details = await provider.resolve(
                place_id=selected["place_id"],
                language_code="en",
                session_token=token,
            )
            resolved = normalise_place_details(
                details,
                requested_place_id=selected["place_id"],
                requested_language="en",
            )
            print(f"Resolved: {resolved['display_name']}")
            print(f"Address: {resolved['formatted_address'] or 'not returned'}")
            print(f"Country: {resolved['country'] or 'not returned'} ({resolved['country_code'] or 'no code'})")
            print(f"Coordinates: {resolved['coordinates'] or 'not returned'}")
            print(f"Time zone: {resolved['timezone'] or 'not returned'}")
            if not resolved["coordinates"]:
                print("PARTIAL: the place resolved, but coordinates were not returned; the app should surface that capability gap.")
                coverage_gaps.append(f"{query}: coordinates not returned")
        except Exception as exc:  # noqa: BLE001 - smoke script should report, not hide, the failure
            print(f"FAILED: {type(exc).__name__}: {exc}")
            request_failures = True

    if coverage_gaps:
        print("\nCoverage gaps (not a product failure by themselves): " + ", ".join(coverage_gaps))
    if request_failures:
        print("\nLIVE PROVIDER CONNECTIVITY TEST: FAIL — inspect the errors above.")
        return 1
    print("\nLIVE PROVIDER CONNECTIVITY TEST: PASS — requests completed; inspect per-destination results for actual coverage.")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
