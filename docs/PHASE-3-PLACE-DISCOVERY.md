# Caravan Phase 3 — Local place discovery

**Scope:** real category-based nearby place search around a successfully resolved destination, plus on-demand details for a selected place.

## What is implemented

- Google Places API (New) Nearby Search adapter (`POST /places:searchNearby`).
- No country or city allowlist. The selected destination's returned coordinates are passed as the search centre.
- Six Caravan categories: Food & drink, Things to see, Essentials, Places to stay, Shopping, and Getting around.
- Category IDs map to documented Google Places Table A type values. The mapping is controlled by the backend rather than accepted as arbitrary client-supplied provider type filters.
- Search radius controls: 1 km, 3 km, 5 km and 10 km. The API accepts 500–10,000 metres.
- Result limit is capped at 20, matching the Nearby Search (New) endpoint's maximum.
- Popularity and nearest-first ranking options. Nearest-first is sorted using calculated great-circle distance for consistent display ordering.
- Approximate straight-line distance is shown only when both the centre and place coordinates are present. It is not a walking, driving, cycling or transit route.
- Place cards show only returned provider fields: name, address, category/type, approximate distance and a Google Maps link where the provider supplies a URI.
- Selecting a card loads an individual Place Details (New) response on demand. Rating, rating count, price level, current opening hours, website and national phone number appear only when the provider returns them.
- Loading, errors, empty results, attribution, response freshness and coverage caveats are explicit.
- All provider records are transient. No venue, rating, opening-hours or coordinate data is persisted or cached by Caravan.

## Category catalogue

| Caravan category ID | Display label | Provider types requested |
|---|---|---|
| `food_drink` | Food & drink | `restaurant`, `cafe`, `coffee_shop`, `bakery`, `tea_house` |
| `sights` | Things to see | `tourist_attraction`, `museum`, `art_gallery`, `park`, `historical_landmark`, `monument`, `hindu_temple`, `church`, `mosque`, `synagogue`, `zoo`, `aquarium`, `beach` |
| `essentials` | Essentials | `pharmacy`, `hospital`, `atm`, `bank`, `police`, `convenience_store`, `gas_station`, `public_bathroom` |
| `stays` | Places to stay | `hotel`, `hostel`, `guest_house`, `resort_hotel`, `motel`, `bed_and_breakfast` |
| `shopping` | Shopping | `shopping_mall`, `market`, `supermarket`, `grocery_store`, `gift_shop`, `clothing_store`, `book_store` |
| `transport` | Getting around | `airport`, `bus_station`, `bus_stop`, `train_station`, `subway_station`, `taxi_stand`, `parking`, `ferry_terminal` |

Google's supported type list can change. The mapping should be rechecked against the official [Places API (New) Place Types](https://developers.google.com/maps/documentation/places/web-service/place-types) reference before expanding categories.

## API endpoints

### `GET /api/v1/places/categories`

Returns Caravan's category IDs, labels, short descriptions and icons. This endpoint does not call Google and does not require a provider key.

### `GET /api/v1/places/nearby`

Query parameters:

| Parameter | Required | Validation / meaning |
|---|---|---|
| `latitude` | Yes | Centre latitude, -90 to 90 |
| `longitude` | Yes | Centre longitude, -180 to 180 |
| `category` | Yes | One of the six category IDs above |
| `radius_m` | No | 500–10,000 metres; default 3,000 |
| `max_results` | No | 1–20; default 20 |
| `language_code` | No | BCP-47 language tag; default `en` |
| `rank_preference` | No | `POPULARITY` or `DISTANCE`; default `POPULARITY` |

Example:

```http
GET /api/v1/places/nearby?latitude=26.7271&longitude=88.3953&category=food_drink&radius_m=3000&max_results=20&rank_preference=DISTANCE
```

Responses have `status: results` or `status: no_results`, the selected category, search centre, radius, provider timestamp, returned results and a coverage note. A no-results response means that this provider query returned no valid matching records; it does not establish that the area has no venues.

### `GET /api/v1/places/{place_id}`

Fetches one selected place by the provider place ID. The UI calls this only after the traveller opens a result. Returned optional fields include `rating`, `user_rating_count`, `price_level`, `opening_hours`, `website_uri` and `phone_number`.

