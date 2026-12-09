"""Production-mode HTTP fixture host for the local release browser audit."""
import asyncio
import json
import re

import uvicorn

from app.core import intercity_journey, rate_limit
from app.main import app
from app.providers.gemini import GeminiAdapter
from app.providers.google_places import GooglePlacesAdapter
from app.routers import finance, maps, planner


CITIES = {
    "Siliguri": ("IN", "West Bengal", "WB", 26.73, 88.40, "Asia/Kolkata"),
    "Kolkata": ("IN", "West Bengal", "WB", 22.57, 88.36, "Asia/Kolkata"),
    "Darjeeling": ("IN", "West Bengal", "WB", 27.04, 88.26, "Asia/Kolkata"),
    "Gangtok": ("IN", "Sikkim", "SK", 27.33, 88.62, "Asia/Kolkata"),
    "Dehradun": ("IN", "Uttarakhand", "UK", 30.32, 78.03, "Asia/Kolkata"),
    "Delhi": ("IN", "Delhi", "DL", 28.61, 77.20, "Asia/Kolkata"),
    "Mumbai": ("IN", "Maharashtra", "MH", 19.08, 72.88, "Asia/Kolkata"),
    "Bengaluru": ("IN", "Karnataka", "KA", 12.97, 77.59, "Asia/Kolkata"),
    "Varanasi": ("IN", "Uttar Pradesh", "UP", 25.32, 82.99, "Asia/Kolkata"),
    "Kalimpong": ("IN", "West Bengal", "WB", 27.06, 88.47, "Asia/Kolkata"),
    "Tokyo": ("JP", "Tokyo", "13", 35.68, 139.69, "Asia/Tokyo"),
    "Paris": ("FR", "Île-de-France", "IDF", 48.85, 2.35, "Europe/Paris"),
    "London": ("GB", "England", "ENG", 51.50, -0.12, "Europe/London"),
    "Vietnam": ("VN", "Vietnam", "VN", 14.05, 108.28, "Asia/Ho_Chi_Minh"),
}


def place(identifier, name, kind, lat, lng):
    return {
        "id": identifier, "displayName": {"text": name}, "formattedAddress": name, "types": [kind], "primaryType": kind,
        "location": {"latitude": lat, "longitude": lng},
        "googleMapsUri": f"https://www.google.com/maps/search/?api=1&query={identifier}",
    }


VENUES = {
    f"Kolkata-museum-{index}": place(f"Kolkata-museum-{index}", f"Kolkata Museum {index}", "museum", 22.57 + index * 0.001, 88.36)
    for index in (1, 2)
}


async def autocomplete(self, *, query, **kwargs):
    if query == "Slow":
        await asyncio.sleep(1.5)
        query = "Siliguri"
    query = query.split(",")[0].lower()
    cities = [
        {"place_id": name, "text": f"{name}, {row[1]}", "main_text": name, "secondary_text": row[1], "types": ["locality"]}
        for name, row in CITIES.items() if name.lower().startswith(query)
    ]
    if not query.startswith("kolkata museum"):
        return cities
    return cities + [
        {"place_id": identifier, "text": name, "main_text": name, "secondary_text": "Kolkata", "types": ["museum"]}
        for identifier, row in VENUES.items() if (name := row["displayName"]["text"]).lower().startswith(query)
    ]


async def resolve(self, *, place_id, **kwargs):
    if place_id in VENUES:
        return VENUES[place_id]
    country, region, code, lat, lng, timezone = CITIES[place_id]
    return {
        **place(place_id, place_id, "locality", lat, lng),
        "types": ["country"] if place_id == "Vietnam" else ["locality"],
        "timeZone": {"id": timezone},
        "addressComponents": [
            {"types": ["country"], "shortText": country},
            {"types": ["administrative_area_level_1"], "longText": region, "shortText": code},
        ],
    }


