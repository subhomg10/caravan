# Caravan final release audit

**9 December 2026 · NOT READY**

The final local runs passed **141 automated tests**, with **123 backend tests** and **18 browser scenarios**. The recorded final runs had **0 failures and 0 skips**. TypeScript, the production build, the SQLite migration, and the Windows launcher passed. The release gate remains open for credential separation and unfinished scheduling and revision requirements.

## Executed checks

| Check | Result |
|---|---|
| Pytest | 123 passed. The suite exercised auth, adapters, weather and local discovery, minimums, money calculations, planning, saved-trip revisions, overlap prevention, sanitized logging, conflicting venue choices, and required venue resolution outside the nearby catalogue. |
| Production-mode Chrome | 18 passed through the real Next.js frontend and FastAPI backend. Provider behavior was controlled by the test fixtures, including the Maps JavaScript adapter. The added scenario checks venue choices and preferences through refresh and generation. |
| Rendered routes and viewport widths | Ten routes plus the HTTP 404 path at 360, 390, 768, 1366, and 1920 px. No document-level horizontal overflow in those exercised views. Keyboard autocomplete, empty results, and stale search cancellation were exercised. The landing page remained navigable with third-party animation scripts blocked. |
| TypeScript and Next.js | Type check and production build passed. The browser bundle guard kept a separate browser fixture key and excluded the intentionally duplicated private fixture value. |
| ESLint | Passed with zero errors and zero warnings. Fixed synchronous state updates in effects, unescaped JSX text, and image warnings. |
| SQLite startup and Windows launcher | A clean database migrated to head. A first-run virtual environment and dependencies, startup readiness, a checkout path with spaces, an occupied port, duplicate start handling, and stopping the owned services were exercised. Docker startup and shutdown were unverified. |
| npm and pip dependency auditing | npm reported 0 known advisories across the 452-dependency installed snapshot. pip-audit reported 0 known advisories across 41 installed Python distributions. The audit was performed against the installed snapshot. A clean Windows npm ci passed offline with the new lockfile, which includes Linux Next.js binaries. The Vercel build environment remains unverified. |
| Production smoke | Public Vercel home, plan, trips, lodging and tools pages returned HTTP 200. Render API health returned HTTP 200 with the expected Vercel CORS origin and nosniff header. One public Siliguri autocomplete returned results. New local feature changes have not been deployed. |

An earlier test run exposed a shared in-memory rate-limit counter across backend tests. Tests now isolate the counter per client. The earlier browser run also reproduced a landing-page failure when the CDN animation scripts were blocked. The final browser run exercised the fallback without uncaught browser errors.

## Worldwide and provider coverage

Live Google Places resolved **Siliguri, Kolkata, Darjeeling, Gangtok, Dehradun, Delhi, Mumbai, Bengaluru, Varanasi, Kalimpong, Tokyo, Paris, and London** with coordinates, country, first-level region and a timezone. Kalimpong demonstrated smaller-town coverage outside the shortcuts. Four Kolkata lookups returned results for attractions, restaurants, lodging, and rail hubs. Fixed-city shortcuts are outside the generic lookup path.

Google Routes returned a road distance, time and polyline. Geoapify geocoding, Gemini generation, Frankfurter conversion, OpenWeather and WeatherAPI responded with the configured live integrations. Ticketmaster had no configured key and was skipped in live checks. The Chrome journeys used synthetic provider responses for repeatable verification. Actual airline and rail schedules, ticket availability, live browser Maps JavaScript, provider-side data retention and full external asset behavior remain unverified. Disambiguation between multiple cities with the same name and date-specific venue hours were not covered by the live sample.

## Budget, transport and browser journeys

| Journey | Geography and transport checked |
|---|---|
| Siliguri → Kolkata | Same-state road itinerary, with the ₹5,000 boundary and a fixture road distance/time. |
| Siliguri → Darjeeling | Same-state train itinerary with railway labels and separate local walking. |
| Kolkata → Delhi | Interstate train itinerary and the ₹20,000 minimum. |
| Mumbai → Bengaluru | Interstate flight, with air distance, flight time, airport transfers and check-in. |
| Mumbai → Paris | International flight and the ₹1,00,000 minimum. |
| Siliguri → Kalimpong | Smaller-town journey outside the dashboard shortcuts. |
| Siliguri → Mumbai and Kolkata → Tokyo | Interstate and international validation boundaries. |

The UI and backend accept ₹5,000, ₹20,000, and ₹1,00,000 for the respective minimum checks, and reject ₹4,999, ₹19,999, and ₹99,999. Missing metadata, FX fallback, and malformed and rate-limited minimum responses have regression coverage. The minimum is separate from itinerary feasibility.

