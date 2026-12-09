# Caravan Phase 3 — Test report

**Verification date:** 8 December 2026  
**Scope:** backend category-based Nearby Search and Place Details adapters, API routes, frontend local-discovery components and documentation.

## Results

| Check | Result | Notes |
|---|---|---|
| Python compilation | PASS | `python -m compileall -q app scripts tests` |
| Backend automated tests | PASS | `python -m pytest -q -ra` — **50 passed** |
| Frontend TypeScript/TSX syntax transpilation | PASS | **19 files**, zero transpilation diagnostics classified as errors |
| Global stylesheet parse | PASS | Parsed with `tinycss2`; 280 top-level rules and zero parser errors |
| Phase 3 live Google Places smoke test | SKIPPED | `GOOGLE_MAPS_SERVER_KEY` is not configured; script exited with its documented skip code (2) |
| Phase 2 live Google Places smoke test | SKIPPED | Same missing-key condition; script exited with its documented skip code (2) |
| Next.js semantic type-check | NOT RUN | Frontend `node_modules` is absent; dependency installation could not be completed in this environment |
| Next.js production build | NOT RUN | Requires the frontend dependencies; not represented as passing |
| ESLint | NOT RUN | Frontend dependencies are not installed |
| Browser end-to-end testing | NOT RUN | No browser test runner or installed frontend dependencies in this environment |
| Live provider coverage / billing | NOT VERIFIED | No Google server key was available, so no live request was issued |
| Redis-backed distributed rate-limit integration | NOT VERIFIED | Redis service was not available for an integration test |
| PostgreSQL/PostGIS migration and Windows launcher execution | NOT VERIFIED | These Phase 1 environment-specific release checks remain open |

## Backend test coverage

The automated suite includes mock-provider contract and API tests for:

- Nearby Search endpoint path, server-side API key header, request body and field mask.
- Place Details endpoint path, field mask, encoded place ID and request without an Autocomplete session token.
- The six public Caravan category IDs and their backend-owned provider type mappings.
- Coordinate/category validation, radius and result limits, empty responses and nearest-first ordering.
- Normalisation of result cards and selected-place detail fields.
- Missing optional rating, price, coordinates and opening-hours values remaining absent rather than being invented.
- Safe provider error handling, URL scheme filtering and `Cache-Control: no-store` responses.

These are mocked contract tests. They verify the application-side request and response handling; they do not establish actual Google Places coverage or prove that the configured Cloud project has billing, API enablement and key restrictions set correctly.

## Important boundaries

The browser uses the API backend; the Google server key is not exposed to the frontend. Provider responses are not persisted or cached by this phase. Distances are great-circle approximations, not route distances or travel times. Place details are requested only after the user opens a result. This details field mask contains Enterprise-tier data fields, so review Google's current pricing and usage policies before enabling public traffic.

## Reproduction

From `apps/api`:

```bash
python -m compileall -q app scripts tests
python -m pytest -q -ra
python scripts/smoke_live_places.py --latitude 26.7271 --longitude 88.3953 --category food_drink
```

The smoke test sends a potentially billable live request only when `GOOGLE_MAPS_SERVER_KEY` is configured. Without the key it prints `SKIP` and exits with code 2.
