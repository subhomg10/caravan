"use client";

import { afterBrowserPaint } from "@/lib/after-browser-paint";
import { GoogleRouteMap } from "@/components/google-route-map";
import { FormEvent, useEffect, useRef, useState } from "react";
import { API_BASE, AUTH_TOKEN_KEY, getApiError } from "@/lib/caravan-api";
import { INTERCITY_MODES, isIntercityMode, journeyDistance, journeyDuration, journeyMode, type IntercityJourney, type IntercityMode, type JourneyQuote, type SavedJourney } from "@/lib/intercity-journey";
import { downloadTripPdf } from "@/lib/trip-pdf";

type PlaceSuggestion = {
  place_id: string;
  text: string;
  main_text: string;
  secondary_text: string;
  types: string[];
};

type PlaceSelection = { place_id: string; label: string };
type RouteInfo = {
  status: "computed" | "external_map_only";
  mode: string;
  origin: string;
  destination: string;
  distance_meters: number | null;
  duration_seconds: number | null;
  google_maps_url: string;
  route_metrics_available?: boolean;
  encoded_polyline?: string | null;
  message?: string;
};
type Recommendation = {
  place_id: string;
  name: string;
  address: string;
  why: string;
  best_for: string;
  arrival_route: {
    status: RouteInfo["status"] | "pending_selection";
    distance_meters: number | null;
    duration_seconds: number | null;
    google_maps_url: string | null;
  };
};
type ItineraryStop = {
  place_id: string;
  display_name: string;
  formatted_address: string | null;
  coordinates: { latitude: number; longitude: number } | null;
  primary_type: string | null;
  types: string[];
  google_maps_uri: string | null;
  distance_m: number | null;
  start_time: string;
  duration_minutes: number;
  category: string;
  description: string;
  verification_required: boolean;
  route_to_next: RouteInfo | null;
};
type ItineraryDay = {
  day_number: number;
  date: string;
  title: string;
  summary: string;
  stops: ItineraryStop[];
};
type BudgetRange = { low: number; typical: number; high: number };
type JourneyMinimum = { journey: "same_state" | "interstate" | "international"; minimum: string; currency: string; fx_note: string | null };
type BudgetEstimate = {
  currency: string;
  traveller_count: number;
  per_person: BudgetRange | null;
  group: BudgetRange | null;
  known_group: BudgetRange;
  breakdown: { category: string; group: BudgetRange | null; known_group: BudgetRange | null }[];
  daily: { day_number: number; known_group: BudgetRange; complete: boolean }[];
  unresolved: string[];
  estimated_categories?: string[];
  assumptions: string[];
  target_budget: number;
  emergency_reserve: number;
  planned_spend_limit: number;
  discretionary_balance: number | null;
  budget_fit: "within_budget" | "provisional";
  estimate_note: string;
};
type PlanResult = {
  destination: { place_id: string; name: string; address: string | null; coordinates: { latitude: number; longitude: number }; google_maps_url: string | null; attribution: string };
  trip: { origin: string; origin_place_id: string; start_date: string; end_date: string; days: number; traveller_count: number; pace: string; interests: string[]; travel_mode: string; intercity_mode: IntercityMode; budget_target: string | null };
  arrival_route: IntercityJourney;
  days: ItineraryDay[];
  budget_estimate: BudgetEstimate;
  exclusions: { place_id: string; name: string; reason: string }[];
  sources: string[];
  notice: string;
  generated_at: string;
  model_version: string | null;
};

type ApiPayloadError = { detail?: string | { message?: string; code?: string } };

type SavedTripBrief = {
  destination: string;
  start_date: string | null;
  end_date: string | null;
  traveller_count: number;
  pace: string | null;
  interests: string[];
  budget_total: string | null;
  budget_currency: string;
  journey: SavedJourney | null;
};

const INTERCITY_MODE_KEY = "caravan.plan.intercity-mode";
const PLANNER_DRAFT_KEY = "caravan.plan.brief.v1";

type PlaceChoice = { rule: "required" | "excluded"; label: string };

type PlannerDraft = {
  additionalPreferences?: string;
  placeChoices?: Record<string, PlaceChoice>;
  originId?: string;
  destinationId?: string;
  originText?: string;
  destinationText?: string;
  startDate: string;
  endDate: string;
  travellers: string;
  pace: string;
  interests: string[];
  budget: string;
  currency: string;
  assumedRate: string;
  travelMode: string;
  intercityMode: IntercityMode | "";
  costs: Record<string, string>;
  rooms: string;
  intercityQuotes: Partial<Record<IntercityMode, JourneyQuote>>;
  alternativeStay: string;
  alternativeNight: string;
};

const COST_FIELDS = [
  ["room_night", "Accommodation per room per night"],
  ["meals_person_day", "All meals per person per day"],
  ["local_group_day", "All local transport for the group per day"],
  ["activity_person", "Admission and extras per person per activity"],
  ["other_group", "Other costs for the group"],
] as const;

const INTEREST_OPTIONS = [
  ["food", "Food"], ["culture", "Culture"], ["history", "History"], ["nature", "Nature"],
  ["adventure", "Adventure"], ["shopping", "Shopping"], ["art", "Art & design"],
  ["photography", "Photography"], ["relaxation", "Slow travel"], ["nightlife", "Nightlife"], ["family", "Family"],
] as const;

const PACE_OPTIONS = [
  { value: "relaxed", label: "Easy-going", detail: "Fewer stops, more breathing room" },
  { value: "balanced", label: "Balanced", detail: "A thoughtful mix of seeing and resting" },
  { value: "packed", label: "Full days", detail: "Fit more into each day" },
] as const;

const TRAVEL_MODES = [
  { value: "drive", label: "Car" },
  { value: "transit", label: "Public transit" },
  { value: "walk", label: "Walk" },
  { value: "bicycle", label: "Cycle" },
] as const;