A ₹25,000 candidate on a ₹20,000 budget was reduced to ₹18,000 while protecting the ₹2,000 reserve. Tests also cover a feasible short ₹5,000 trip, an infeasible extended ₹5,000 trip, over-budget flight, required and optional stops, quoted upper bounds, four travellers and two rooms over three nights, category and daily reconciliation, a provisional unknown-cost plan, saved booking dates, and a saved budget reduction rejected without mutating the plan. Transport cost uses the selected mode's whole-group return quote. The app relies on supplied quotes and price estimates for financial planning.

The browser exercised itinerary generation, PDF download, mode and local transport independence, saved-trip editing and lock, budget rollback, map geometry and endpoint markers, saving and reloading journey choices, rendering and hiding a guest itinerary’s day map, and read-only assistant chat. A guest can refresh the trip brief and retain the budget, dates, modes, selected place IDs and labels, preferences, and quotes. Required venues are verified against the provider, and excluded venues are removed from generation. Full preview, apply and undo, and launching the guest itinerary in the saved-trip editor as a single synced revision remain gaps. A full accessibility/contrast review and performance profiling under concurrent production traffic were outside the verified coverage.

## Security findings

The local browser and server Google-key configurations overlapped. A private value was found in one of 21 older local client-bundle files. The audit found zero matches for those local private values in 13 sampled public production bundles and zero matches in Git-tracked current files. The revised build filters matching browser keys when it can see the server configuration. The old local build was replaced. The fresh checkout build passed and had zero private-key matches across 21 scanned client files. Existing keys require rotation and restricted, separate browser and server credentials. Credentials in separately configured hosting services still require review before rollout.

The API now suppresses HTTP client request summaries containing full provider URLs and omits raw exception text from request logs. Planner and assistant responses now use the no-store cache policy. Authentication, input validation, rate limits and safe provider errors were checked through the local suite. Public production probing used ordinary application requests. Production permissions, provider restrictions and a full Git-history credential sweep remain unverified.

## Corrections and modified files

| Files | Reason |
|---|---|
| `START-CARAVAN.bat`, `STOP-CARAVAN.bat`, `infra/caravan-local.ps1`, `.gitignore` | Correct app paths, install dependencies, wait for readiness, detect occupied ports and duplicate starts, and record and stop the services owned by this checkout. |
| `apps/backend/app/core/itinerary_schedule.py`, `routers/planner.py`, `routers/itinerary.py` | Keep visits and known transfers from overlapping, reject invalid saved edits and preserve the previous itinerary when validation fails. |
| `apps/backend/app/main.py`, `apps/frontend/next.config.ts` | Suppress key-bearing requests in logs, prevent public caching of planner and assistant responses, and exclude known private keys from browser configuration. |
| `apps/frontend/components/smart-planner.tsx`, `components/google-route-map.tsx`, `public/caravan-home.html` | Restore guest drafts, bound requests, expose keyboard autocomplete state, and keep the map and home navigation usable when external scripts fail. |
| `apps/frontend/eslint.config.mjs`, `apps/backend/requirements-dev.txt`, `apps/backend/tests/`, `qa/` | Repair lint configuration startup, declare the async test plugin used by existing tests, isolate rate-limit state, and add deterministic scheduling, security, budget and browser coverage. |
| `apps/backend/app/schemas/planner.py`, `apps/backend/app/routers/planner.py`, `apps/backend/tests/test_smart_planner.py`, `qa/` | Enforce guest venue choices, verify nearby required venues outside the initial catalogue, and cover the result in API and browser tests. |
| `apps/frontend/components/smart-planner.tsx`, `google-route-map.tsx` | Restore named venue choices and preferences from the guest draft and draw computed daily route legs. |
| `apps/frontend/components/`, `apps/frontend/lib/after-browser-paint.ts` | Clear React and Next.js lint findings in form, storage, map-adjacent, and navigation components. |
| `.gitignore`, `apps/frontend/tsconfig.json`, `apps/frontend/package-lock.json` | Keep local compiler cache out of Git, retain the TypeScript settings required by Next.js, and make npm installs reproducible. |
| `README.md`, `IMPLEMENTATION_STATUS.md`, `docs/API-KEYS.md`, this report | Document verified behavior, startup, credentials and open release gates. |

## Release gates and operating commands

Rotate the shared Google key and configure separate, restricted credentials first. A launch against the full PRD also requires date-specific opening hours and arrival/hotel constraints, a shared guest and saved itinerary revision, change preview and undo, and structured Gemini edits. Live Maps JavaScript and a full live production trip need another smoke check after credential separation. Docker/PostGIS/Redis and Render/Vercel build jobs were not executed from a deployment pipeline. Local startup and builds passed, and the existing public deployment responded to the smoke requests.