## Provider field masks and billing awareness

Both Nearby Search and Place Details require an explicit field mask. The Nearby Search card response requests `id`, `displayName`, `formattedAddress`, `location`, `types`, `primaryType` and `googleMapsUri`. Some of these fields are classified as **Nearby Search Pro**, so the request is not represented as an Essentials-only call.

The selected-place details request is deliberately on-demand. It requests `rating`, `userRatingCount`, `priceLevel`, `currentOpeningHours`, `websiteUri` and `nationalPhoneNumber` in addition to basic identity/location fields. Google's current field table classifies these enrichment fields as **Place Details Enterprise**. Google bills a request at the highest applicable field-mask SKU; checking details therefore has a higher potential cost tier than merely looking at a place card. Review the current [Place Data Fields](https://developers.google.com/maps/documentation/places/web-service/data-fields) and [Places usage and billing](https://developers.google.com/maps/documentation/places/web-service/usage-and-billing) references and set quotas/budget alerts before enabling this for public traffic.

This phase makes no claim about exact per-request prices. Prices and applicable terms depend on the billing region, SKU, usage tiers and Google's current price list.

## Data handling, distance and attribution

- Provider results are not written to the database, Redis, browser storage or local storage.
- Browser requests use `cache: no-store`; the backend does not cache place-search or detail responses.
- The browser sends the coordinates it received from destination resolution. The API validates coordinate bounds. These values are used only for the active search request.
- Approximate distance is calculated using the Haversine great-circle formula between the resolved destination centre and a provider place location. It does not use street networks and must not be described as a route or travel time.
- `Google Maps` attribution is displayed alongside the provider-sourced content. External map links are opened only when Google returns a `googleMapsUri`.
- Do not copy provider content into a saved trip or another persistent store without reviewing the applicable Google Maps Platform terms and retention policy.

## Limits and honest boundaries

Implemented: categories, nearby results, radius/ranking controls, result cards, provider-sourced detail fields, empty/error states, Google Maps attribution, and outbound Maps links.

Not implemented in Phase 3: in-product map canvas/tiles, walking/cycling/driving/transit routes, travel-time estimates, photos, user reviews, review summaries, place recommendations generated by AI, opening-hours filtering, reservation/booking, saved places, offline lists, or country-level provider coverage scoring.

A Google Maps link is not an in-product map. An approximate distance is not a route. A missing rating or opening-hours field is not evidence that the place lacks ratings or is closed. Search results can vary with Google coverage, language, category classification, radius and result limit.

## Errors and empty states

| Condition | API behaviour | UI behaviour |
|---|---|---|
| Server key missing | `503 place_provider_not_configured` | Clear API key / Places API (New) setup message |
| Unsupported category | `422 unknown_place_category` | Validation error |
| Invalid coordinates/radius/result limit | `422` | API validation message |
| Provider no match | `200`, `status: no_results` | Quiet empty state with wider-radius/category suggestion |
| Provider timeout | `504 place_search_timeout` / `place_details_timeout` | Retry-oriented message |
| Provider quota/rate limit | `503 destination_provider_quota_exceeded` | Temporarily limited message |
| Provider auth/billing/restriction error | `503 destination_provider_configuration_error` | Google Cloud configuration guidance |
| Application per-IP limit | `429 destination_search_rate_limited` | Retry after the indicated window |

Provider error messages and credentials are not forwarded to the browser. Production use requires Redis for a shared per-IP limiter; the local process-only fallback is development-only.

## Live smoke test

Set `GOOGLE_MAPS_SERVER_KEY` in the environment and run from `apps/api`:

```powershell
python scripts/smoke_live_places.py --latitude 26.7271 --longitude 88.3953 --category food_drink
```

Pass coordinates for a location you intend to test. The script issues one potentially billable Nearby Search request and prints a limited summary; it does not write provider content to disk. It exits with `SKIP` when no server key is configured. The live smoke test has not been run in the current build environment.

## Test evidence

`docs/PHASE-3-TEST-REPORT.md` records the backend mock-contract tests and frontend syntax check. Mock tests verify adapter request shape, field masks, category mapping, API validation, result normalization, missing optional fields and safe errors. They do not prove live Google coverage or real billing configuration.
