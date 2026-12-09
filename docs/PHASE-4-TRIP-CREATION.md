# Caravan — Phase 4: Trip creation and saved trips

## Scope

Phase 4 implements the trip-creation slice identified by the existing `/plan` page's `04 · TRIP CREATION` placeholder and the `/trips` page's saved-trip workspace placeholder.

This phase intentionally requires **no external provider API keys**. The traveller enters the destination as ordinary text. The application does not copy Google Places names, addresses, coordinates, place records or provider response payloads into the saved trip.

## User workflow

1. Open **Plan a trip** or **My trips**.
2. Register or sign in using the Phase 1 email/password account endpoints.
3. Create a trip with a destination and optional title.
4. Optionally provide a start and end date, traveller count, pace, interests, a trip-level budget estimate/currency code and personal notes.
5. Save the trip as a `draft`.
6. Open **My trips** to see the saved trip cards and expand a card to inspect its selected interests and notes.
7. The backend supports retrieving and patching the saved trip. Each non-empty patch increments the trip revision and writes a `TripRevision` record containing the changed field names.

## API

All trip endpoints require `Authorization: Bearer <access_token>`.

| Method | Endpoint | Behaviour |
|---|---|---|
| POST | `/api/v1/trips` | Create a trip draft and its primary traveller-entered destination |
| GET | `/api/v1/trips` | List trips owned by the authenticated user (the query is membership-aware, but invitations/sharing are not implemented here) |
| GET | `/api/v1/trips/{trip_id}` | Retrieve one accessible trip |
| PATCH | `/api/v1/trips/{trip_id}` | Update editable trip setup fields and increment revision |

### Create request

```json
{
  "title": "A slow week in Kyoto",
  "destination": "Kyoto, Japan",
  "start_date": "2027-04-10",
  "end_date": "2027-04-15",
  "traveller_count": 2,
  "pace": "balanced",
  "interests": ["food", "culture", "photography"],
  "budget_total": "1250.00",
  "budget_currency": "USD",
  "notes": "A few quiet mornings."
}
```

`title`, dates, interests, budget and notes are optional. `destination` is required. Dates must be both present or both omitted; end date cannot precede start date. Traveller count is 1–20. Pace is `relaxed`, `balanced` or `packed`. Interests are validated against Caravan's supported list. A budget must be greater than zero when provided; currency is a three-letter code.

If title is omitted, the backend creates `A trip to <destination>`. The create endpoint records the destination as `TripDestination` with `source_metadata.source = traveller_input`, with no provider ID or coordinates.

## Persistence and access

Phase 1's initial migration already contains the `trips`, `trip_members`, `trip_destinations` and `trip_revisions` tables, so Phase 4 adds no database migration.

- `Trip.owner_id` scopes the trip to its creator.
- A `TripMember` row with role `owner` is created alongside the trip.
- Traveller count, interests and notes are stored in the existing JSON `Trip.preferences` object.
- Start/end dates, pace, budget total and currency use existing `Trip` columns.
- The primary manually entered destination is stored in `TripDestination` with no external provider reference.
- The initial revision is `1`; each patch that changes fields increments it and creates a `TripRevision` row containing the changed field names.
- List and detail requests are membership-aware and require an authenticated owner or member record. This phase creates only the owner membership; it does not implement invitations or sharing. Non-members receive `404` rather than a disclosure that another user's trip exists. Only the owner can edit in this phase.

## Explicit boundaries

Not part of Phase 4:

- Provider-backed autocomplete inside the trip form; destination entry is free text in this slice.
- Saving Google-sourced place data or coordinates into trips.
- Multiple destinations or destination sequencing in the UI.
- Day-by-day itinerary generation, adding/reordering places, route calculations or travel-time estimates.
- Expense records, budget categories, splitting costs, foreign-exchange conversion or live price checks.
- Collaboration invitations and editor/viewer workflows.
- Account email verification, password reset, refresh tokens, access-token revocation or production-grade auth throttling.

The optional budget field is a user-entered estimate only. It is not a verified cost, conversion or expense ledger. The saved trip is a draft; the application does not claim to have generated a day plan.

## Frontend behaviour

- `/plan` contains the authenticated trip builder and an inline sign-in/register flow.
- `/trips` contains the authenticated saved-trip list, empty/loading/error states, details expansion and sign-out.
- The short-lived bearer token is stored in browser `localStorage` under `caravan_access_token` and revalidated against `/auth/me` on page load. This is a foundation, not the final production session design.
- All API requests use `NEXT_PUBLIC_API_BASE_URL`; no provider key is placed in browser storage or exposed to client code.

See `PHASE-4-TEST-REPORT.md` for executed verification and unverified environment-specific checks.