function localDateOffset(days: number): string {
  const date = new Date();
  date.setDate(date.getDate() + days);
  const year = date.getFullYear();
  const month = String(date.getMonth() + 1).padStart(2, "0");
  const day = String(date.getDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
}

function newSessionToken(): string {
  if (typeof crypto !== "undefined" && "randomUUID" in crypto) return crypto.randomUUID();
  return `${Date.now()}-${Math.random().toString(36).slice(2)}`;
}

function PlacePicker({
  label,
  value,
  placeholder,
  selected,
  onValueChange,
  onSelect,
}: {
  label: string;
  value: string;
  placeholder: string;
  selected: PlaceSelection | null;
  onValueChange: (value: string) => void;
  onSelect: (selection: PlaceSelection | null) => void;
}) {
  const [suggestions, setSuggestions] = useState<PlaceSuggestion[]>([]);
  const [activeIndex, setActiveIndex] = useState(-1);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [searched, setSearched] = useState(false);
  const sessionToken = useRef(newSessionToken());
  const abortRef = useRef<AbortController | null>(null);
  const inputId = `place-${label.toLowerCase().replace(/[^a-z0-9]+/g, "-")}`;

  useEffect(() => afterBrowserPaint(() => {
    const clean = value.trim();
    if (clean.length < 2 || selected?.label === value) {
      setSuggestions([]);
      setError(null);
      setSearched(false);
      setLoading(false);
      return;
    }
    const controller = new AbortController();
    abortRef.current?.abort();
    abortRef.current = controller;
    const timer = window.setTimeout(async () => {
      setLoading(true);
      setError(null);
      setSearched(false);
      try {
        const params = new URLSearchParams({
          query: clean,
          language_code: typeof navigator !== "undefined" ? navigator.language || "en" : "en",
          session_token: sessionToken.current,
        });
        const response = await fetch(`${API_BASE}/destinations/autocomplete?${params.toString()}`, {
          headers: { Accept: "application/json" },
          cache: "no-store",
          signal: AbortSignal.any([controller.signal, AbortSignal.timeout(25_000)]),
        });
        if (!response.ok) throw new Error(await getApiError(response, "Destination search is unavailable"));
        const payload = await response.json() as { suggestions?: PlaceSuggestion[] };
        setSuggestions(Array.isArray(payload.suggestions) ? payload.suggestions : []);
        setActiveIndex(-1);
        setSearched(true);
      } catch (cause) {
        if (cause instanceof DOMException && cause.name === "AbortError") return;
        setSuggestions([]);
        setError(cause instanceof Error ? cause.message : "Destination search is temporarily unavailable.");
      } finally {
        if (!controller.signal.aborted) setLoading(false);
      }
    }, 320);
    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }), [value, selected?.label]);

  function choose(item: PlaceSuggestion) {
    onValueChange(item.text);
    onSelect({ place_id: item.place_id, label: item.text });
    setSuggestions([]);
    setSearched(false);
    setError(null);
    sessionToken.current = newSessionToken();
  }

  return (
    <div className="smart-place-field">
      <label htmlFor={inputId}>{label}</label>
      <div className={`smart-place-input${selected ? " is-selected" : ""}`}>
        <span aria-hidden="true">⌖</span>
        <input
          id={inputId}
          value={value}
          onChange={(event) => { onValueChange(event.target.value); onSelect(null); }}
          onFocus={() => { if (!sessionToken.current) sessionToken.current = newSessionToken(); }}
          onKeyDown={(event) => {
            if (event.key === "ArrowDown" && suggestions.length) {
              event.preventDefault();
              setActiveIndex((current) => (current + 1) % suggestions.length);
            } else if (event.key === "ArrowUp" && suggestions.length) {
              event.preventDefault();
              setActiveIndex((current) => current <= 0 ? suggestions.length - 1 : current - 1);
            } else if (event.key === "Enter" && suggestions.length) {
              event.preventDefault();
              choose(suggestions[Math.max(0, activeIndex)]);
            } else if (event.key === "Escape") setSuggestions([]);
          }}
          placeholder={placeholder}
          autoComplete="off"
          role="combobox"
          aria-autocomplete="list"
          aria-expanded={suggestions.length > 0}
          aria-controls={`${inputId}-suggestions`}
          aria-activedescendant={activeIndex >= 0 && activeIndex < suggestions.length ? `${inputId}-suggestion-${activeIndex}` : undefined}
        />
        {loading && <span className="smart-input-spinner" aria-label="Searching" />}
        {selected && <span className="smart-selected-check" aria-label="Place selected">✓</span>}
      </div>
      {(suggestions.length > 0 || error || (searched && !suggestions.length)) && (
        <div className="smart-suggestion-list" id={`${inputId}-suggestions`} role="listbox">
          {suggestions.map((suggestion, index) => (
            <button
              type="button"
              role="option"
              id={`${inputId}-suggestion-${index}`}
              aria-selected={activeIndex === index}
              className={activeIndex === index ? "is-active" : ""}
              key={suggestion.place_id}
              onMouseEnter={() => setActiveIndex(index)}
              onClick={() => choose(suggestion)}
            >
              <span className="smart-suggestion-pin" aria-hidden="true">⌖</span>
              <span><strong>{suggestion.main_text}</strong><small>{suggestion.secondary_text}</small></span>
              <span aria-hidden="true">↗</span>
            </button>
          ))}
          {error && <p role="alert">{error}</p>}
          {!error && searched && !suggestions.length && <p>No matching places. Try adding the state or country.</p>}
          {suggestions.length > 0 && <small className="smart-google-attribution">Google Maps</small>}
        </div>
      )}
      {selected && <small className="smart-field-confirmation">Selected from Google Maps</small>}
    </div>
  );
}

async function readJson<T>(response: Response, fallback: string): Promise<T> {
  if (!response.ok) {
    let payload: ApiPayloadError = {};
    try { payload = await response.json() as ApiPayloadError; } catch { /* use fallback */ }
    if (typeof payload.detail === "string") throw new Error(payload.detail);
    if (payload.detail?.message) throw new Error(payload.detail.message);
    throw new Error(`${fallback} (HTTP ${response.status}).`);
  }
  return await response.json() as T;
}

function money(value: number, currency: string): string {
  try {
    return new Intl.NumberFormat(currency === "INR" ? "en-IN" : undefined, { style: "currency", currency, minimumFractionDigits: 0, maximumFractionDigits: 2 }).format(value);
  } catch {
    return `${Math.round(value).toLocaleString()} ${currency}`;
  }
}

function formatDate(value: string): string {
  return new Intl.DateTimeFormat(undefined, { day: "numeric", month: "short", year: "numeric" }).format(new Date(`${value}T00:00:00`));
}

function dateRange(start: string, end: string): string {
  return start === end ? formatDate(start) : `${formatDate(start)} – ${formatDate(end)}`;
}

function distanceLabel(meters: number | null): string {
  if (meters === null || !Number.isFinite(meters)) return "Route distance unavailable";
  return meters >= 1000 ? `${(meters / 1000).toFixed(1)} km` : `${Math.round(meters)} m`;
}

function durationLabel(seconds: number | null): string {
  if (seconds === null || !Number.isFinite(seconds)) return "Travel time unavailable";
  const minutes = Math.max(1, Math.round(seconds / 60));
  if (minutes < 60) return `${minutes} min`;
  const hours = Math.floor(minutes / 60);
  const remaining = minutes % 60;
  return remaining ? `${hours} hr ${remaining} min` : `${hours} hr`;
}

function routeModeLabel(mode: string): string {
  return ({ drive: "Drive", transit: "Public transit", walk: "Walk", bicycle: "Cycle" } as Record<string, string>)[mode] || mode;
}

function RoutePill({ route }: { route: RouteInfo }) {
  return (
    <div className="smart-route-leg">
      <span className="smart-route-line" aria-hidden="true" />
      <div>
        <strong>{route.status === "computed" ? `${distanceLabel(route.distance_meters)} · ${durationLabel(route.duration_seconds)}` : "Route ready in Maps"}</strong>
        <small>{routeModeLabel(route.mode)}{route.status === "external_map_only" ? " · live estimate unavailable" : " · Google Routes"}</small>
      </div>
      <a href={route.google_maps_url} target="_blank" rel="noreferrer">Open route ↗</a>
    </div>
  );
}

function BudgetPanel({ budget }: { budget: BudgetEstimate }) {
  const format = (amount: number) => money(amount, budget.currency);
  const range = (amount: BudgetRange) => `${format(amount.low)} – ${format(amount.high)}`;
  const estimated = new Set(budget.estimated_categories);
  return (
    <section className="smart-budget-panel">
      <div className="smart-panel-heading">
        <div><span className="smart-kicker">THE MONEY, MADE CLEARER</span><h3>What this trip could cost</h3></div>
        <span className={`smart-budget-fit fit-${budget.budget_fit}`}>{budget.group ? (estimated.size ? "Within budget at estimated costs" : "Within entered budget") : "Provisional estimate"}</span>
      </div>
      <div className="smart-budget-main">
        <div>
          <small>{budget.group ? "ESTIMATED GROUP TOTAL" : "KNOWN GROUP SUBTOTAL"}</small>
          <strong>{format(budget.known_group.typical)}</strong>
          <span>{range(budget.known_group)}</span>
        </div>
        <div>
          <small>PER PERSON</small>
          <strong>{budget.per_person ? format(budget.per_person.typical) : "Unresolved"}</strong>
          {budget.per_person && <span>{range(budget.per_person)}</span>}
        </div>
      </div>
      <div className="smart-budget-breakdown">
        {budget.breakdown.map((item) => (
          <div key={item.category}>
            <span>{item.category}</span>
            <strong>{item.group ? format(item.group.typical) : "Unresolved"}</strong>
            {estimated.has(item.category) && <small>Caravan allowance · {item.group ? range(item.group) : "partial estimate"}</small>}
            {item.group && <small>{range(item.group)}</small>}
            {item.known_group && <small>Known: {range(item.known_group)}</small>}
          </div>
        ))}
      </div>
      <div className="smart-budget-target"><span>Your budget</span><strong>{format(budget.target_budget)}</strong></div>
      <div className="smart-budget-target"><span>Protected emergency reserve</span><strong>{format(budget.emergency_reserve)}</strong></div>
      <div className="smart-budget-target"><span>Spending limit after reserve</span><strong>{format(budget.planned_spend_limit)}</strong></div>
      {budget.discretionary_balance !== null && <div className="smart-budget-target"><span>Remaining after upper estimates</span><strong>{format(budget.discretionary_balance)}</strong></div>}
      {budget.unresolved.length > 0 && <p className="smart-budget-note">Costs to verify: {budget.unresolved.join(", ")}.</p>}
      {budget.assumptions.length > 0 && (
        <div className="smart-budget-assumptions"><strong>Assumptions</strong>{budget.assumptions.map((assumption) => <p key={assumption}>{assumption}</p>)}</div>
      )}
      <p className="smart-budget-note">{budget.estimate_note}</p>
    </section>
  );
}

function JourneyOverview({ journey, onRetry, status }: {
  journey: IntercityJourney;
  onRetry: () => void;
  status: string | null;
}) {
  const mode = journeyMode(journey.mode);
  const estimated = journey.status === "estimated";
  return (
    <div className="smart-arrival-panel">
      <span className="smart-kicker">JOURNEY OVERVIEW</span>
      <h3>{journey.origin}<br /><em>to {journey.destination}</em></h3>
      <p className="smart-route-fallback">{mode.label} · {estimated ? "Approximate estimate" : journey.status === "computed" ? "Google Maps" : "Journey unavailable"}</p>
      <div className="smart-arrival-metrics">
        <div><strong>{journeyDistance(journey.distance_meters, estimated)}</strong><small>{mode.distance}</small></div>
        <div><strong>{journeyDuration(journey.duration_seconds, estimated)}</strong><small>{mode.duration}</small></div>
      </div>
      {(journey.origin_hub || journey.destination_hub) && <p className="smart-route-fallback">{journey.origin_hub || "Departure hub unavailable"} → {journey.destination_hub || "Arrival hub unavailable"}</p>}
      {journey.mode === "flight" && journey.total_duration_seconds !== null && <>
        <p className="smart-route-fallback">Check-in buffer {journeyDuration(journey.check_in_seconds)} · Airport transfers {journeyDuration(journey.transfer_seconds)}</p>
        <p className="smart-route-fallback">Estimated total journey time {journeyDuration(journey.total_duration_seconds, true)}</p>
      </>}
      <p className="smart-route-fallback">{journey.message}</p>
      {journey.google_maps_url && <a className="smart-route-button" href={journey.google_maps_url} target="_blank" rel="noreferrer">{journey.mode === "train" ? "Check transit in Google Maps" : "Open full route in Google Maps"} <span>↗</span></a>}
      {journey.status === "unavailable" && <button className="button-quiet" type="button" onClick={onRetry} disabled={status === "Checking journey…"}>Retry journey</button>}
      {status && <p className="smart-route-fallback" role="status">{status}</p>}
    </div>
  );
}

function PlanResults({ result, onEdit, onRetryJourney, journeyStatus }: {
  result: PlanResult;
  onEdit: () => void;
  onRetryJourney: () => void;
  journeyStatus: string | null;
}) {
  const [openMapDay, setOpenMapDay] = useState<number | null>(null);
  return (
    <section className="smart-results" aria-live="polite">
      <div className="smart-results-heading">
        <div>
          <span className="smart-kicker"><i /> {result.budget_estimate.budget_fit === "provisional" ? "PROVISIONAL TRIP PLAN" : "YOUR TRIP PLAN IS READY"}</span>
          <h2>{result.destination.name}<br /><em>is calling.</em></h2>
          <p>{result.destination.address || result.destination.name} · {dateRange(result.trip.start_date, result.trip.end_date)} · {result.trip.traveller_count} {result.trip.traveller_count === 1 ? "traveller" : "travellers"}</p>
        </div>
        <div className="smart-results-actions">
          <button type="button" className="smart-download-button" onClick={() => downloadTripPdf(result)}>
            <span aria-hidden="true">↓</span> Download trip PDF
          </button>
          <button type="button" className="smart-edit-button" onClick={onEdit}>Edit trip brief ↗</button>
        </div>
      </div>

      <div className="smart-results-grid">
        <div className="smart-itinerary-column">
          <div className="smart-section-title"><div><span className="smart-kicker">DAY BY DAY</span><h3>A route through the good bits.</h3></div><span>{result.days.length} days · {result.days.reduce((total, day) => total + day.stops.length, 0)} stops</span></div>
          {result.days.map((day, index) => {
            const legs = day.stops.flatMap((stop) => stop.route_to_next?.encoded_polyline ? [stop.route_to_next.encoded_polyline] : []);
            return (
            <article className="smart-day-card" key={day.day_number}>
              <div className="smart-day-header">
                <span>DAY {String(day.day_number).padStart(2, "0")}</span>
                <div><h4>{day.title}</h4><p>{dateRange(day.date, day.date)}</p></div>
              </div>
              {day.summary && <p className="smart-day-summary">{day.summary}</p>}
              {legs.length > 0 && <div className="smart-day-summary">
                <button className="button-quiet" type="button" aria-expanded={openMapDay === day.day_number}
                  onClick={() => setOpenMapDay(openMapDay === day.day_number ? null : day.day_number)}>
                  {openMapDay === day.day_number ? "Hide day map" : "Show day map"}
                </button>
                {openMapDay === day.day_number && <GoogleRouteMap encodedPolyline={legs.join("\n")} />}
              </div>}
              {result.budget_estimate.daily[index] && <p className="smart-day-summary">
                {result.budget_estimate.daily[index].complete ? "Upper group estimate" : "Known upper group subtotal"}{" "}
                {money(result.budget_estimate.daily[index].known_group.high, result.budget_estimate.currency)}
              </p>}
              <div className="smart-stop-list">
                {day.stops.map((stop, index) => (
                  <div className="smart-stop-wrap" key={stop.place_id}>
                    <div className="smart-stop-card">
                      <div className="smart-stop-time"><strong>{stop.start_time}</strong><span>{stop.duration_minutes} min</span></div>
                      <div className="smart-stop-copy">
                        <span className="smart-stop-category">{stop.category.replace(/_/g, " ")}</span>
                        <h5>{stop.display_name}</h5>
                        {stop.formatted_address && <small className="smart-stop-address">{stop.formatted_address}</small>}
                        <p>{stop.description}</p>
                        <div className="smart-stop-links">
                          {stop.google_maps_uri && <a href={stop.google_maps_uri} target="_blank" rel="noreferrer">Place details ↗</a>}
                          <span>Google Maps place</span>
                        </div>
                      </div>
                    </div>
                    {index < day.stops.length - 1 && stop.route_to_next && <RoutePill route={stop.route_to_next} />}
                  </div>
                ))}
              </div>
            </article>
            );
          })}
        </div>

        <aside className="smart-summary-column">
          <JourneyOverview journey={result.arrival_route} onRetry={onRetryJourney} status={journeyStatus} />
          <BudgetPanel budget={result.budget_estimate} />
          {result.exclusions.length > 0 && <div className="smart-trust-note"><div><strong>Stops left out</strong><ul>{result.exclusions.map((stop) => <li key={stop.place_id}>{stop.name} · {stop.reason}</li>)}</ul></div></div>}
          <div className="smart-trust-note"><span>✓</span><div><strong>Real places, sensible routes.</strong><p>Venue suggestions come from Google Maps. Route metrics come from Google Routes when available.</p></div></div>
        </aside>
      </div>
      <div className="smart-results-footer"><p>{result.notice}</p><button type="button" onClick={onEdit}>Plan another trip ↗</button></div>
    </section>
  );
}

function TripGeneratingOverlay({ destination }: { destination: string }) {
  return (
    <div className="trip-generation-overlay" role="status" aria-live="polite">
      <div className="trip-generation-card">
        <span className="trip-generation-kicker"><i /> CARAVAN / ROUTE STUDIO</span>
        <div className="trip-generation-visual" aria-hidden="true">
          <div className="trip-generation-orbit orbit-a" /><div className="trip-generation-orbit orbit-b" />
          <div className="trip-generation-route"><span /><span /><span /></div>
          <div className="trip-generation-vehicle">✦</div>
        </div>
        <p className="trip-generation-label">PUTTING THE PIECES TOGETHER</p>
        <h2>Good trips take<br /><em>a little thought.</em></h2>
        <p className="trip-generation-copy">Caravan is mapping your days, checking the route details and working out a useful budget{destination ? ` for ${destination}` : ""}.</p>
        <div className="trip-generation-progress"><span /></div>
        <div className="trip-generation-steps"><span>DESTINATIONS</span><i /><span>ROUTES</span><i /><span>BUDGET</span></div>
      </div>
    </div>
  );
}

export function SmartPlanner({ variant = "page" }: { variant?: "home" | "page" }) {
  const [discoveryMode, setDiscoveryMode] = useState(false);
  const [originLabel, setOriginLabel] = useState("");
  const [origin, setOrigin] = useState<PlaceSelection | null>(null);
  const [destinationLabel, setDestinationLabel] = useState("");
  const [destination, setDestination] = useState<PlaceSelection | null>(null);
  const [startDate, setStartDate] = useState(localDateOffset(14));
  const [endDate, setEndDate] = useState(localDateOffset(17));
  const [travellers, setTravellers] = useState("2");
  const [pace, setPace] = useState("balanced");
  const [interests, setInterests] = useState<string[]>(["food", "culture", "nature"]);
  const [additionalPreferences, setAdditionalPreferences] = useState("");
  const [placeChoices, setPlaceChoices] = useState<Record<string, PlaceChoice>>({});
  const [placeRuleQuery, setPlaceRuleQuery] = useState("");
  const [placeRuleType, setPlaceRuleType] = useState<"required" | "excluded">("required");
  const [budget, setBudget] = useState("");
  const [currency, setCurrency] = useState("INR");
  const [assumedRate, setAssumedRate] = useState("");
  const [minimumReply, setMinimumReply] = useState<{ key: string; minimum?: JourneyMinimum; error?: string; fxUnavailable?: boolean } | null>(null);
  const [minimumRetry, setMinimumRetry] = useState(0);
  const [costs, setCosts] = useState<Record<string, string>>({});
  const [rooms, setRooms] = useState("");
  const [intercityMode, setIntercityMode] = useState<IntercityMode | "">("");
  const [intercityQuotes, setIntercityQuotes] = useState<Partial<Record<IntercityMode, JourneyQuote>>>({});
  const [alternativeStay, setAlternativeStay] = useState("");
  const [alternativeNight, setAlternativeNight] = useState("");
  const [travelMode, setTravelMode] = useState("drive");
  const [recommendations, setRecommendations] = useState<Recommendation[]>([]);
  const [recommendationNotice, setRecommendationNotice] = useState<string | null>(null);
  const [result, setResult] = useState<PlanResult | null>(null);
  const [editing, setEditing] = useState(true);
  const [busy, setBusy] = useState<"recommend" | "plan" | "save" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [savedTripId, setSavedTripId] = useState<string | null>(null);
  const [savedTripNotice, setSavedTripNotice] = useState<string | null>(null);
  const [loadingSavedTrip, setLoadingSavedTrip] = useState(false);
  const [draftReady, setDraftReady] = useState(false);
  const [journeyStatus, setJourneyStatus] = useState<string | null>(null);
  const [tripJourneyPreview, setTripJourneyPreview] = useState<{ key: string; journey: IntercityJourney } | null>(null);
  const [checkingPreview, setCheckingPreview] = useState(false);

  useEffect(() => {
    const tripId = new URLSearchParams(window.location.search).get("trip");
    const controller = new AbortController();
    const resolve = async (place_id: string) => {
      const details = await fetch(`${API_BASE}/destinations/resolve`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ place_id }), signal: AbortSignal.any([controller.signal, AbortSignal.timeout(25_000)]),
      });
      const place = await readJson<{ display_name: string; formatted_address: string | null }>(details, "Could not resolve a saved location");
      return { place_id, label: place.formatted_address || place.display_name };
    };
    if (!tripId) {
      async function restoreDraft() {
        try {
          const mode = window.sessionStorage.getItem(INTERCITY_MODE_KEY);
          if (isIntercityMode(mode)) setIntercityMode(mode);
          const raw = window.sessionStorage.getItem(PLANNER_DRAFT_KEY);
          if (!raw) return;
          const draft = JSON.parse(raw) as Partial<PlannerDraft> | null;
          if (!draft || typeof draft !== "object") return;
          const textFields = [
            [draft.startDate, setStartDate], [draft.endDate, setEndDate], [draft.travellers, setTravellers],
            [draft.budget, setBudget], [draft.currency, setCurrency], [draft.assumedRate, setAssumedRate],
            [draft.rooms, setRooms], [draft.alternativeStay, setAlternativeStay], [draft.alternativeNight, setAlternativeNight],
          ] as const;
          for (const [value, setter] of textFields) if (typeof value === "string") setter(value);
          if (draft.pace && PACE_OPTIONS.some((option) => option.value === draft.pace)) setPace(draft.pace);
          if (draft.travelMode && TRAVEL_MODES.some((option) => option.value === draft.travelMode)) setTravelMode(draft.travelMode);
          if (draft.intercityMode && isIntercityMode(draft.intercityMode)) setIntercityMode(draft.intercityMode);
          if (Array.isArray(draft.interests)) {
            setInterests(INTEREST_OPTIONS.map(([id]) => id).filter((id) => draft.interests?.includes(id)));
          }
          if (typeof draft.additionalPreferences === "string") setAdditionalPreferences(draft.additionalPreferences.slice(0, 1500));
          const storedChoices = Object.entries(draft.placeChoices ?? {});
          setPlaceChoices(Object.fromEntries((["required", "excluded"] as const).flatMap((rule) =>
            storedChoices.filter(([id, choice]) => id && choice?.rule === rule && typeof choice.label === "string").slice(0, 20),
          )));
          const costs = Object.fromEntries(COST_FIELDS.flatMap(([key]) => {
            const value = draft.costs?.[key];
            return typeof value === "string" ? [[key, value]] : [];
          }));
          setCosts(costs);
          if (typeof draft.originText === "string") setOriginLabel(draft.originText);
          if (typeof draft.destinationText === "string") setDestinationLabel(draft.destinationText);
          const savedOrigin = typeof draft.originId === "string" && draft.originId ? resolve(draft.originId) : null;
          const savedDestination = typeof draft.destinationId === "string" && draft.destinationId ? resolve(draft.destinationId) : null;
          if (!savedOrigin && !savedDestination) return;
          setLoadingSavedTrip(true);
          const [from, to] = await Promise.allSettled([savedOrigin, savedDestination]);
          if (controller.signal.aborted) return;
          if (from.status === "fulfilled" && from.value) {
            setOrigin(from.value);
            setOriginLabel(from.value.label);
          }
          if (to.status === "fulfilled" && to.value) {
            setDestination(to.value);
            setDestinationLabel(to.value.label);
          }
          if (from.status === "fulfilled" && from.value && to.status === "fulfilled" && to.value) {
            const validQuotes = INTERCITY_MODES.flatMap(({ value }) => {
              const quote = draft.intercityQuotes?.[value];
              return quote && typeof quote.low === "string" && typeof quote.typical === "string" && typeof quote.high === "string"
                ? [[value, quote] as const] : [];
            });
            setIntercityQuotes(Object.fromEntries(validQuotes));
          }
          if (from.status === "rejected" || to.status === "rejected") setError("Select the unresolved location again to continue your saved brief.");
        } catch {
          // An unavailable or malformed browser draft must leave the form usable.
        } finally {
          if (!controller.signal.aborted) {
            setDraftReady(true);
            setLoadingSavedTrip(false);
          }
        }
      }
      void restoreDraft();
      return () => controller.abort();
    }
    async function loadTrip() {
      setLoadingSavedTrip(true);
      try {
        const token = window.localStorage.getItem(AUTH_TOKEN_KEY);
        if (!token) throw new Error("Sign in from My Trips to load the saved journey.");
        const response = await fetch(`${API_BASE}/trips/${encodeURIComponent(tripId!)}`, {
          headers: { Authorization: `Bearer ${token}` },
          signal: AbortSignal.any([controller.signal, AbortSignal.timeout(25_000)]),
        });
        const trip = await readJson<SavedTripBrief>(response, "Could not load the saved trip");
        if (controller.signal.aborted) return;
        setSavedTripId(tripId);
        setDestinationLabel(trip.destination);
        if (trip.start_date && trip.end_date) {
          setStartDate(trip.start_date);
          setEndDate(trip.end_date);
        }
        setTravellers(String(trip.traveller_count));
        setPace(trip.pace || "balanced");
        setInterests(trip.interests);
        setBudget(trip.budget_total || "");
        setCurrency(trip.budget_currency);
        const saved = trip.journey;
        if (!saved) {
          setSavedTripNotice("Choose your starting point, destination and intercity mode to calculate this saved journey.");
          return;
        }
        setIntercityMode(saved.intercity_mode);
        setTravelMode(saved.travel_mode);
        const [from, to] = await Promise.all([resolve(saved.origin_place_id), resolve(saved.destination_place_id)]);
        if (controller.signal.aborted) return;
        setOrigin(from);
        setOriginLabel(from.label);
        setDestination(to);
        setDestinationLabel(to.label);
        if (saved.quote_currency === trip.budget_currency) setIntercityQuotes(saved.intercity_by_mode);
      } catch (cause) {
        if (!controller.signal.aborted) setError(cause instanceof Error ? cause.message : "Could not load the saved journey.");
      } finally {
        if (!controller.signal.aborted) setLoadingSavedTrip(false);
      }
    }
    void loadTrip();
    return () => controller.abort();
  }, []);

  const budgetCurrency = currency.trim().toUpperCase();
  const currencyValid = /^[A-Z]{3}$/.test(budgetCurrency);
  const validBudget = /^(?:\d{1,12}(?:\.\d{1,2})?|\.\d{1,2})$/.test(budget.trim()) && Number(budget) > 0;
  const originId = origin?.place_id;
  const destinationId = destination?.place_id;
  useEffect(() => {
    if (!draftReady) return;
    const draft = {
      additionalPreferences,
      placeChoices,
      originId, destinationId, originText: originId ? undefined : originLabel, destinationText: destinationId ? undefined : destinationLabel,
      startDate, endDate, travellers, pace, interests, budget, currency, assumedRate, travelMode, intercityMode,
      costs, rooms, intercityQuotes, alternativeStay, alternativeNight,
    } satisfies PlannerDraft;
    try { window.sessionStorage.setItem(PLANNER_DRAFT_KEY, JSON.stringify(draft)); }
    catch { /* Keep the current form usable if browser storage is full or unavailable. */ }
  }, [draftReady, additionalPreferences, placeChoices, originId, destinationId, originLabel, destinationLabel, startDate, endDate, travellers,
    pace, interests, budget, currency, assumedRate, travelMode, intercityMode, costs, rooms,
    intercityQuotes, alternativeStay, alternativeNight]);
  const journeyKey = originId && destinationId && intercityMode ? JSON.stringify([originId, destinationId, intercityMode]) : null;
  const rate = budgetCurrency !== "INR" ? assumedRate : "";
  const rateValid = !rate || (/^(?:\d{1,6}(?:\.\d{1,8})?|\.\d{1,8})$/.test(rate) && Number(rate) > 0);
  const minimumKey = originId && destinationId && currencyValid && rateValid
    ? JSON.stringify([originId, destinationId, budgetCurrency, rate, minimumRetry]) : null;
  const currentReply = minimumReply?.key === minimumKey ? minimumReply : null;
  const minimum = currentReply?.minimum;
  const minimumLabel = minimum ? money(Number(minimum.minimum), minimum.currency) : "";
  const budgetError = !validBudget
    ? "Enter a total budget greater than zero with up to two decimal places."
    : minimum && Number(budget) < Number(minimum.minimum)
      ? minimum.journey === "same_state"
        ? `Your minimum budget for this journey is ${minimumLabel}. Please enter ${minimumLabel} or more.`
        : `Your minimum budget for ${minimum.journey} travel is ${minimumLabel}.`
      : null;

  useEffect(() => {
    if (!minimumKey) return;
    const controller = new AbortController();
    const timer = window.setTimeout(async () => {
      try {
        const response = await fetch(`${API_BASE}/planner/budget-minimum`, {
          method: "POST",
          headers: { "Content-Type": "application/json", Accept: "application/json" },
          body: JSON.stringify({
            origin_place_id: originId, destination_place_id: destinationId,
            budget_currency: budgetCurrency, assumed_inr_rate: rate || null,
          }),
          signal: AbortSignal.any([controller.signal, AbortSignal.timeout(35_000)]),
        });
        if (controller.signal.aborted) return;
        if (response.ok) {
          const minimum = await response.json() as JourneyMinimum;
          if (!controller.signal.aborted) setMinimumReply({ key: minimumKey, minimum });
          return;
        }
        const payload = await response.json() as ApiPayloadError;
        const detail = typeof payload.detail === "object" ? payload.detail : null;
        if (!controller.signal.aborted) setMinimumReply({
          key: minimumKey,
          error: detail?.message || "Caravan could not verify the minimum budget.",
          fxUnavailable: detail?.code === "journey_budget_fx_unavailable",
        });
      } catch {
        if (!controller.signal.aborted) setMinimumReply({ key: minimumKey, error: "Caravan could not verify the minimum budget. Try again." });
      }
    }, 250);
    return () => { window.clearTimeout(timer); controller.abort(); };
  }, [minimumKey, originId, destinationId, budgetCurrency, rate]);

  function toggleInterest(id: string) {
    setInterests((current) => current.includes(id) ? current.filter((item) => item !== id) : [...current, id]);
  }

  function validateBrief(generating = false): string | null {
    if (!origin) return "Choose your starting point from the Google Maps suggestions.";
    if (!intercityMode) return "Choose how you are travelling between cities.";
    if (!startDate || !endDate || endDate < startDate) return "Choose a valid start and end date.";
    if ((new Date(`${endDate}T00:00:00`).getTime() - new Date(`${startDate}T00:00:00`).getTime()) / 86_400_000 > 13) return "Caravan currently plans trips up to 14 days.";
    if (!interests.length) return "Choose at least one thing you enjoy doing.";
    if (!currencyValid) return "Use a three-letter currency code, such as INR or USD.";
    if (generating || budget.trim()) {
      if (generating && budgetError) return budgetError;
      if (!validBudget) return "Enter a valid total budget.";
    }
    if (generating && !minimum) return "Caravan needs to verify the minimum budget for the selected journey.";
    return null;
  }

  async function findDestinations(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const validation = validateBrief();
    if (validation) { setError(validation); return; }
    setBusy("recommend");
    setError(null);
    setRecommendationNotice(null);
    setRecommendations([]);
    if (destination) setIntercityQuotes({});
    setDestination(null);
    setDestinationLabel("");
    try {
      const response = await fetch(`${API_BASE}/planner/destinations`, {
        method: "POST",
        signal: AbortSignal.timeout(90_000),
        headers: { "Content-Type": "application/json", Accept: "application/json" },
        body: JSON.stringify({
          origin_place_id: origin!.place_id,
          origin_label: origin!.label,
          start_date: startDate,
          end_date: endDate,
          traveller_count: Number(travellers),
          pace,
          interests,
          budget_total: budget.trim() ? Number(budget) : null,
          budget_currency: currency.trim().toUpperCase(),
          travel_mode: travelMode,
          intercity_mode: intercityMode,
        }),
      });
      const payload = await readJson<{ recommendations: Recommendation[]; notice: string }>(response, "Destination suggestions could not be generated");
      setRecommendations(payload.recommendations);
      setRecommendationNotice(payload.notice);
      if (!payload.recommendations.length) setError("Caravan could not verify destination suggestions for this starting point.");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Destination suggestions could not be generated.");
    } finally {
      setBusy(null);
    }
  }

  async function generatePlan(event?: { preventDefault: () => void }) {
    event?.preventDefault();
    const validation = validateBrief(true);
    if (validation) { setError(validation); return; }
    if (!destination) { setError("Choose a destination from the Google Maps suggestions before building the itinerary."); return; }
    if (alternativeStay.trim() && !alternativeNight) { setError("Enter the room rate for the approved stay alternative."); return; }
    setBusy("plan");
    setError(null);
    const costRanges = Object.fromEntries(Object.entries(costs)
      .filter(([, value]) => value !== "")
      .map(([key, value]) => [key, { low: value, typical: value, high: value }]));
    try {
      const response = await fetch(`${API_BASE}/planner/generate`, {
        method: "POST",
        signal: AbortSignal.timeout(180_000),
        headers: { "Content-Type": "application/json", Accept: "application/json" },
        body: JSON.stringify({
          destination_place_id: destination.place_id,
          extra_preferences: additionalPreferences,
          must_visit_place_ids: Object.keys(placeChoices).filter((id) => placeChoices[id].rule === "required"),
          excluded_place_ids: Object.keys(placeChoices).filter((id) => placeChoices[id].rule === "excluded"),
          destination_label: destination.label,
          origin_place_id: origin!.place_id,
          origin: origin!.label,
          start_date: startDate,
          end_date: endDate,
          traveller_count: Number(travellers),
          pace,
          interests,
          budget_total: budget,
          budget_currency: budgetCurrency,
          assumed_inr_rate: rate || null,
          costs: {
            ...costRanges,
            ...(rooms ? { room_count: Number(rooms) } : {}),
            intercity_by_mode: intercityQuotes,
            lodging_alternatives: alternativeStay.trim() && alternativeNight
              ? { [alternativeStay.trim()]: { low: alternativeNight, typical: alternativeNight, high: alternativeNight } } : {},
          },
          travel_mode: travelMode,
          intercity_mode: intercityMode,
        }),
      });
      const payload = await readJson<PlanResult>(response, "Your trip plan could not be generated");
      if (payload.arrival_route?.mode !== intercityMode || payload.trip?.intercity_mode !== intercityMode) {
        throw new Error("The server did not return the requested intercity mode. Your trip brief is still available.");
      }
      if (payload.budget_estimate.budget_fit === "provisional" && result?.budget_estimate.budget_fit === "within_budget") {
        setError(`This change leaves costs unresolved for ${payload.budget_estimate.unresolved.join(", ")}. Your last plan is still available.`);
        return;
      }
      setResult(payload);
      setJourneyStatus(null);
      setEditing(false);
      setRecommendations([]);
      window.setTimeout(() => document.getElementById("smart-plan-results")?.scrollIntoView({ behavior: "smooth", block: "start" }), 80);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Your trip plan could not be generated.");
    } finally {
      setBusy(null);
    }
  }

  function editBrief() {
    setEditing(true);
    setError(null);
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  function changeIntercityMode(value: string) {
    if (!isIntercityMode(value)) return;
    setIntercityMode(value);
    setSavedTripNotice(null);
    if (!savedTripId) {
      try { window.sessionStorage.setItem(INTERCITY_MODE_KEY, value); } catch { /* The selection remains in the form. */ }
    }
  }

  async function saveJourney() {
    if (!savedTripId || !originId || !destinationId || !intercityMode || !currencyValid) return;
    setBusy("save");
    setError(null);
    setSavedTripNotice(null);
    try {
      const token = window.localStorage.getItem(AUTH_TOKEN_KEY);
      if (!token) throw new Error("Sign in from My Trips to save this journey.");
      const response = await fetch(`${API_BASE}/trips/${encodeURIComponent(savedTripId)}`, {
        method: "PATCH", headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
        signal: AbortSignal.timeout(35_000),
        body: JSON.stringify({
          journey: {
            origin_place_id: originId, destination_place_id: destinationId, intercity_mode: intercityMode,
            travel_mode: travelMode, quote_currency: budgetCurrency, intercity_by_mode: intercityQuotes,
          } satisfies SavedJourney,
        }),
      });
      await readJson<SavedTripBrief>(response, "Could not save the journey");
      setSavedTripNotice("Journey choices saved to My Trips.");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not save the journey.");
    } finally {
      setBusy(null);
    }
  }

  async function retryJourney() {
    if (!result) return;
    setJourneyStatus("Checking journey…");
    try {
      const arrival_route = await requestJourney(result.trip.origin_place_id, result.destination.place_id, result.trip.intercity_mode);
      if (arrival_route.total_duration_seconds !== null && arrival_route.total_duration_seconds >= result.trip.days * 86400) {
        throw new Error("The current journey estimate fills the selected dates. Edit the trip to allow more travel time.");
      }
      setResult((current) => current === result ? { ...result, arrival_route } : current);
      setJourneyStatus(null);
    } catch (cause) {
      setJourneyStatus(cause instanceof Error ? cause.message : "The journey could not be recalculated.");
    }
  }

  async function requestJourney(origin_place_id: string, destination_place_id: string, intercity_mode: IntercityMode) {
    const response = await fetch(`${API_BASE}/planner/journey`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      signal: AbortSignal.timeout(75_000),
      body: JSON.stringify({ origin_place_id, destination_place_id, intercity_mode }),
    });
    return readJson<IntercityJourney>(response, "Could not recalculate the journey");
  }

  async function previewSavedJourney() {
    if (!journeyKey || !originId || !destinationId || !intercityMode) return;
    setCheckingPreview(true);
    setError(null);
    try {
      const journey = await requestJourney(originId, destinationId, intercityMode);
      setTripJourneyPreview({ key: journeyKey, journey });
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "The journey could not be recalculated.");
    } finally {
      setCheckingPreview(false);
    }
  }

  const canBuild = Boolean(destination && origin && intercityMode && minimum && !budgetError && !busy && !loadingSavedTrip);
  const today = localDateOffset(0);

  return (
    <section className={`smart-planner page-wrap${variant === "home" ? " smart-planner-home" : " smart-planner-page"}`}>
      {busy === "plan" && <TripGeneratingOverlay destination={destination?.label || destinationLabel} />}
      <div className="smart-planner-intro">
        <span className="eyebrow"><span className="eyebrow-dot" /> THE SMART TRIP PLANNER</span>
        <h1>{variant === "home" ? <>Less guessing.<br /><em>More going.</em></> : <>Let’s plan a trip<br /><em>that makes sense.</em></>}</h1>
        <p>Get destination ideas, a day-by-day itinerary, routes between stops and a budget range — built around your starting point, dates and travel style.</p>
        <div className="smart-core-points"><span><i>01</i> Find the right place</span><span><i>02</i> Map each day</span><span><i>03</i> Know the likely spend</span></div>
      </div>

      {editing && (
        <div className="smart-planner-card">
          <div className="smart-planner-card-top">
            <div><span className="smart-kicker">YOUR TRIP BRIEF</span><h2>Where do we start?</h2></div>
            <span className="smart-step-count">01 <i>/</i> 03</span>
          </div>
          <div className="smart-mode-switch" role="group" aria-label="Destination choice">
            <button type="button" className={!discoveryMode ? "is-active" : ""} onClick={() => setDiscoveryMode(false)}>I know where I’m going</button>
            <button type="button" className={discoveryMode ? "is-active" : ""} onClick={() => { setDiscoveryMode(true); setError(null); }}>Help me choose somewhere</button>
          </div>

          <form className="smart-planner-form" onSubmit={discoveryMode ? findDestinations : generatePlan}>
            <fieldset disabled={loadingSavedTrip} style={{ display: "contents" }}>
            <div className="smart-place-grid">
              <PlacePicker
                label="Starting from"
                value={originLabel}
                placeholder="Your city, town or current stop"
                selected={origin}
                onValueChange={(value) => { setOriginLabel(value); if (origin) setIntercityQuotes({}); setOrigin(null); }}
                onSelect={setOrigin}
              />
              {!discoveryMode ? (
                <PlacePicker
                  label="Where to?"
                  value={destinationLabel}
                  placeholder="Search a destination"
                  selected={destination}
                  onValueChange={(value) => { setDestinationLabel(value); if (destination) setIntercityQuotes({}); setDestination(null); }}
                  onSelect={setDestination}
                />
              ) : (
                <div className="smart-discover-prompt"><span>✳</span><div><strong>Not fixed on a destination?</strong><small>We’ll suggest places that suit your time, interests and budget.</small></div></div>
              )}
            </div>

            <div className="smart-input-divider"><span>THE DETAILS THAT SHAPE IT</span></div>
            <div className="smart-trip-grid">
              <label className="smart-form-field"><span>Leaving</span><input type="date" value={startDate} min={today} onChange={(event) => setStartDate(event.target.value)} required /></label>
              <label className="smart-form-field"><span>Returning</span><input type="date" value={endDate} min={startDate || today} onChange={(event) => setEndDate(event.target.value)} required /></label>
              <label className="smart-form-field"><span>Travellers</span><select value={travellers} onChange={(event) => setTravellers(event.target.value)}>{Array.from({ length: 20 }, (_, index) => index + 1).map((count) => <option key={count} value={count}>{count} {count === 1 ? "person" : "people"}</option>)}</select></label>
              <label className="smart-form-field"><span>Getting around</span><select value={travelMode} onChange={(event) => setTravelMode(event.target.value)}>{TRAVEL_MODES.map((mode) => <option key={mode.value} value={mode.value}>{mode.label}</option>)}</select></label>
            </div>

            <div className="smart-trip-grid smart-secondary-fields">
              <label className="smart-form-field"><span>Travelling by</span>
                <select required value={intercityMode} onChange={(event) => changeIntercityMode(event.target.value)}>
                  <option value="" disabled hidden>Select intercity mode</option>
                  {INTERCITY_MODES.map((mode) => <option key={mode.value} value={mode.value}>{mode.label}</option>)}
                </select>
              </label>
              <label className="smart-form-field"><span>Your pace</span><select value={pace} onChange={(event) => setPace(event.target.value)}>{PACE_OPTIONS.map((option) => <option key={option.value} value={option.value}>{option.label}</option>)}</select></label>
              <div className="smart-form-field smart-budget-input">
                <label htmlFor="smart-budget">Your total budget</label>
                <div><input id="smart-budget" type="number" min="0.01" step="0.01" value={budget} onChange={(event) => setBudget(event.target.value)} placeholder="e.g. 30000" aria-describedby="smart-budget-minimum" aria-invalid={Boolean(destination && budgetError)} /><input aria-label="Budget currency" value={currency} maxLength={3} onChange={(event) => { setCurrency(event.target.value.toUpperCase()); setIntercityQuotes({}); }} /></div>
                <small id="smart-budget-minimum" aria-live="polite">
                  {minimum ? `Minimum required budget: ${minimumLabel}` : minimumKey && !currentReply ? "Checking the minimum budget…" : null}
                </small>
                {destination && (budgetError || currentReply?.error || !rateValid || !currencyValid) && <small className="smart-planner-error" role="alert">
                  {currentReply?.error || (!currencyValid ? "Use a three-letter currency code." : !rateValid ? "Enter a positive exchange rate with up to eight decimal places." : budgetError)}
                </small>}
                {currentReply?.error && !currentReply.fxUnavailable && <button type="button" className="button-quiet" onClick={() => setMinimumRetry((count) => count + 1)}>Check again</button>}
                {budgetCurrency !== "INR" && (currentReply?.fxUnavailable || assumedRate) && <label className="smart-form-field">
                  <span>{budgetCurrency} per 1 INR</span>
                  <input aria-label={`Assumed ${budgetCurrency} per 1 INR`} type="number" min="0.00000001" step="any" value={assumedRate} onChange={(event) => setAssumedRate(event.target.value)} />
                </label>}
              </div>
            </div>

            {(!discoveryMode || destination) && <details>
              <summary>Cost estimates and existing bookings</summary>
              <p className="smart-provider-note">Blank fields use Caravan’s planning allowances where available. Enter your quotes or existing bookings in {budgetCurrency} to replace them. Use 0 only when there is no charge.</p>
              <div className="smart-trip-grid">
                {COST_FIELDS.map(([key, label]) => <label key={key} className="smart-form-field">
                  <span>{label}</span>
                  <input type="number" inputMode="decimal" min="0" max="9999999999.99" step="0.01" value={costs[key] ?? ""} onChange={(event) => setCosts((current) => ({ ...current, [key]: event.target.value }))} />
                </label>)}
                <label className="smart-form-field"><span>Rooms</span><input type="number" min="1" max="20" step="1" placeholder={String(Math.ceil(Number(travellers) / 2))} value={rooms} onChange={(event) => setRooms(event.target.value)} /></label>
              </div>
              <p className="smart-provider-note">Enter a whole-group round-trip amount for each mode you want to compare. Include your booking once in the amount for its mode. Changing modes uses that mode’s amount.</p>
              <div className="smart-trip-grid">
                {INTERCITY_MODES.map(({ value }) => <label key={value} className="smart-form-field">
                  <span>Round-trip {value} cost</span>
                  <input type="number" min="0" max="9999999999.99" step="0.01" value={intercityQuotes[value]?.typical ?? ""} onChange={(event) => {
                    const amount = event.target.value;
                    setIntercityQuotes((current) => {
                      const next = { ...current };
                      if (amount === "") delete next[value];
                      else next[value] = { low: amount, typical: amount, high: amount };
                      return next;
                    });
                  }} />
                </label>)}
                <label className="smart-form-field"><span>Approved alternative stay</span><input value={alternativeStay} maxLength={100} onChange={(event) => setAlternativeStay(event.target.value)} /></label>
                {alternativeStay.trim() && <label className="smart-form-field"><span>Alternative room rate per night</span><input type="number" min="0" max="9999999999.99" step="0.01" value={alternativeNight} onChange={(event) => setAlternativeNight(event.target.value)} required /></label>}
              </div>
            </details>}

            <details>
              <summary>Visit choices and traveller needs</summary>
              <label className="smart-form-field"><span>Group, dietary, or accessibility preferences</span>
                <textarea value={additionalPreferences} maxLength={1500} onChange={(event) => setAdditionalPreferences(event.target.value)} />
              </label>
              <p className="smart-provider-note">Confirm dietary and accessibility needs directly with each venue.</p>
              <label className="smart-form-field"><span>Place choice</span><select value={placeRuleType} onChange={(event) => setPlaceRuleType(event.target.value === "excluded" ? "excluded" : "required")}><option value="required">Must visit</option><option value="excluded">Leave out</option></select></label>
              <PlacePicker label="Find a place for this choice" value={placeRuleQuery} placeholder="Search for a venue" selected={null}
                onValueChange={setPlaceRuleQuery} onSelect={(place) => {
                  if (!place) return;
                  setPlaceRuleQuery("");
                  if (placeChoices[place.place_id]?.rule !== placeRuleType && Object.values(placeChoices).filter((choice) => choice.rule === placeRuleType).length >= 20) {
                    setError("You can select up to 20 places for each choice.");
                    return;
                  }
                  setError(null);
                  setPlaceChoices((current) => ({ ...current, [place.place_id]: { rule: placeRuleType, label: place.label } }));
                }} />
              <ul>{Object.entries(placeChoices).map(([id, { rule, label }]) => (
                <li key={id}>{rule === "required" ? "Must visit" : "Leave out"} · {label}{" "}
                  <button type="button" className="button-quiet" aria-label={`Remove ${label} choice`} onClick={() => setPlaceChoices((current) => Object.fromEntries(Object.entries(current).filter(([placeId]) => placeId !== id)))}>Remove</button>
                </li>
              ))}</ul>
            </details>
            <fieldset className="smart-interest-fieldset">
              <legend>What are you into?</legend>
              <p>Pick a few. We’ll shape the days around them.</p>
              <div className="smart-interest-options">
                {INTEREST_OPTIONS.map(([id, label]) => (
                  <label key={id} className={interests.includes(id) ? "is-active" : ""}>
                    <input type="checkbox" checked={interests.includes(id)} onChange={() => toggleInterest(id)} />
                    <span>{label}</span>
                  </label>
                ))}
              </div>
            </fieldset>

            {error && <p className="smart-planner-error" role="alert">{error}</p>}
            {loadingSavedTrip && <p className="smart-provider-note" role="status">Loading saved journey…</p>}
            {savedTripNotice && <p className="smart-provider-note" role="status">{savedTripNotice}</p>}
            <div className="smart-form-footer">
              <div><span>✳</span><p>No account needed. Your plan is generated on request — not a static demo.</p></div>
              {result && <button type="button" className="button-quiet" disabled={Boolean(busy)} onClick={() => setEditing(false)}>Return to previous plan</button>}
              {savedTripId && <button type="button" className="button-quiet" disabled={Boolean(busy || !intercityMode || !originId || !destinationId || !currencyValid)} onClick={() => void saveJourney()}>{busy === "save" ? "Saving journey…" : "Save journey"}</button>}
              {savedTripId && <button type="button" className="button-quiet" disabled={Boolean(busy || checkingPreview || !journeyKey)} onClick={() => void previewSavedJourney()}>{checkingPreview ? "Checking journey…" : "Check journey"}</button>}
              <button type="submit" className="smart-submit-button" disabled={busy !== null || !intercityMode || (!discoveryMode && !canBuild)}>
                {busy === "recommend" ? "Finding destination ideas…" : busy === "plan" ? "Building your itinerary…" : discoveryMode ? "Find destinations" : "Build my trip plan"}
                <span aria-hidden="true">↗</span>
              </button>
            </div>
            </fieldset>
          </form>
          {tripJourneyPreview && tripJourneyPreview.key === journeyKey && <JourneyOverview journey={tripJourneyPreview.journey} onRetry={() => void previewSavedJourney()} status={checkingPreview ? "Checking journey…" : null} />}

          {recommendations.length > 0 && (
            <div className="smart-recommendations">
              <div className="smart-section-title"><div><span className="smart-kicker">A FEW PLACES TO CONSIDER</span><h3>Where could you go?</h3></div><span>{recommendations.length} ideas</span></div>
              <div className="smart-recommendation-grid">
                {recommendations.map((item) => {
                  const active = destination?.place_id === item.place_id;
                  return (
                    <article className={`smart-recommendation-card${active ? " is-picked" : ""}`} key={item.place_id}>
                      <span className="smart-recommendation-pin">⌖</span>
                      <small>{item.address}</small>
                      <h4>{item.name}</h4>
                      <p>{item.why}</p>
                      <div className="smart-recommendation-route">
                        <span>{intercityMode === "road" && item.arrival_route.status === "computed"
                          ? `${distanceLabel(item.arrival_route.distance_meters)} · ${durationLabel(item.arrival_route.duration_seconds)}`
                          : intercityMode === "road" && item.arrival_route.google_maps_url ? "Route details in Google Maps" : "Journey estimate after selection"}</span>
                        {intercityMode === "road" && item.arrival_route.google_maps_url && <a href={item.arrival_route.google_maps_url} target="_blank" rel="noreferrer" onClick={(event) => event.stopPropagation()}>Route ↗</a>}
                      </div>
                      <span className="smart-best-for">GOOD FOR · {item.best_for}</span>
                      <button type="button" onClick={() => { if (destinationId && destinationId !== item.place_id) setIntercityQuotes({}); setDestination({ place_id: item.place_id, label: item.name }); setDestinationLabel(item.name); setError(null); }}>
                        {active ? "Selected" : "Plan this destination"} <span>↗</span>
                      </button>
                    </article>
                  );
                })}
              </div>
              {recommendationNotice && <p className="smart-provider-note">{recommendationNotice}</p>}
              {destination && <button type="button" className="smart-build-recommendation" onClick={() => void generatePlan()} disabled={!canBuild}>Build the itinerary for {destination.label} ↗</button>}
            </div>
          )}
        </div>
      )}

      {result && !editing && <div id="smart-plan-results"><PlanResults result={result} onEdit={editBrief} onRetryJourney={() => void retryJourney()} journeyStatus={journeyStatus} /></div>}
    </section>
  );
}
