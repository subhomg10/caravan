"""Curated discovery categories mapped to documented Google Places Table A types.

The category keys and copy belong to Caravan. The returned venue records do not:
those are fetched from Google on demand and are never persisted by this phase.
"""

from typing import Any

PLACE_CATEGORIES: tuple[dict[str, Any], ...] = (
    {
        "id": "food_drink",
        "label": "Food & drink",
        "description": "Places for a meal, a coffee or something sweet.",
        "icon": "✳",
        "google_types": ["restaurant", "cafe", "coffee_shop", "bakery", "tea_house"],
    },
    {
        "id": "sights",
        "label": "Things to see",
        "description": "Landmarks, culture, gardens and local sights.",
        "icon": "◉",
        "google_types": [
            "tourist_attraction",
            "museum",
            "art_gallery",
            "park",
            "historical_landmark",
            "monument",
            "hindu_temple",
            "church",
            "mosque",
            "synagogue",
            "zoo",
            "aquarium",
            "beach",
        ],
    },
    {
        "id": "essentials",
        "label": "Essentials",
        "description": "Pharmacies, hospitals, ATMs and everyday help.",
        "icon": "+",
        "google_types": [
            "pharmacy",
            "hospital",
            "atm",
            "bank",
            "police",
            "convenience_store",
            "gas_station",
            "public_bathroom",
        ],
    },
    {
        "id": "stays",
        "label": "Places to stay",
        "description": "Hotels, hostels and other accommodation.",
        "icon": "⌂",
        "google_types": [
            "hotel",
            "hostel",
            "guest_house",
            "resort_hotel",
            "motel",
            "bed_and_breakfast",
        ],
    },
    {
        "id": "shopping",
        "label": "Shopping",
        "description": "Markets, malls, groceries and useful shops.",
        "icon": "◇",
        "google_types": [
            "shopping_mall",
            "market",
            "supermarket",
            "grocery_store",
            "gift_shop",
            "clothing_store",
            "book_store",
        ],
    },
    {
        "id": "transport",
        "label": "Getting around",
        "description": "Airports, stations, bus stops, taxis and parking.",
        "icon": "↗",
        "google_types": [
            "airport",
            "bus_station",
            "bus_stop",
            "train_station",
            "subway_station",
            "taxi_stand",
            "parking",
            "ferry_terminal",
        ],
    },
)

CATEGORY_BY_ID = {str(item["id"]): item for item in PLACE_CATEGORIES}


def public_categories() -> list[dict[str, Any]]:
    """Return frontend-safe category metadata without provider internals."""
    return [
        {
            "id": item["id"],
            "label": item["label"],
            "description": item["description"],
            "icon": item["icon"],
        }
        for item in PLACE_CATEGORIES
    ]
