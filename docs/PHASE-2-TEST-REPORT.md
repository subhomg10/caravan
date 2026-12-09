# Caravan Phase 2 — test report

**Run date:** 8 December 2026  
**Scope:** global destination autocomplete, selected-place resolution, capability reporting, UI source syntax, and billable-endpoint protection.

## Results

| Check | Result | Evidence / limitation |
|---|---|---|
| Python compile check | PASS | `python -m compileall -q app scripts tests` completed. |
| Backend pytest suite | PASS — 39 tests | Tests include mocked HTTPX provider requests, API dependency tests, global-query fixtures, invalid/malformed response handling, missing-key behaviour and request throttling. |
| Global query pass-through | PASS — mocked contract only | Siliguri, Rome, Dubai and Ollantaytambo test fixtures are sent through the same provider adapter. This confirms there is no hardcoded supported-city list in the adapter path; it does not prove live provider coverage for those places. |
| Rate-limit behaviour | PASS — local fallback | Test confirms the per-client 60-second window rejects requests above the configured limit. Redis-shared behaviour is not integration-tested because Redis is not running in this environment. |
| Frontend TS/TSX syntax transpilation | PASS — 18 files | System TypeScript compiler transpiled all app `.ts` / `.tsx` source files with zero syntax diagnostics. This is not full semantic type checking. |
| Next.js typecheck / lint / production build | NOT RUN | `apps/web/node_modules` is absent. The prior npm dependency installation attempt timed out against the package registry; no build result is claimed. |
| Browser end-to-end tests | NOT RUN | The Next.js app could not be installed/built in this environment; no browser automation result is claimed. |
| Live Google Places smoke test | SKIPPED | `GOOGLE_MAPS_SERVER_KEY` is not configured in this environment. The included script must be run with the user's own restricted key and billing-enabled Google Cloud project. |
| Live cross-continent coverage | NOT VERIFIED | No live Google requests were made. Mock fixture tests are not provider-coverage evidence. |
| Redis-backed distributed limit | NOT VERIFIED | Redis was not available in the test environment. Production mode deliberately fails closed if shared Redis rate limiting is missing/unavailable. |
| PostGIS / Windows launcher | OUT OF PHASE 2 TEST SCOPE | See the Phase 1 test report; these still require verification on the target environment. |

## Test commands run

From `apps/api`:

```powershell
python -m compileall -q app scripts tests
python -m pytest -q -ra
python scripts/smoke_live_destinations.py
```

Observed backend result: **39 tests passed**. The live smoke script printed `SKIP` and returned its documented skip exit code because no Google server key is configured.

Frontend source syntax check:

- Transpiled 18 TypeScript/TSX files with the globally installed TypeScript 5.8.3 compiler API.
- Result: zero syntax diagnostics.
- This does not type-check imported Next.js/React components, run ESLint, or build the application bundle.

## What the tests do and do not establish

The mock tests verify request URLs, field masks, request bodies, session-token propagation, international address parsing, error mapping, empty predictions, invalid coordinates, API responses, and rate-limit behaviour. They do not establish that Google currently returns results or time zones for every destination.

To verify the live provider, configure `GOOGLE_MAPS_SERVER_KEY` in the repository-root `.env`, ensure Places API (New) and billing are enabled, then run:

```powershell
cd apps/api
python scripts/smoke_live_destinations.py
```

This script makes billable Autocomplete and Place Details calls for Siliguri, Rome, Dubai and Ollantaytambo. A provider no-match or missing coordinate is reported as a coverage outcome, not converted into fake destination data. Review the actual output for each destination.

## Remaining release gates

1. Run `npm install`, `npm run typecheck`, `npm run lint` and `npm run build` when the package registry is reachable.
2. Run Playwright flows in a real browser at desktop and mobile widths.
3. Run the live smoke script with the user's restricted Google server key and review each real response.
4. Test the Redis-backed limiter with a running Redis instance and verify the deployment proxy supplies a trustworthy client address.
5. Recheck Google Maps Platform current pricing, data terms, field-mask SKUs and attribution requirements before production use.

**Conclusion:** Phase 2 backend contracts and destination-search workflows passed the automated tests. The live Google connection and browser production build are still unverified; this is a tested implementation slice, not a full production release sign-off.
