# CARAVAN

**Pick a place. See the route. Know the likely spend.**

Caravan is a smart tourist planner. Its primary job is to help a traveller decide **where to go**, then turn that choice into a usable trip plan: a day-by-day itinerary built around real places, routes to the destination and between stops, and an estimated travel budget.

The homepage is the editorial landing page and service index. The trip-planning flow is available at `/plan`; travellers can discover destinations and generate an itinerary without creating an account. Saved-trip and supporting travel tools remain available on their own routes.

## The core planning flow

### 1. Tell Caravan about the trip

Enter a starting point, travel dates, number of travellers, preferred travel mode, pace, interests and an optional total budget. Choose one of two paths:

- **I know where I’m going:** select a destination from Google Maps and build the itinerary.
- **Help me choose somewhere:** Caravan asks Gemini for destination ideas based on the trip brief, verifies the suggested places with Google Places and shows a route from the starting point for each suggestion where Google Routes is available.

### 2. Get a practical, day-by-day itinerary

For a selected destination, Caravan:

- Resolves the selected Google Maps place and its coordinates.
- Retrieves nearby visitor places from Google Places (sights, food and interest-relevant places).
- Gives Gemini only that verified place catalogue and requires it to choose from those place IDs. It cannot introduce made-up venues into the returned itinerary.
- Produces 2–4 distinct stops per day, with a suggested time, visit duration, category and short description.
- Computes route legs between successive stops when Google Routes is available. Otherwise, it supplies a Google Maps directions link and clearly marks the live metrics as unavailable.

### 3. Understand the travel budget

The itinerary includes low, typical and high estimated costs per person and for the whole group, with a category breakdown for intercity travel, accommodation, food, local transport, activities and other trip costs. Caravan compares the typical estimate with the optional total budget entered in the trip brief.

These amounts are **AI-generated planning estimates, not live quotes**. They are not connected to live airline, rail, bus, hotel, attraction-ticket or restaurant pricing. Check current prices and availability before booking.

## Local setup (Windows)

Prerequisites: Windows 10/11, Python 3.11+, Node.js 20.9+ and npm.

1. Extract the ZIP to a normal writable folder.
2. Double-click `START-CARAVAN.bat`.
3. On first run, the launcher creates the Python virtual environment, installs backend and frontend dependencies, applies SQLite migrations and opens the API and web development servers.
4. Open `http://localhost:3000`.

The default local setup uses SQLite and does not require Docker. Initial dependency installation requires internet access. API docs are available at `http://127.0.0.1:8000/docs`. Use `STOP-CARAVAN.bat` to stop the development servers.

### Manual start

Backend, from `apps/api`:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
alembic upgrade head
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Frontend, from `apps/web`:

```powershell
npm install
npm run dev
```

## Provider configuration

The repository-root `.env` is the private server-side configuration. `apps/web/.env.local` contains browser-side frontend settings. Keep both files private and do not commit or publicly upload them.

The smart planner needs:

| Variable | Used for | Required for |
|---|---|---|
| `GOOGLE_MAPS_SERVER_KEY` / `GOOGLE_MAPS_SERVER_KEYS` | Places Autocomplete, Place Details and Nearby Search | Starting-point/destination selection and verified itinerary places; the plural setting accepts a comma-separated fallback pool |
| `GEMINI_API_KEY` | Destination recommendations, itinerary generation and budget ranges | Smart destination and itinerary generation |
| `GOOGLE_MAPS_ROUTES_KEY` / `GOOGLE_MAPS_ROUTES_KEYS` | Google Routes API | In-app distance and duration metrics; the plural setting accepts a comma-separated fallback pool |
| `NEXT_PUBLIC_GOOGLE_MAPS_BROWSER_KEY` / `NEXT_PUBLIC_GOOGLE_MAPS_BROWSER_KEYS` | Browser-side Maps JavaScript rendering | The plural setting accepts a comma-separated browser-key pool; browser keys must be HTTP-referrer restricted |

Google Places and Routes must be enabled in the Google Cloud project, with billing and API permissions configured. Restrict the server key to the required server APIs and restrict the browser key by website referrer and the browser APIs it needs. A `NEXT_PUBLIC_*` key is visible to browsers; never put a server key in that variable.

For automatic Google credential failover, configure `GOOGLE_MAPS_SERVER_KEYS`, `GOOGLE_MAPS_ROUTES_KEYS` and `NEXT_PUBLIC_GOOGLE_MAPS_BROWSER_KEYS` as comma-separated lists. Caravan tries the next candidate after Google returns an authentication/permission or quota error. Keys for different services are not interchangeable: Geoapify keys only serve Geoapify, OpenWeather keys only serve OpenWeather, and Gemini keys only serve Gemini.

