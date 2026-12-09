"use client";

import { FormEvent, useEffect, useRef, useState } from "react";
import { API_BASE, getApiError } from "@/lib/caravan-api";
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
  message?: string;
};
type Recommendation = {
  place_id: string;
  name: string;
  address: string;
  why: string;
  best_for: string;
  arrival_route: RouteInfo;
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
type BudgetEstimate = {
  currency: string;
  traveller_count: number;
  per_person: BudgetRange;
  group: BudgetRange;
  breakdown: { category: string; per_person: BudgetRange; group: BudgetRange }[];
  assumptions: string[];
  target_budget: number | null;
  budget_fit: "within_budget" | "tight" | "above_budget" | null;
  estimate_note: string;
};
type PlanResult = {
  destination: { place_id: string; name: string; address: string | null; coordinates: { latitude: number; longitude: number }; google_maps_url: string | null; attribution: string };
  trip: { origin: string; start_date: string; end_date: string; days: number; traveller_count: number; pace: string; interests: string[]; travel_mode: string; budget_target: string | null };
  arrival_route: RouteInfo;
  days: ItineraryDay[];
  budget_estimate: BudgetEstimate;
  sources: string[];
  notice: string;
  generated_at: string;
  model_version: string | null;
};

type ApiPayloadError = { detail?: string | { message?: string } };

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

  useEffect(() => {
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
          signal: controller.signal,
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
  }, [value, selected?.label]);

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
              aria-selected={activeIndex === index}
              className={activeIndex === index ? "is-active" : ""}
              key={suggestion.place_id}
              onMouseEnter={() => setActiveIndex(index)}
              onClick={() => choose(suggestion)}
            >
              <span className="smart-suggestion-pin">⌖</span>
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
    return new Intl.NumberFormat(undefined, { style: "currency", currency, maximumFractionDigits: 0 }).format(value);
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
  const fitLabel = budget.budget_fit === "within_budget" ? "Looks within budget" : budget.budget_fit === "tight" ? "A little tight" : budget.budget_fit === "above_budget" ? "Over your target" : null;
  return (
    <section className="smart-budget-panel">
      <div className="smart-panel-heading">
        <div><span className="smart-kicker">THE MONEY, MADE CLEARER</span><h3>What this trip could cost</h3></div>
        {fitLabel && <span className={`smart-budget-fit fit-${budget.budget_fit}`}>{fitLabel}</span>}
      </div>
      <div className="smart-budget-main">
        <div>
          <small>ESTIMATED GROUP TOTAL</small>
          <strong>{money(budget.group.typical, budget.currency)}</strong>
          <span>{money(budget.group.low, budget.currency)} – {money(budget.group.high, budget.currency)}</span>
        </div>
        <div>
          <small>PER PERSON</small>
          <strong>{money(budget.per_person.typical, budget.currency)}</strong>
          <span>{money(budget.per_person.low, budget.currency)} – {money(budget.per_person.high, budget.currency)}</span>
        </div>
      </div>
      <div className="smart-budget-breakdown">
        {budget.breakdown.map((item) => (
          <div key={item.category}>
            <span>{item.category}</span>
            <strong>{money(item.group.typical, budget.currency)}</strong>
            <small>{money(item.group.low, budget.currency)} – {money(item.group.high, budget.currency)}</small>
          </div>
        ))}
      </div>
      {budget.target_budget !== null && (
        <div className="smart-budget-target"><span>Your target</span><strong>{money(budget.target_budget, budget.currency)}</strong></div>
      )}
      {budget.assumptions.length > 0 && (
        <div className="smart-budget-assumptions"><strong>Assumptions</strong>{budget.assumptions.map((assumption) => <p key={assumption}>{assumption}</p>)}</div>
      )}
      <p className="smart-budget-note">{budget.estimate_note}</p>
    </section>
  );
}

