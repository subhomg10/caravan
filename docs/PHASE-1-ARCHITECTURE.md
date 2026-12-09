# Caravan — Phase 1 architecture notes

## Runtime topology

```mermaid
flowchart LR
  Browser[Next.js / React / TypeScript] -->|HTTP + JWT| API[FastAPI modular monolith]
  API --> DB[(PostgreSQL + PostGIS)]
  API --> Cache[(Redis)]
  API --> Registry[Provider registry + adapters]
  Registry -. later slices .-> Google[Google Maps Platform]
  Registry -. later slices .-> Gemini[Gemini]
  Registry -. later slices .-> Weather[WeatherAPI]
  Registry -. later slices .-> Events[Ticketmaster]
```

## Phase 1 request flow

1. Browser loads the Next.js app shell and its accessible navigation.
2. The status indicator calls `/api/v1/health/live`; this checks process liveness, not provider availability.
3. Account registration/login requests go to FastAPI over the configured CORS origin.
4. FastAPI validates input, hashes passwords, persists user records, and issues a signed short-lived JWT access token.
5. Protected requests pass the bearer token through the authentication dependency and resolve the current user from the database.
6. `/api/v1/providers/status` returns configured/not-configured metadata only. It does not make provider calls and does not expose key values.

## Data boundaries

- SQLAlchemy models store first-party user and trip data.
- Provider-sourced data must carry provider/source/freshness/provenance metadata when introduced.
- External provider IDs are secondary identifiers; internal UUID strings remain primary keys. The schema also reserves invitation, user-note, notification-preference, provider-configuration and provider-health records for the later collaboration/operations slices. Provider configuration rows contain non-secret settings only; credentials remain in environment/secret management.
- Geographic points keep portable latitude/longitude numeric fields. PostgreSQL migrations add generated PostGIS geometry columns with GIST indexes for spatial queries.
- Each stop stores local wall-clock times on its trip day; the trip day and destination carry IANA timezone identifiers. The itinerary engine will resolve UTC instants in a later slice.

## Authentication boundary

The first slice uses PBKDF2-HMAC-SHA256 with per-password random salts and JWT bearer access tokens. It is a functional authentication foundation, not the final production identity system. Email verification, reset/recovery, refresh-token rotation/revocation, abuse throttling and deployment-grade secret management remain hardening work.

## Provider boundary

Provider interfaces are declared separately from the business models. No external provider key is required to run the Phase 1 app. The registry makes the configured state visible without claiming an adapter is connected. Each provider adapter will be implemented in the relevant vertical slice and tested with both live test credentials and deterministic failure fixtures.
