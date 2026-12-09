# Caravan Phase 2 — Global destination search

> Historical phase note: this document records the Phase 2 boundary at the time that slice was built. Phase 3 has since implemented category-based nearby discovery; see [Phase 3 place discovery](PHASE-3-PLACE-DISCOVERY.md).

**Scope:** global destination autocomplete, place disambiguation, canonical context resolution, and a truthful capability profile.

## What is implemented

- Google Places API (New) adapter using its server-side Autocomplete (New) endpoint.
- Google Place Details (New) lookup after the traveller selects a suggestion.
- Global free-text search. No supported-city list, country whitelist, or destination-specific branches exist.
- Up to five provider suggestions, each showing a primary name and its secondary locality/region/country text where Google returns it.
- One browser-generated UUID session token reused across autocomplete keystrokes and passed to the selected Place Details call. The API validates Google’s documented URL-safe token format and 36-character maximum.
- User-specified language hint, defaulting to the browser language.
- Canonical result context: place ID, display name, formatted address, coordinates, locality, region, country, country code, administrative hierarchy, time-zone identifier, language hint, Google Maps URI and source timestamp.
- Capability statuses distinguish what the provider actually returned from features scheduled for later phases.
- Empty results remain empty results. Provider failures are mapped to explicit API errors; no synthetic place results are inserted.
- The UI displays Google Maps attribution adjacent to Google-provided place content.

## API endpoints

### `GET /api/v1/destinations/autocomplete`

Query parameters:

| Parameter | Required | Meaning |
|---|---|---|
| `query` | Yes | Destination text, 2–200 characters |
| `session_token` | Yes | Client-generated token shared by the autocomplete session |
| `language_code` | No | BCP-47 language tag, default `en` |

Successful responses return `status: results` or `status: no_results` and a `suggestions` array. The endpoint uses `cache: no-store` behaviour at the web client and does not cache provider responses in the API.

### `POST /api/v1/destinations/resolve`

Example request:

```json
{
  "place_id": "provider-returned-place-id",
  "session_token": "the-same-session-token-used-for-autocomplete",
  "language_code": "en"
}
```

`session_token` is optional for a later direct refresh of a place ID. It is included for the immediate selection that completes an autocomplete session.

The response includes `coordinates`, `locality`, `region`, `country`, `country_code`, `administrative_hierarchy`, `timezone`, `language_hint`, provenance and `capabilities`.

## Capability profile semantics

The capability object intentionally does not claim that destination resolution proves the whole destination is covered.

| Capability | Phase 2 behaviour |
|---|---|
| Destination resolution | `available` only after Google returns selected-place details |
| Coordinates | `available` only if valid coordinates are returned |
| Local time zone | `available` only if a time-zone ID is returned |
| Place discovery | `not_implemented` in the Phase 2 snapshot; implemented in Phase 3 when valid coordinates are returned |
| Routing | `not_implemented` — Phase 6 |
| Public transit | `not_checked` — no local feed discovery is implemented yet |
| Weather | `not_implemented` — Phase 9 |
| Events | `not_implemented` — Phase 9 |

This phase has not created a per-country coverage database. The response records what happened for the selected place and explicitly avoids extrapolating a provider result into a claim about a country's other services.

## Configure the live provider

1. Open Google Cloud Console and select the Caravan project.
2. Enable **Places API (New)**.
3. Ensure billing is active and set quota/budget alerts.
4. Create or use the restricted server-side key. Restrict it to Places API (New) and applicable server/network controls.
5. Add it to the repository root `.env`:

```env
GOOGLE_MAPS_SERVER_KEY=your_server_key
```

6. Restart the FastAPI backend.
7. Check `GET http://127.0.0.1:8000/api/v1/providers/status`.
8. Search a destination from the homepage. The browser never receives the server key.

The browser-side Google Maps key is not needed for Phase 2; map rendering is a later phase.

### Billing note

