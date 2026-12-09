# Caravan — smart planner build and verification report

**Report date:** 9 December 2026  
**Focus:** Guest-accessible destination discovery, itinerary generation, routes, estimated trip budgets and the December 9 visual/service refresh.

## Automated and local checks

| Check | Result | Evidence / boundary |
|---|---|---|
| Backend automated test suite | **PASS — 84 passed** | `python -m pytest -q` from the project root. Includes mocked tests for verified destination ideas, routes on recommendation cards, verified itinerary stops, route legs, group budget calculations, rejection of AI-invented place IDs, Geoapify city and place normalization, OpenWeather daily aggregation, and automatic Google Places/Routes key failover. |
| Python compilation | **PASS** | `python -m compileall -q app tests`. |
| Fresh SQLite migration | **PASS** | A clean temporary SQLite database upgraded to Alembic head. |
| API process smoke | **PASS** | FastAPI TestClient returned HTTP 200 for `/`, `/api/v1/health/live`, `/api/v1/providers/status` and `/api/v1/local/categories` (all six Local places groups present). |
| Main planner routes registered | **PASS** | OpenAPI includes `/api/v1/planner/destinations` and `/api/v1/planner/generate`. |
| Frontend TypeScript/TSX syntax transpilation | **PASS — 35 TS/TSX source files, 0 diagnostics** | Global TypeScript transpiler checked the updated navigation, branding, destination, local places, travel tools, lodging, play and layout modules. Syntax/emission check only; not a substitute for semantic type checking. |
| Homepage source syntax | **PASS** | Both inline JavaScript blocks pass `node --check`; the supplied SVG parses as XML; embedded homepage CSS has zero parser errors. |
| CSS parser | **PASS — 1,278 top-level nodes, 0 parse errors** | `tinycss2` parse of `apps/web/app/globals.css`. |
| Windows startup BAT | **STATIC REVIEW ONLY** | `START-CARAVAN.bat` defaults to SQLite, installs dependencies on first launch, applies migrations and opens the API/web consoles. It was not executed on Windows in this Linux environment. |

## Google Maps credential fallback

The mocked adapter tests verify that Places and Routes retry the next configured Google key when the first candidate returns an authentication/permission error. The real supplied key has not been validated against live Google services; enable billing and the required APIs, and configure API/referrer restrictions in Google Cloud Console.

## What the planner tests verify

- A traveller can call the new destination and itinerary endpoints without signing in.
- Destination suggestions are resolved against Google Places before they are shown, and each suggestion includes a route result or a Maps-link fallback.
- Itinerary venues must come from the Google Places nearby-search candidate list. An AI-generated venue/place ID that is not in that list is rejected.
- Each day must contain at least two distinct verified places; returned stops are sorted chronologically.
- Route estimates are attached between successive stops, with bounded concurrency to avoid launching an unbounded number of Google Routes calls for longer trips.
- Budget totals are returned per person and for the full group; group totals are calculated server-side using the traveller count.

All external-provider interactions in the automated suite are mocked. A passing backend suite does **not** prove that the live Google or Gemini keys, billing, API permissions, quota and restrictions are correct on the target computer.

## Frontend checks not completed

The web app's `node_modules` directory is not present in this build environment. A dependency installation attempt previously timed out, so a full Next.js production build, semantic `tsc --noEmit`, ESLint and browser end-to-end tests could not be completed here. The TypeScript transpilation and CSS parser checks passed, but do not replace those checks.

## Live provider verification

Live Google Places, Google Routes and Gemini calls were not verified from this build environment because provider hosts could not be reached during the earlier smoke attempts. Those failures did not establish whether the credentials are valid or invalid. Run the project from a machine with internet access and verify that Places API (New), Routes API and Gemini access are enabled and that billing, API restrictions and quota are configured correctly. Live calls can consume provider quota or incur charges.

## December 9 visual and service refresh

- The supplied Caravan mark is used for the app brand and favicon; the full logo lockup is used in the footer.
- The home and app navigation now include Lodging & Fooding and Play. Navigation hides on downward scrolling and returns on upward scrolling; mobile navigation remains available.
- Manrope is used for interface/body copy, with larger descriptions, controls and navigation labels. Cards use consistent layout rules to reduce uneven heights.
- `/stay` searches nearby stays or food and shows provider ratings, price-level categories, website links and map/room-rate links when the provider returns them. Provider price categories are not live nightly room rates; the page does not fabricate a quote.
- `/play` embeds the Paper Trails game with an open-in-new-tab fallback.
- `/local` and Explore destination results request short AI-generated culture and food notes through `GET /api/v1/local/culture`; the UI identifies them as AI-generated travel background.
- The currency tool loads supported currencies through `GET /api/v1/currency/currencies` and converts through the existing Frankfurter-backed endpoint.

## Run on Windows

1. Extract the ZIP to a writable folder.
2. Double-click `START-CARAVAN.bat`. The default path uses SQLite and does not require Docker. First run requires internet access to install Python and npm dependencies.
3. Open `http://localhost:3000`. API docs are at `http://127.0.0.1:8000/docs`.
4. Use `STOP-CARAVAN.bat` to stop the API and web consoles.

## Release boundary

The backend suite and local structural checks passed. The planner and new local/weather adapters are wired in the application code, but live provider connectivity and the full Next.js/browser test cycle remain unverified in this environment. Do not treat the build as publicly production-ready until those target-machine checks have passed.
