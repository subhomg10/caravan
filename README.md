# CARAVAN

**Pick a place. See the route. Know the likely spend.**

Caravan is a smart tourist planner. Its primary job is to help a traveller decide **where to go**, then turn that choice into a usable trip plan: a day-by-day itinerary built around real places, routes to the destination and between stops, and an estimated travel budget.

The homepage is the editorial landing page and service index. The trip-planning flow is available at `/plan`; travellers can discover destinations and generate an itinerary without creating an account. Saved-trip and supporting travel tools remain available on their own routes.

## The core planning flow

### 1. Tell Caravan about the trip

Enter a starting point, travel dates, traveller count, an intercity mode, local transport preferences, pace, interests and a whole-party budget. Choose one of two paths:

- **I know where I’m going:** select a destination from Google Maps and build the itinerary.
- **Help me choose somewhere:** Caravan asks Gemini for destination ideas based on the trip brief, verifies the suggested places with Google Places and shows a route from the starting point for each suggestion where Google Routes is available.

### 2. Get a practical, day-by-day itinerary

For a selected destination, Caravan:

- Resolves the selected Google Maps place and its coordinates.
- Retrieves nearby visitor places from Google Places (sights, food and interest-relevant places).
- Gives Gemini only that verified place catalogue and requires it to choose from those place IDs. It cannot introduce made-up venues into the returned itinerary.
- Aims for 2–4 distinct stops per day, with a suggested time, visit duration, category and short description. Days can have fewer stops when prices limit the choices.
- Computes route legs between successive stops when Google Routes is available. Otherwise, it supplies a Google Maps directions link and clearly marks the live metrics as unavailable.

### 3. Understand the travel budget

The minimum whole-party budget is ₹5,000 within the same state, ₹20,000 between states in the same country and ₹1,00,000 between countries. Caravan classifies the selected places using Google Places country and first-level region metadata. Other currencies use a Frankfurter reference rate or an explicit rate supplied by the traveller.

Caravan protects 10% of the budget as an emergency reserve and checks the high estimate against the remaining spending limit. It calculates daily, category and group costs from the estimates you supply, including existing bookings and approved alternatives. List booked amounts once and use zero only for a confirmed no-cost item. When necessary, Caravan leaves out optional stops. Known costs above the spending limit block the plan. A provisional itinerary shows the known subtotal and unresolved costs. Actual fares, room rates and other prices can vary.

Enter a round-trip group quote for each intercity mode you want to compare. The selected mode supplies the intercity budget line. To keep a mode and its quotes in a saved trip, open the intercity journey link from My Trips and use **Save journey**. Saved trips with no journey selection ask for a mode and both endpoints before recalculating.

### 4. Read the journey overview