async def nearby(self, *, latitude, longitude, included_types, **kwargs):
    city = "Hanoi" if (latitude, longitude) == (21.22, 105.80) else next(name for name, row in CITIES.items() if row[3:5] == (latitude, longitude))
    kind = included_types[0]
    if kind in {"airport", "international_airport", "train_station"}:
        return [place(f"{city}-{kind}", f"{city} {kind}", kind, latitude + 0.05, longitude + 0.02)]
    kind = "restaurant" if kind == "restaurant" else "museum"
    return [
        {**place(f"{city}-{kind}-{index}", f"{city} {kind} {index}", kind, latitude + index * 0.001, longitude),
         "priceLevel": "PRICE_LEVEL_FREE" if kind == "museum" else "PRICE_LEVEL_INEXPENSIVE"}
        for index in range(1, 12)
    ]


async def airports(self, area, country_code):
    assert (area, country_code) == ("Vietnam", "VN")
    return [{**place("hanoi-airport", "Noi Bai International Airport", "airport", 21.22, 105.80),
             "types": ["airport", "international_airport"],
             "addressComponents": [{"types": ["country"], "shortText": "VN"}]}]


async def routes(origin, destination, mode, *, rail_only=False):
    return {
        "origin": origin, "destination": destination, "mode": mode,
        "status": "computed", "provider": "google_routes",
        "distance_meters": (510000 if rail_only else 420000) if origin in CITIES and destination in CITIES else 1800,
        "duration_seconds": (18000 if rail_only else 22000) if origin in CITIES and destination in CITIES else 900,
        "encoded_polyline": "_p~iF~ps|U_ulLnnqC_mqNvxq`@",
        "origin_hub": f"{origin} station" if rail_only else None,
        "destination_hub": f"{destination} station" if rail_only else None,
        "google_maps_url": "https://www.google.com/maps/dir/?api=1&origin=fixture&destination=fixture",
    }


async def generate(self, *, user_text, **kwargs):
    if "Google Maps candidate places" in user_text:
        catalogue = json.loads(user_text.split("Google Maps candidate places (the only valid stop catalogue): ", 1)[1])
        sights = [row for row in catalogue if row["primary_type"] == "museum"]
        meals = [row for row in catalogue if row["primary_type"] == "restaurant"]
        day_count = int(re.search(r"Create a practical (\d+)-day", user_text).group(1))
        return json.dumps({"days": [
            {"day_number": day + 1, "title": f"Day {day + 1} highlights", "summary": "Fixture itinerary", "stops": [
                {"place_id": sights[day]["place_id"], "start_time": "10:00", "duration_minutes": 60, "category": "culture", "description": "Visit a museum"},
                {"place_id": meals[day]["place_id"], "start_time": "10:30", "duration_minutes": 45, "category": "food", "description": "Lunch break"},
            ]} for day in range(day_count)
        ]}), "audit-fixture"
    if "CURRENT TRIP" in user_text or "TRIP CONTEXT" in user_text or "USER MESSAGE" in user_text:
        return "The transport plan uses the mode and budget selected by the traveller.", "audit-fixture"
    if "Generate" in user_text or "plan" in user_text:
        return "Review your trip mode and budget in the planner.", "audit-fixture"
    return "Allow time for the railway transfer.", "audit-fixture"


async def currencies():
    return [{"currency": "INR", "name": "Indian Rupee"}, {"currency": "USD", "name": "US Dollar"}]


GooglePlacesAdapter.autocomplete = autocomplete
GooglePlacesAdapter.resolve = resolve
GooglePlacesAdapter.search_nearby = nearby
GooglePlacesAdapter.search_airports = airports
GeminiAdapter.generate = generate
planner.compute_route = maps.compute_route = intercity_journey.compute_route = routes
finance.list_currencies = currencies
rate_limit.AI_CHAT_LIMIT = 500  # Run the multi-scenario browser matrix inside one local quota window.

uvicorn.run(app, host="127.0.0.1", port=8087, log_level="warning")