function PlanResults({ result, onEdit }: { result: PlanResult; onEdit: () => void }) {
  const routeLabel = routeModeLabel(result.trip.travel_mode);
  return (
    <section className="smart-results" aria-live="polite">
      <div className="smart-results-heading">
        <div>
          <span className="smart-kicker"><i /> YOUR TRIP PLAN IS READY</span>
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
          {result.days.map((day) => (
            <article className="smart-day-card" key={day.day_number}>
              <div className="smart-day-header">
                <span>DAY {String(day.day_number).padStart(2, "0")}</span>
                <div><h4>{day.title}</h4><p>{dateRange(day.date, day.date)}</p></div>
              </div>
              {day.summary && <p className="smart-day-summary">{day.summary}</p>}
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
          ))}
        </div>

        <aside className="smart-summary-column">
          <div className="smart-arrival-panel">
            <span className="smart-kicker">GETTING THERE</span>
            <h3>{result.trip.origin}<br /><em>to {result.destination.name}</em></h3>
            <div className="smart-arrival-metrics">
              <div><strong>{distanceLabel(result.arrival_route.distance_meters)}</strong><small>DISTANCE</small></div>
              <div><strong>{durationLabel(result.arrival_route.duration_seconds)}</strong><small>{routeLabel.toUpperCase()}</small></div>
            </div>
            {result.arrival_route.status === "external_map_only" && <p className="smart-route-fallback">Live route metrics are not enabled. The route opens directly in Google Maps.</p>}
            <a className="smart-route-button" href={result.arrival_route.google_maps_url} target="_blank" rel="noreferrer">Open full route in Google Maps <span>↗</span></a>
          </div>
          <BudgetPanel budget={result.budget_estimate} />
          <div className="smart-trust-note"><span>✓</span><div><strong>Real places, sensible routes.</strong><p>Venue suggestions come from Google Maps. Route metrics come from Google Routes when available. Itinerary logic and cost ranges are AI-generated planning estimates.</p></div></div>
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
  const [budget, setBudget] = useState("");
  const [currency, setCurrency] = useState("INR");
  const [travelMode, setTravelMode] = useState("drive");
  const [recommendations, setRecommendations] = useState<Recommendation[]>([]);
  const [recommendationNotice, setRecommendationNotice] = useState<string | null>(null);
  const [result, setResult] = useState<PlanResult | null>(null);
  const [busy, setBusy] = useState<"recommend" | "plan" | null>(null);
  const [error, setError] = useState<string | null>(null);

  function toggleInterest(id: string) {
    setInterests((current) => current.includes(id) ? current.filter((item) => item !== id) : [...current, id]);
  }

  function validateBrief(): string | null {
    if (!origin) return "Choose your starting point from the Google Maps suggestions.";
    if (!startDate || !endDate || endDate < startDate) return "Choose a valid start and end date.";
    if ((new Date(`${endDate}T00:00:00`).getTime() - new Date(`${startDate}T00:00:00`).getTime()) / 86_400_000 > 13) return "Caravan currently plans trips up to 14 days.";
    if (!interests.length) return "Choose at least one thing you enjoy doing.";
    const amount = budget.trim() ? Number(budget) : null;
    if (amount !== null && (!Number.isFinite(amount) || amount <= 0)) return "Enter a budget greater than zero, or leave it blank.";
    if (!/^[A-Z]{3}$/.test(currency.trim().toUpperCase())) return "Use a three-letter currency code, such as INR or USD.";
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
    setDestination(null);
    setDestinationLabel("");
    try {
      const response = await fetch(`${API_BASE}/planner/destinations`, {
        method: "POST",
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
    const validation = validateBrief();
    if (validation) { setError(validation); return; }
    if (!destination) { setError("Choose a destination from the Google Maps suggestions before building the itinerary."); return; }
    setBusy("plan");
    setError(null);
    setResult(null);
    try {
      const response = await fetch(`${API_BASE}/planner/generate`, {
        method: "POST",
        headers: { "Content-Type": "application/json", Accept: "application/json" },
        body: JSON.stringify({
          destination_place_id: destination.place_id,
          destination_label: destination.label,
          origin: origin!.label,
          start_date: startDate,
          end_date: endDate,
          traveller_count: Number(travellers),
          pace,
          interests,
          budget_total: budget.trim() ? Number(budget) : null,
          budget_currency: currency.trim().toUpperCase(),
          travel_mode: travelMode,
        }),
      });
      const payload = await readJson<PlanResult>(response, "Your trip plan could not be generated");
      setResult(payload);
      setRecommendations([]);
      window.setTimeout(() => document.getElementById("smart-plan-results")?.scrollIntoView({ behavior: "smooth", block: "start" }), 80);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Your trip plan could not be generated.");
    } finally {
      setBusy(null);
    }
  }

  function editBrief() {
    setResult(null);
    setError(null);
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  const canBuild = Boolean(destination && origin && !busy);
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

      {!result && (
        <div className="smart-planner-card">
          <div className="smart-planner-card-top">
            <div><span className="smart-kicker">YOUR TRIP BRIEF</span><h2>Where do we start?</h2></div>
            <span className="smart-step-count">01 <i>/</i> 03</span>
          </div>
          <div className="smart-mode-switch" role="group" aria-label="Destination choice">
            <button type="button" className={!discoveryMode ? "is-active" : ""} onClick={() => { setDiscoveryMode(false); setRecommendations([]); setDestination(null); setError(null); }}>I know where I’m going</button>
            <button type="button" className={discoveryMode ? "is-active" : ""} onClick={() => { setDiscoveryMode(true); setDestination(null); setDestinationLabel(""); setError(null); }}>Help me choose somewhere</button>
          </div>

          <form className="smart-planner-form" onSubmit={discoveryMode ? findDestinations : generatePlan}>
            <div className="smart-place-grid">
              <PlacePicker
                label="Starting from"
                value={originLabel}
                placeholder="Your city, town or current stop"
                selected={origin}
                onValueChange={(value) => { setOriginLabel(value); setOrigin(null); }}
                onSelect={setOrigin}
              />
              {!discoveryMode ? (
                <PlacePicker
                  label="Where to?"
                  value={destinationLabel}
                  placeholder="Search a destination"
                  selected={destination}
                  onValueChange={(value) => { setDestinationLabel(value); setDestination(null); }}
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
              <label className="smart-form-field"><span>Your pace</span><select value={pace} onChange={(event) => setPace(event.target.value)}>{PACE_OPTIONS.map((option) => <option key={option.value} value={option.value}>{option.label}</option>)}</select></label>
              <div className="smart-form-field smart-budget-input"><label htmlFor="smart-budget">Your total budget <small>optional</small></label><div><input id="smart-budget" type="number" min="1" step="1" value={budget} onChange={(event) => setBudget(event.target.value)} placeholder="e.g. 30000" /><input aria-label="Budget currency" value={currency} maxLength={3} onChange={(event) => setCurrency(event.target.value.toUpperCase())} /></div></div>
            </div>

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
            <div className="smart-form-footer">
              <div><span>✳</span><p>No account needed. Your plan is generated on request — not a static demo.</p></div>
              <button type="submit" className="smart-submit-button" disabled={busy !== null}>
                {busy === "recommend" ? "Finding destination ideas…" : busy === "plan" ? "Building your itinerary…" : discoveryMode ? "Find destinations" : "Build my trip plan"}
                <span aria-hidden="true">↗</span>
              </button>
            </div>
          </form>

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
                        <span>{item.arrival_route.status === "computed"
                          ? `${distanceLabel(item.arrival_route.distance_meters)} · ${durationLabel(item.arrival_route.duration_seconds)}`
                          : "Route details in Google Maps"}</span>
                        <a href={item.arrival_route.google_maps_url} target="_blank" rel="noreferrer" onClick={(event) => event.stopPropagation()}>Route ↗</a>
                      </div>
                      <span className="smart-best-for">GOOD FOR · {item.best_for}</span>
                      <button type="button" onClick={() => { setDestination({ place_id: item.place_id, label: item.name }); setDestinationLabel(item.name); setError(null); }}>
                        {active ? "Selected" : "Plan this destination"} <span>↗</span>
                      </button>
                    </article>
                  );
                })}
              </div>
              {recommendationNotice && <p className="smart-provider-note">{recommendationNotice} Route distances and durations are shown for your selected travel mode when Google Routes is available.</p>}
              {destination && <button type="button" className="smart-build-recommendation" onClick={() => void generatePlan()} disabled={!canBuild}>Build the itinerary for {destination.label} ↗</button>}
            </div>
          )}
        </div>
      )}

      {result && <div id="smart-plan-results"><PlanResults result={result} onEdit={editBrief} /></div>}
    </section>
  );
}