Start or stop the local services from the project root on Windows.

```powershell
.\START-CARAVAN.bat
.\STOP-CARAVAN.bat
```

Run the backend suite and frontend checks from the project root.

```powershell
Push-Location .\apps\backend
.\.venv\Scripts\python.exe -m pytest
Pop-Location

Push-Location .\apps\frontend
npm ci
npm run lint
npm run build
npm run typecheck
Pop-Location
```

With Chrome installed, use temporary Playwright tooling and a build pointed at the fixture API to reproduce the browser matrix.

```powershell
npm install --prefix .caravan-local\qa --no-save --no-package-lock playwright-core
$env:CARAVAN_PLAYWRIGHT_MODULE = (Resolve-Path .caravan-local\qa\node_modules\playwright-core).Path
$env:NEXT_PUBLIC_API_BASE_URL = 'http://127.0.0.1:8087/api/v1'
$env:NEXT_PUBLIC_GOOGLE_MAPS_BROWSER_KEYS = 'caravan-audit-browser-key,caravan-audit-private-sentinel'
$env:GOOGLE_MAPS_SERVER_KEY = 'caravan-audit-private-sentinel'
Push-Location .\apps\frontend
npm run build
Pop-Location
node .\qa\release-browser.cjs
```

Run those fixture build commands in an isolated checkout or a dedicated test shell. Rebuild with the actual Vercel environment for frontend deployment. Start Render with the backend service root at `apps/backend`, the existing ASGI entry point and production database/Redis settings, and the dedicated server key. Verify the deployed revisions together using browser smoke tests and CORS checks before signing off.

---

## Earlier verification records

## Intercity journey verification

| Check | Result |
|---|---|
| Backend unit and integration suite | 114 passed with mocked provider responses. |
| Representative journeys | Mocked Siliguri–Kolkata road, Kolkata–Delhi rail, Mumbai–Bengaluru flight, and Kolkata–London international journeys passed. Coverage includes mixed bus/rail rejection, missing hubs, provider errors, and a road journey exceeding the trip window. |
| Browser smoke test | Road, train and flight selections reached their own results and kept local transport independent. The test checked budget gating, a journey retry, restoring the selection after refresh, and saving/reopening a legacy trip. |
| Budget | The selected mode supplied the round-trip quote. A saved mode change that exceeded the budget preserved the existing revision and booking. The geographic minimums and protected reserve stayed covered by the earlier regression tests. |
| Build and startup | Clean Next.js production build and TypeScript check passed. API health tests and a fresh SQLite migration passed. |

Provider calls in these tests were mocked. The deployed planner's public page returned HTTP 200. Railway timetables, actual flight connections, ticket prices and live credentials remain unverified.

## Strict-budget verification

| Check | Result |
|---|---|
| Backend unit and integration suite | 100 passed. Provider responses used fixtures. The isolated test environment also included `pytest-asyncio` for the existing provider tests. |
| Geography and inline validation | API tests and a headless Chrome smoke test covered ₹4,999/₹5,000, ₹19,999/₹20,000 and ₹99,999/₹1,00,000. They also checked destination changes, missing metadata, explicit FX and retaining the brief after an infeasible generation. |
| Optimization and revisions | A fixture with ₹25,000 in high estimates retained ₹18,000 of planned spending and the ₹2,000 reserve on a ₹20,000 budget. Tests covered the cheaper supported transport option, high-range enforcement, closer stops, required stops, booking dates, reconciled totals, and rollback of over-budget edits and budget reductions. |
| Production build and TypeScript | `npm run build` and `npm run typecheck` passed. The production build used local worker loopback access. |
| API startup and SQLite | Startup endpoints returned HTTP 200. A fresh SQLite database upgraded to Alembic head. |
| ESLint | `npm run lint` failed during configuration loading with a circular JSON error in the legacy ESLint compatibility adapter. The same error was reproduced in the pre-change project. |

The current checks used mocked external data. Saved itineraries remain provisional when their origin and required costs lack verification. Smart plans depend on available estimates for fares, lodging, meals, entry and local travel. The planner can compare supplied estimates and approved alternatives. Live prices, dietary suitability and availability require verification.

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
- Returned stops are sorted chronologically. Affordability can leave a day with fewer than two verified places.
- Route estimates are attached between successive stops, with bounded concurrency to avoid launching an unbounded number of Google Routes calls for longer trips.
- Complete budget totals are available per person and for the full group. For provisional plans the server returns the known subtotal and the unresolved costs.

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