The existing local `.env` and `.env.local` have been retained in this handover as requested. Keep the ZIP private. Rotate any credential that has been shared outside a trusted private environment before publishing or deploying the project.

## API endpoints for the main planner

All paths below are under `/api/v1`.

| Endpoint | Purpose |
|---|---|
| `GET /destinations/autocomplete` | Search for an origin or a directly selected destination using Google Places |
| `POST /planner/destinations` | Suggest destinations for the trip brief, verify them with Places and return route information for each suggestion |
| `POST /planner/generate` | Generate the selected destination’s verified itinerary, routes and estimated budget |
| `GET /local/categories` | Return the Local places discovery categories |
| `GET /local/resolve` | Resolve a city or town through Geoapify geocoding |
| `GET /local/nearby` | Search nearby places by category, radius and coordinates |
| `GET /local/culture` | Generate concise culture, food and practical local notes for a resolved city |
| `GET /currency/currencies` | Return the supported Frankfurter currency catalogue |
| `POST /currency/convert` | Convert an amount using a dated Frankfurter reference rate |
| `GET /travel/weather` | Retrieve OpenWeather current conditions and forecast, with WeatherAPI fallback |

The two `POST /planner/...` endpoints are guest-accessible: account creation is not required to plan a trip. The existing account and saved-trip modules remain available elsewhere in the application but are not dependencies of this planner flow.

## Honest limitations

- Destination recommendations are AI-ranked ideas verified as selectable Google Maps places. Suitability is planning guidance, not a guarantee that a destination is reachable within a specific fare or schedule.
- Itinerary stops are selected from Google Places results, but opening hours, ticket availability and current venue operations are not verified as part of generation.
- Budget figures are indicative model estimates, not prices sourced from live booking providers.
- Route distances and durations are returned only when Google Routes successfully computes them. If it is unavailable or not configured, Caravan provides a Google Maps link without inventing metrics.
- Live provider requests require internet connectivity and may consume Google or Gemini quota or incur charges.

## Checks

The final automated checks and the limitations of the build environment are recorded in [`docs/FINAL-TEST-REPORT.md`](docs/FINAL-TEST-REPORT.md). Backend tests use mocked provider responses; passing those tests does not prove that live Google or Gemini credentials, billing, quota and API permissions work from the target computer.

## Homepage and service navigation refresh

The homepage at `/` now serves the supplied `caravan_homepage_preview (2).html` experience as the first screen: the Three.js aircraft departure introduction, followed by the scroll-driven 3D campervan journey, service checkpoints and final trip-planning call to action. It is served from `apps/web/public/caravan-home.html` through a `beforeFiles` rewrite, so the URL remains `/` and the existing Next.js service routes remain separate. The source design's five-colour palette is preserved, with Cormorant Garamond for editorial headings, Manrope for readable interface/body text and Space Mono for utility labels. The site uses the supplied animated plum campervan SVG as its cursor; the GlowCursor trail has been removed.

The Local places section adds city-level geocoding and category-based nearby place discovery. Choose Kolkata, Darjeeling, Siliguri, Gangtok, Jaipur, Varanasi or search for another city, then switch between offbeat sights, food, culture, nature, markets and stays. Geoapify returns OpenStreetMap-based discovery leads; coverage and category tagging vary by city, so Caravan labels these as leads rather than claiming that every result is an editorially verified hidden gem.

Weather now prefers OpenWeather's current conditions and five-day / three-hour forecast, aggregated into daily ranges. If that provider fails and WeatherAPI is configured, Caravan falls back to WeatherAPI. Both providers are called only from the API server; their keys belong in the repository-root `.env`, not frontend variables.

Generated itineraries still show a full-screen route-generation state while the planner request is in progress. Once a plan is ready, users can download a standalone A4 PDF dossier containing the trip overview, route information, day-by-day stops, budget range, breakdown, and planning notes.

The supplied homepage experience uses the aircraft and campervan scenes rendered with Three.js; its GSAP and ScrollTrigger choreography is loaded from their CDN distributions. Those animation scripts are deferred and the page bootstrap waits until the scripts are ready. The header hides while the journey is scrolling down and returns when the traveller scrolls up. The supplied Caravan mark is used in the navigation, the full lockup appears in the footer, and the same mark is used for the favicon/PWA icon.

The Lodging & Fooding service searches city-centre accommodation and food options, showing ratings, provider price categories, official websites and map/room-rate links when available. Provider price categories are not live nightly hotel quotes. The Paper Trails mini game is embedded on `/play` with an external-tab fallback. City searches in both Local finds and Explore now request short AI-generated culture and food notes; the notes are clearly labelled as travel background and are omitted gracefully when the AI provider is unavailable. The Travel tools currency converter now loads the supported-currency catalogue from Frankfurter, offers a swap control and displays dated reference-rate results.
