# Caravan Phase 4 — Test report

**Verification date:** 8 December 2026  
**Scope:** authenticated trip creation, persistence, listing, detail retrieval, update/revision behaviour, frontend trip builder and saved-trip UI.

## Results

| Check | Result | Notes |
|---|---|---|
| Python compilation | PASS | `python -m compileall -q app scripts tests` |
| Backend automated tests | PASS | `python -m pytest -q -ra` — **61 passed** |
| Trip API contract tests | PASS | Auth required; trip create/detail/list/update; user isolation; destination text persistence; date validation; optional fields; revision increment; generated title length. |
| Frontend TypeScript/TSX syntax transpilation | PASS | **19 files**, zero syntax transpilation diagnostics classified as errors. |
| Global CSS parse | PASS | `tinycss2` parsed **409 top-level rules**, zero parser errors. |
| Frontend dependency installation | BLOCKED | `npm install --no-audit --no-fund` timed out in this environment. |
| TypeScript semantic type-check | NOT VERIFIED | `tsc --noEmit` cannot resolve Next.js, React and Node type dependencies because `node_modules` is not installed. The resulting diagnostics are dependency/type-environment failures; no claim of a passing type-check is made. |
| Next.js production build | NOT RUN | Requires installed frontend dependencies. |
| ESLint | NOT RUN | Requires installed frontend dependencies. |
| Browser end-to-end testing | NOT RUN | No browser E2E runner/dependencies installed. |
| Live provider calls / API keys | NOT REQUIRED FOR PHASE 4 | Trip creation uses first-party database/auth and traveller-entered destination text; no external provider is called. |
| PostgreSQL/PostGIS migration | NOT REVERIFIED | Phase 4 reuses the trip tables from the Phase 1 initial migration and adds no schema migration. SQLite-backed API tests passed. |
| Redis integration / Windows launcher | NOT REVERIFIED | Not required by the trip endpoints; Windows execution remains a target-machine check. |

## Backend test coverage

The Phase 4 tests verify:

- Trip endpoints reject unauthenticated requests.
- An authenticated user can create a draft with destination, dates, traveller count, pace, interests, optional budget and notes.
- Omitted dates and budget remain unset; defaults are applied for traveller count and pace.
- Incomplete date pairs and reversed date ranges are rejected.
- Lowercase currency codes are normalised to uppercase.
- Generated trip titles respect the database column length.
- The creator receives a trip owner membership and can fetch the saved trip.
- Trip listing is scoped to the current user.
- Another user cannot retrieve a private trip.
- Updates can change trip details and status, increment the revision, and persist traveller-entered destination changes.
- A partial date-pair update is rejected.
- Required traveller count and interests cannot be cleared with null values.

## Data and provider boundaries

Phase 4 accepts a traveller-entered destination label. It stores that label with `source_metadata.source = traveller_input`, and does not persist Google Place IDs, Google-sourced names/addresses, provider response bodies or coordinates. The optional budget is only an estimate entered by the traveller; no exchange-rate conversion, expense total or live price claim is made.

The trip creation and saved-trip endpoints require an authenticated account but no external API key. Existing Phase 2–3 place discovery still needs a Google server key to return live provider results; that is separate from Phase 4.

## Reproduction

From `apps/api`:

```bash
python -m compileall -q app scripts tests
python -m pytest -q -ra
```

For frontend checks after dependencies are available, from `apps/web`:

```bash
npm install
npm run typecheck
npm run lint
npm run build
```

A successful syntax transpilation does not substitute for the semantic type-check, production build or browser test suite.
