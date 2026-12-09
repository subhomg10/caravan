# Caravan

- Apply the smart planner's geographic minimum to provider-resolved place IDs. Ask for a more specific location when metadata is ambiguous. Use Frankfurter or an explicit traveller-supplied exchange rate.
- Validate whole-party high estimates against the budget less the 10% emergency reserve. Keep calculations deterministic. Gemini suggests places and schedules and supplies no financial totals.
- Preserve required stops and existing bookings. Missing required costs make a plan provisional. Reject known over-budget edits before committing a saved-trip revision.
- Verify budget changes from `apps/backend` with `python -m pytest` and from `apps/frontend` with `npm run typecheck`, `npm run lint`, and `npm run build`. The provider tests use `pytest-asyncio`. Use mocked provider data by default.