- **Road** uses the existing Google Routes driving route, estimated duration and geometry when available. The driving estimate uses traffic-unaware routing. [Google Routes reference](https://developers.google.com/maps/documentation/routes/reference/rest/v2/TopLevel/computeRoutes)
- **Train** uses Google transit routing when its steps verify a railway journey. Rail-only distance excludes walking, while journey time includes transfers. The domestic fallback uses a straight-line station distance multiplied by 1.25 at 65 km/h, for cases within the configured 2,500 km limit. Station-based estimates leave service and connections unverified. [Google transit routes](https://developers.google.com/maps/documentation/routes/transit-route)
- **Flight** uses a straight-line estimate between airports resolved through Google Places. Defaults are 750 km/h plus 20 minutes for climb and descent, 45 minutes for transfers at each end, and 90 minutes for domestic check-in or 180 minutes for international check-in. Actual service and connections need verification. [Google Place types](https://developers.google.com/maps/documentation/places/web-service/place-types)

Estimate assumptions are configurable through the backend's `RAIL_ESTIMATE_*` and `FLIGHT_*` settings. All three modes can return unavailable when the provider or required geographic data is missing. The trip brief remains editable.

## Local setup (Windows)

Prerequisites: Windows 10/11, Python 3.11+, Node.js 20.9+ and npm.

1. Extract the ZIP to a normal writable folder.
2. Double-click `START-CARAVAN.bat`.
3. On first run, the launcher creates the Python virtual environment, installs missing dependencies and applies SQLite migrations. It starts the API and web development services, waits for them to respond, then opens the browser.
4. Open `http://localhost:3000`.

The default local setup uses SQLite. Initial dependency installation requires internet access. API docs are at `http://127.0.0.1:8000/docs`. Logs are in `.caravan-local`. Use `STOP-CARAVAN.bat` to stop this checkout’s services, or `STOP-CARAVAN.bat -StopDocker` to also stop explicitly launched Docker services. Use `START-CARAVAN.bat -NoBrowser` for a terminal-only launch.

### Manual start

Backend, from `apps/backend`:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
alembic upgrade head
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Frontend, from `apps/frontend`:

```powershell
npm install
npm run dev
```

## Provider configuration

The repository-root `.env` is the private server-side configuration. `apps/frontend/.env.local` contains browser-side frontend settings. Both local settings files belong outside Git.

The smart planner needs:

| Variable | Used for | Required for |
|---|---|---|
| `GOOGLE_MAPS_SERVER_KEY` / `GOOGLE_MAPS_SERVER_KEYS` | Places Autocomplete, Place Details and Nearby Search | Starting-point/destination selection and verified itinerary places; the plural setting accepts a comma-separated fallback pool |
| `GEMINI_API_KEY` | Destination recommendations and itinerary suggestions | Smart destination and itinerary generation |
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
| `POST /planner/budget-minimum` | Resolve selected Google place IDs and return the required minimum in the budget currency |
| `POST /planner/journey` | Recalculate the selected intercity mode for two place IDs |
| `POST /planner/generate` | Generate the selected destination’s verified itinerary, routes and estimated budget |
| `GET /local/categories` | Return the Local places discovery categories |
| `GET /local/resolve` | Resolve a city or town through Geoapify geocoding |
| `GET /local/nearby` | Search nearby places by category, radius and coordinates |
| `GET /local/culture` | Generate concise culture, food and practical local notes for a resolved city |
| `GET /currency/currencies` | Return the supported Frankfurter currency catalogue |
| `POST /currency/convert` | Convert an amount using a dated Frankfurter reference rate |
| `GET /travel/weather` | Retrieve OpenWeather current conditions and forecast, with WeatherAPI fallback |

The `POST /planner/...` endpoints are guest-accessible. Saved trips use a separate draft and expense workspace.

## Honest limitations

- Destination recommendations are AI-ranked ideas verified as selectable Google Maps places. Suitability is planning guidance, not a guarantee that a destination is reachable within a specific fare or schedule.
- Itinerary stops are selected from Google Places results, but opening hours, ticket availability and current venue operations are not verified as part of generation.
- Budget figures use traveller-supplied cost estimates and known provider price indicators. The planner has no live booking quotes.
- Route distances and durations are returned only when Google Routes successfully computes them. If it is unavailable or not configured, Caravan provides a Google Maps link without inventing metrics.
- Live provider requests require internet connectivity and may consume Google or Gemini quota or incur charges.

## Checks

The [release audit](docs/FINAL-TEST-REPORT.md) records automated checks, bounded live provider results, and the outstanding release gates. See [Implementation status](IMPLEMENTATION_STATUS.md) for requirement-level coverage.

## Homepage and service navigation refresh

The homepage at `/` now serves the supplied `caravan_homepage_preview (2).html` experience as the first screen: the Three.js aircraft departure introduction, followed by the scroll-driven 3D campervan journey, service checkpoints and final trip-planning call to action. The `/` page embeds `apps/frontend/public/caravan-home.html`. When animation libraries or WebGL initialization fail, the landing page switches to its static journey background and keeps navigation available. The source design's five-colour palette is preserved, with Cormorant Garamond for editorial headings, Manrope for readable interface/body text and Space Mono for utility labels. The site uses the supplied animated plum campervan SVG as its cursor; the GlowCursor trail has been removed.

The Local places section adds city-level geocoding and category-based nearby place discovery. Choose Kolkata, Darjeeling, Siliguri, Gangtok, Jaipur, Varanasi or search for another city, then switch between offbeat sights, food, culture, nature, markets and stays. Geoapify returns OpenStreetMap-based discovery leads; coverage and category tagging vary by city, so Caravan labels these as leads rather than claiming that every result is an editorially verified hidden gem.

Weather now prefers OpenWeather's current conditions and five-day / three-hour forecast, aggregated into daily ranges. If that provider fails and WeatherAPI is configured, Caravan falls back to WeatherAPI. Both providers are called only from the API server; their keys belong in the repository-root `.env`, not frontend variables.

Generated itineraries still show a full-screen route-generation state while the planner request is in progress. Once a plan is ready, users can download a standalone A4 PDF dossier containing the trip overview, route information, day-by-day stops, budget range, breakdown, and planning notes.

The supplied homepage experience uses the aircraft and campervan scenes rendered with Three.js; its GSAP and ScrollTrigger choreography is loaded from their CDN distributions. Those animation scripts are deferred and the page bootstrap waits until the scripts are ready. The header hides while the journey is scrolling down and returns when the traveller scrolls up. The supplied Caravan mark is used in the navigation, the full lockup appears in the footer, and the same mark is used for the favicon/PWA icon.

The Lodging & Fooding service searches city-centre accommodation and food options, showing ratings, provider price categories, official websites and map/room-rate links when available. Provider price categories are not live nightly hotel quotes. The Paper Trails mini game is embedded on `/play` with an external-tab fallback. City searches in both Local finds and Explore now request short AI-generated culture and food notes; the notes are clearly labelled as travel background and are omitted gracefully when the AI provider is unavailable. The Travel tools currency converter now loads the supported-currency catalogue from Frankfurter, offers a swap control and displays dated reference-rate results.
