# Caravan provider credentials

## Preconfigured in this handover

The private root `.env` contains the Gemini, WeatherAPI, OpenWeather, Geoapify and Google Maps values supplied for this local handover. The web app's `apps/web/.env.local` contains the local API base URL and the browser-side Maps JavaScript key. Values are not repeated in this document or in test output.

| Provider | Environment variable | Used for | Handover state |
|---|---|---|---|
| Gemini | `GEMINI_API_KEY` | AI itinerary drafts and Ask Caravan | Configured; live call could not be verified from this build network. |
| Gemini model | `GEMINI_MODEL` | Gemini model selection | Set to `gemini-3.1-flash-lite` as requested. |
| OpenWeather | `OPENWEATHER_API_KEY` | Current conditions and five-day / three-hour forecasts | Configured; preferred weather adapter, with WeatherAPI fallback. Live call not verified here. |
| WeatherAPI | `WEATHERAPI_KEY` | Forecasts and weather alerts | Configured; used as fallback when OpenWeather is unavailable. Live call not verified here. |
| Geoapify | `GEOAPIFY_API_KEY` | City geocoding and local point-of-interest discovery | Configured; live call could not be verified from this build network. |
| Frankfurter | `FRANKFURTER_BASE_URL` | Currency reference rates | Configured; no API key required; live call could not be verified from this build network. |
| Google Places | `GOOGLE_MAPS_SERVER_KEY` | Destination autocomplete/resolution and nearby places | Configured with the supplied Google Maps key. |
| Google Routes | `GOOGLE_MAPS_ROUTES_KEY` | Route distance, duration and encoded polyline | Configured with the supplied Google Maps key. |
| Google Maps JavaScript | `NEXT_PUBLIC_GOOGLE_MAPS_BROWSER_KEY` | Browser map rendering | Configured with the same supplied Google Maps key for local testing. This value is public in the browser bundle. |
| Ticketmaster | `TICKETMASTER_API_KEY` | Event discovery | Not supplied; event search returns a clear not-configured state. |

## Google Maps key requirements

Enable these APIs in the Google Cloud project associated with the supplied key and make sure billing is active: **Places API (New)**, **Routes API**, and **Maps JavaScript API**. The application has separate environment-variable locations for server and browser use.

**Important credential limitation:** Google recommends separate keys for server-side web services and browser-side Maps JavaScript. Server-side web-service keys should use IP-address application restrictions; browser keys should use HTTP-referrer restrictions. A single key cannot use both application-restriction types simultaneously. The same supplied key is duplicated into the three local variables only to make the current local setup attempt all features without requiring source-code edits. It will work in both contexts only if the key's current restrictions permit both. Do not publish or deploy this shared-key setup. Before public deployment, create a server key restricted to the required Places API (New) and Routes API services and the server's IP address, plus a separate browser key restricted to the Maps JavaScript API and approved website referrers.

Google's guidance: [API security best practices](https://developers.google.com/maps/api-security-best-practices), [Maps Platform FAQ](https://developers.google.com/maps/faq), [Places API key setup](https://developers.google.com/maps/documentation/places/web-service/get-api-key), and [Routes API key setup](https://developers.google.com/maps/documentation/routes/get-api-key).

## Gemini and WeatherAPI

The Gemini adapter calls the REST `generateContent` endpoint with `GEMINI_API_KEY` and `GEMINI_MODEL`. The configured model is `gemini-3.1-flash-lite`. The key/model combination still needs a live provider request to confirm availability and permissions.

WeatherAPI calls `forecast.json`. The available forecast horizon and alerts depend on the account plan.

## Ticketmaster

To enable event discovery, create a Ticketmaster Discovery API app and place its key in the root `.env` as `TICKETMASTER_API_KEY`. No fake events are shown when it is missing.

## Local verification commands

From `apps/api`, run the provider smoke test:

```powershell
.venv\Scripts\python.exe scripts\smoke_providers.py
```

Google Places destination smoke test (live and potentially billable):

```powershell
.venv\Scripts\python.exe scripts\smoke_live_destinations.py
```

Google Places nearby search (live and potentially billable):

```powershell
.venv\Scripts\python.exe scripts\smoke_live_places.py --latitude 26.7271 --longitude 88.3953 --category food_drink
```

The smoke scripts do not print credentials. `/api/v1/providers/status` reports only whether a credential is present; it does not prove provider connectivity, account access, billing, quota or restrictions. Restart the affected server after changing `.env` or `.env.local`.

## Secret handling

The root `.env` and `apps/web/.env.local` are ignored by Git. This handover ZIP includes both files because the request was to preload the supplied keys. Treat the ZIP as private. The credentials have been pasted into a chat and bundled in an archive; rotate them before sharing the project or deploying it publicly.


## Additional local-discovery and weather providers

- `OPENWEATHER_API_KEY` is read only by the API server for current conditions and a five-day forecast. Caravan prefers OpenWeather and falls back to the configured WeatherAPI adapter if OpenWeather is unavailable. OpenWeather forecast data is received at three-hour intervals and aggregated into daily min/max ranges.
- `GEOAPIFY_API_KEY` is read only by the API server for city geocoding and category-based local point-of-interest discovery. Local results are based on Geoapify/OpenStreetMap coverage and are discovery leads, not editorially verified hidden gems.


## Automatic Google Maps key failover

Caravan accepts comma- or semicolon-separated key pools. The API tries the next Google key when Places or Routes returns an authentication/permission error (401/403) or a quota/rate-limit response (429). It does not rotate keys for invalid user input or not-found responses.

- `GOOGLE_MAPS_SERVER_KEYS`: server-side Places API key candidates, tried in order.
- `GOOGLE_MAPS_ROUTES_KEYS`: Routes API candidates, then server-side candidates as fallbacks.
- `NEXT_PUBLIC_GOOGLE_MAPS_BROWSER_KEYS`: browser Maps JavaScript candidates, tried in order; configure these with HTTP-referrer restrictions.

Legacy single-key settings continue to work as fallback values. Browser keys are necessarily visible to visitors; restrict them to the Maps JavaScript API and your site's referrers. Server keys must remain server-side and should be restricted to the APIs and server IPs that need them.