The adapter uses a narrow field mask for autocomplete. Place Details requests `displayName`, `timeZone` and `googleMapsUri` in addition to Essentials fields. Google's current Place Details field documentation classifies those fields as **Place Details Pro** fields. Check the current SKU prices and billing configuration in Google Cloud before using the live endpoint; the extra context is requested to satisfy Caravan's canonical destination and local-time-zone requirements.

Autocomplete session tokens are passed across input requests and the selected Place Details request to group them as one session. The frontend debounces typing by 320 ms. Do not call every provider for every keystroke.

## Data handling and attribution

- Provider content is returned directly for the current UI interaction; this phase does not persist provider responses or cache them in Redis, browser storage, session storage or the database.
- The selected Google Place ID is the stable external reference. Later trip persistence must continue respecting Google Maps Platform terms.
- Coordinates appear in the selected destination view but are not stored by Phase 2.
- `cache: no-store` is applied in the browser fetches.
- The UI includes visible `Google Maps` attribution next to Google-sourced content. This text form is supported by Google's attribution documentation where the logo cannot be used or space is constrained.
- A future map integration must use a map rendering arrangement permitted by the applicable provider terms; do not mix Google Maps content with an unrelated map renderer without confirming policy compliance.

## Error and empty states

| Condition | API behaviour | UI behaviour |
|---|---|---|
| Key missing | `503 destination_provider_not_configured` | Explains which environment variable and API to configure |
| Invalid request | `422` | Shows provider-safe validation message |
| Place ID no longer resolves | `404 destination_not_found` | Invites another search/selection |
| Provider quota/rate limit | `503 destination_provider_quota_exceeded` | Says search is temporarily limited |
| Provider auth/billing/restriction error | `503 destination_provider_configuration_error` | Identifies the likely Google Cloud setup checks |
| Provider timeout | `504 destination_provider_timeout` | Retry message |
| No suggestions | `200`, `status: no_results`, empty array | Says the provider returned no matches; does not claim that the destination has no attractions |

Raw Google error messages are not passed through to the browser. API keys are never returned in responses or logs. The application rate limit returns `429 destination_search_rate_limited` with a `Retry-After` header. The local in-memory fallback is only for development; production requires a working Redis connection. Configure trusted proxy/client-IP handling at the deployment boundary before relying on IP-based limits behind a reverse proxy.

## Tests

Backend tests use HTTPX MockTransport and dependency injection to verify:

- Google Places Autocomplete (New) request URL, field mask, language and session token.
- Place Details (New) request path, field mask and optional session token.
- Place response normalization and international address component extraction.
- Empty suggestions remain empty.
- Provider quota failures are mapped without exposing raw provider messages.
- Missing credentials return an explicit setup error.
- Coordinates and time zones are not invented when missing.
- Capability statuses do not overclaim later-phase functionality.
- Per-client request limiting and the provider-not-configured state.
- Malformed provider payloads and invalid/non-finite coordinates are rejected or represented as missing rather than crashing or being invented.

These are contract and application tests using simulated provider responses. They are not live coverage tests against Google. The multi-destination contract fixtures prove that the adapter passes arbitrary names through without a city allowlist; they do not prove Google's live result quality in those destinations.

For an opt-in, real, potentially billable provider smoke test, set `GOOGLE_MAPS_SERVER_KEY` in the environment and run from `apps/api`:

```powershell
python scripts/smoke_live_destinations.py
```

It tests Siliguri (India), Rome (Italy), Dubai (UAE), and Ollantaytambo (Peru), printing only the current result summary. A no-match or missing coordinate is reported as a coverage gap, not as proof that the destination has no attractions and not as a transport/API connectivity failure. The script does not write provider data to disk. Run it only after checking quotas and billing; it issues billable Autocomplete and Place Details requests.

## Explicit Phase 2 boundaries

Not implemented in this phase: category-based local POI discovery, routes, maps, transit-feed resolution, weather, events, itinerary persistence, saved trips, per-country coverage history, fallback providers, and offline caching. These remain in the roadmap and are not simulated with sample/live-looking data.
