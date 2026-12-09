"use client";

import { afterBrowserPaint } from "@/lib/after-browser-paint";
import Link from "next/link";
import { FormEvent, useCallback, useEffect, useMemo, useState } from "react";
import { API_BASE, AUTH_TOKEN_KEY, getApiError } from "@/lib/caravan-api";
import { GoogleRouteMap } from "@/components/google-route-map";
import { journeyMode, type SavedJourney } from "@/lib/intercity-journey";

type Trip = {
  id: string; title: string; destination: string; status: string; start_date: string | null; end_date: string | null;
  traveller_count: number; pace: string | null; interests: string[]; budget_total: string | null; budget_currency: string; notes: string | null; revision: number;
  journey: SavedJourney | null;
};
type Stop = {
  id: string; sort_order: number; name: string; category: string; address: string | null; start_time: string | null;
  duration_minutes: number | null; priority: string; is_locked: boolean; completed: boolean; notes: string | null;
  source: string; verification_required: boolean; description?: string | null;
  estimated_cost: string | null; cost_currency: string | null;
};
type Day = { id: string; day_number: number; date: string; summary: string | null; stops: Stop[] };
type PlanningBudget = {
  currency: string;
  known_planned_spend: string;
  emergency_reserve: string | null;
  planned_spend_limit: string | null;
  conflict: { message: string } | null;
};
type Itinerary = { trip_id: string; days: Day[]; total_days: number; total_stops: number; planning_budget: PlanningBudget; notice?: string };
type Budget = { total_amount: string | null; currency: string; is_per_person: boolean; people_count: number; budget_target_total: string | null; spent_in_budget_currency: string | null; remaining_in_budget_currency: string | null; categories: { category: string; planned_amount: string | null }[]; expenses: Expense[]; spent_by_currency: Record<string, string>; calculation_note: string };
type Expense = { id: string; category: string; amount: string; currency: string; expense_date: string; note: string | null };
type ChecklistItem = { id: string; title: string; category: string; is_checked: boolean; sort_order: number };
type Booking = { id: string; category: string; label: string; confirmation_reference: string | null; starts_at: string | null; ends_at: string | null; timezone: string | null; notes: string | null };
type Tab = "itinerary" | "maps" | "budget" | "ontrip";
type ApiResult = Record<string, unknown>;

const budgetCategories = [
  ["accommodation", "Stay"], ["food", "Food"], ["transport", "Transport"],
  ["activities", "Activities"], ["shopping", "Shopping"], ["insurance", "Insurance"], ["other", "Other"],
] as const;

const starterEssentials = [
  { title: "Check passport or ID validity", category: "documents" },
  { title: "Save tickets and accommodation confirmations", category: "documents" },
  { title: "Check entry, visa and local requirements from official sources", category: "documents" },
  { title: "Pack regular medication and prescriptions", category: "health" },
  { title: "Arrange travel insurance details", category: "health" },
  { title: "Download offline maps and key addresses", category: "connectivity" },
  { title: "Check card access, cash and bank travel notices", category: "money" },
  { title: "Pack chargers and a suitable power adapter", category: "packing" },
  { title: "Share your plan with a trusted contact", category: "home" },
];

async function parseResponse<T>(response: Response, fallback: string): Promise<T> {
  if (!response.ok) throw new Error(await getApiError(response, fallback));
  if (response.status === 204) return undefined as T;
  return await response.json() as T;
}

function localDateIso(value = new Date()): string {
  const year = value.getFullYear();
  const month = String(value.getMonth() + 1).padStart(2, "0");
  const day = String(value.getDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
}

function tripDayCount(startDate: string | null, endDate: string | null): number {
  if (!startDate || !endDate) return 1;
  const start = Date.parse(`${startDate}T00:00:00Z`);
  const end = Date.parse(`${endDate}T00:00:00Z`);
  if (!Number.isFinite(start) || !Number.isFinite(end) || end < start) return 1;
  return Math.min(31, Math.max(1, Math.round((end - start) / 86_400_000) + 1));
}

function dateLabel(value: string): string {
  return new Intl.DateTimeFormat(undefined, { weekday: "short", day: "numeric", month: "short", year: "numeric" }).format(new Date(`${value}T00:00:00`));
}

export function TripDetailWorkspace({ tripId }: { tripId: string }) {
  const [token, setToken] = useState<string | null>(null);
  const [authChecked, setAuthChecked] = useState(false);
  const [trip, setTrip] = useState<Trip | null>(null);
  const [itinerary, setItinerary] = useState<Itinerary | null>(null);
  const [budget, setBudget] = useState<Budget | null>(null);
  const [essentials, setEssentials] = useState<ChecklistItem[]>([]);
  const [bookings, setBookings] = useState<Booking[]>([]);
  const [activeTab, setActiveTab] = useState<Tab>("itinerary");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [editStopId, setEditStopId] = useState<string | null>(null);
  const [routeOrigin, setRouteOrigin] = useState("");
  const [routeDestination, setRouteDestination] = useState("");
  const [routeMode, setRouteMode] = useState("drive");
  const [routeResult, setRouteResult] = useState<ApiResult | null>(null);
  const [routeError, setRouteError] = useState<string | null>(null);
  const [weather, setWeather] = useState<ApiResult | null>(null);
  const [weatherError, setWeatherError] = useState<string | null>(null);
  const [events, setEvents] = useState<ApiResult | null>(null);
  const [eventsError, setEventsError] = useState<string | null>(null);
  const [conversion, setConversion] = useState<ApiResult | null>(null);

  const authHeaders = useCallback(() => ({
    Authorization: `Bearer ${token}`,
    Accept: "application/json",
    "Content-Type": "application/json",
  }), [token]);

  const refresh = useCallback(async (activeToken: string) => {
    setLoading(true);
    setError(null);
    try {
      const headers = { Authorization: `Bearer ${activeToken}`, Accept: "application/json" };
      const [tripResponse, itineraryResponse, budgetResponse, essentialsResponse, bookingsResponse] = await Promise.all([
        fetch(`${API_BASE}/trips/${tripId}`, { headers, cache: "no-store" }),
        fetch(`${API_BASE}/trips/${tripId}/itinerary`, { headers, cache: "no-store" }),
        fetch(`${API_BASE}/trips/${tripId}/budget`, { headers, cache: "no-store" }),
        fetch(`${API_BASE}/trips/${tripId}/essentials`, { headers, cache: "no-store" }),
        fetch(`${API_BASE}/trips/${tripId}/bookings`, { headers, cache: "no-store" }),
      ]);
      const tripPayload = await parseResponse<Trip>(tripResponse, "Trip could not be loaded");
      const itineraryPayload = await parseResponse<Itinerary>(itineraryResponse, "Itinerary could not be loaded");
      const budgetPayload = await parseResponse<Budget>(budgetResponse, "Budget could not be loaded");
      const essentialsPayload = await parseResponse<{ items: ChecklistItem[] }>(essentialsResponse, "Checklist could not be loaded");
      const bookingsPayload = await parseResponse<{ bookings: Booking[] }>(bookingsResponse, "Bookings could not be loaded");
      setTrip(tripPayload); setItinerary(itineraryPayload); setBudget(budgetPayload);
      setEssentials(essentialsPayload.items); setBookings(bookingsPayload.bookings);
      setRouteOrigin(tripPayload.destination);
      setRouteDestination(tripPayload.destination);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "The trip workspace could not be loaded.");
    } finally { setLoading(false); }
  }, [tripId]);

  useEffect(() => afterBrowserPaint(() => {
    const stored = window.localStorage.getItem(AUTH_TOKEN_KEY);
    setToken(stored);
    setAuthChecked(true);
    if (stored) void refresh(stored);
    else setLoading(false);
  }), [refresh]);

  const completedStops = itinerary?.days.reduce((total, day) => total + day.stops.filter((stop) => stop.completed).length, 0) || 0;
  const allStops = itinerary?.total_stops || 0;
  const weatherCurrent = weather?.current && typeof weather.current === "object" ? weather.current as Record<string, unknown> : null;
  const weatherDays = Array.isArray(weather?.forecast) ? weather.forecast as Record<string, unknown>[] : [];
  const weatherAlerts = Array.isArray(weather?.alerts) ? weather.alerts as Record<string, unknown>[] : [];
  const eventRows = Array.isArray(events?.results) ? events.results as Record<string, unknown>[] : [];
  const onTripDay = useMemo(() => {
    if (!itinerary?.days.length) return null;
    const today = localDateIso();
    return itinerary.days.find((day) => day.date === today) || itinerary.days.find((day) => day.date >= today) || itinerary.days[0];
  }, [itinerary]);

  async function request<T = ApiResult>(path: string, init: RequestInit = {}): Promise<T> {
    const headers = new Headers(authHeaders());
    if (init.headers) new Headers(init.headers).forEach((value, key) => headers.set(key, value));
    const response = await fetch(`${API_BASE}${path}`, { ...init, headers });
    return parseResponse<T>(response, "Caravan could not complete that action");
  }

  async function generateItinerary(replaceExisting = false) {
    if (!token) return;
    if (replaceExisting && !window.confirm("Replace the current AI draft? Any manual edits in this itinerary will be removed.")) return;
    setBusy(true); setError(null); setNotice(null);
    try {
      const payload = await request<Itinerary & { notice?: string }>(`/trips/${tripId}/itinerary/generate`, { method: "POST", body: JSON.stringify({ replace_existing: replaceExisting }) });
      setItinerary(payload); setNotice(payload.notice || "A draft itinerary has been created."); setActiveTab("itinerary");
    } catch (cause) { setError(cause instanceof Error ? cause.message : "An itinerary could not be generated."); }
    finally { setBusy(false); }
  }

  async function addStop(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); const formElement = event.currentTarget; const form = new FormData(formElement);
    setBusy(true); setError(null);
    try {
      await request(`/trips/${tripId}/itinerary/stops`, { method: "POST", body: JSON.stringify({ day_number: Number(form.get("day_number")), name: String(form.get("name")), category: String(form.get("category")), start_time: String(form.get("start_time") || "") || null, duration_minutes: Number(form.get("duration_minutes") || 60), user_notes: String(form.get("notes") || "") || null, estimated_cost: String(form.get("estimated_cost") || "") || null }) });
      formElement.reset(); await refresh(token!); setNotice("Stop added to your itinerary.");
    } catch (cause) { setError(cause instanceof Error ? cause.message : "The stop could not be added."); }
    finally { setBusy(false); }
  }

  async function saveStop(event: FormEvent<HTMLFormElement>, stopId: string) {
    event.preventDefault(); const form = new FormData(event.currentTarget);
    setBusy(true); setError(null);
    try {
      await request(`/trips/${tripId}/itinerary/stops/${stopId}`, { method: "PATCH", body: JSON.stringify({ name: String(form.get("name")), category: String(form.get("category")), day_number: Number(form.get("day_number")), start_time: String(form.get("start_time") || "") || null, duration_minutes: Number(form.get("duration_minutes") || 60), priority: String(form.get("priority")), user_notes: String(form.get("notes") || "") || null, estimated_cost: String(form.get("estimated_cost") || "") || null }) });
      setEditStopId(null); await refresh(token!); setNotice("Your itinerary changes have been saved.");
    } catch (cause) { setError(cause instanceof Error ? cause.message : "The stop could not be updated."); }
    finally { setBusy(false); }
  }

  async function toggleStop(stop: Stop) {
    if (!token) return;
    try { await request(`/trips/${tripId}/itinerary/stops/${stop.id}`, { method: "PATCH", body: JSON.stringify({ completed: !stop.completed }) }); await refresh(token); }
    catch (cause) { setError(cause instanceof Error ? cause.message : "Stop progress could not be saved."); }
  }

  async function toggleStopLock(stop: Stop) {
    try {
      await request(`/trips/${tripId}/itinerary/stops/${stop.id}`, {
        method: "PATCH",
        body: JSON.stringify({ is_locked: !stop.is_locked }),
      });
      await refresh(token!);
      setNotice(stop.is_locked ? "Stop unlocked for editing." : "Stop locked against accidental edits.");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "The stop lock could not be changed.");
    }
  }

  async function deleteStop(stopId: string) {
    if (!window.confirm("Remove this stop from the itinerary?")) return;
    try { await request(`/trips/${tripId}/itinerary/stops/${stopId}`, { method: "DELETE" }); await refresh(token!); }
    catch (cause) { setError(cause instanceof Error ? cause.message : "The stop could not be removed."); }
  }

  async function moveStop(day: Day, index: number, direction: -1 | 1) {
    const nextIndex = index + direction;
    if (nextIndex < 0 || nextIndex >= day.stops.length) return;
    const ids = day.stops.map((stop) => stop.id);
    [ids[index], ids[nextIndex]] = [ids[nextIndex], ids[index]];
    try { await request(`/trips/${tripId}/itinerary/days/${day.id}/reorder`, { method: "PUT", body: JSON.stringify({ stop_ids: ids }) }); await refresh(token!); }
    catch (cause) { setError(cause instanceof Error ? cause.message : "The stops could not be reordered."); }
  }

  async function saveDaySummary(event: FormEvent<HTMLFormElement>, day: Day) {
    event.preventDefault(); const form = new FormData(event.currentTarget);
    try { await request(`/trips/${tripId}/itinerary/days/${day.id}`, { method: "PATCH", body: JSON.stringify({ summary: String(form.get("summary") || "") || null }) }); await refresh(token!); }
    catch (cause) { setError(cause instanceof Error ? cause.message : "The day summary could not be saved."); }
  }

  async function calculateRoute(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setBusy(true); setRouteError(null); setRouteResult(null);
    try { setRouteResult(await request(`/trips/${tripId}/route`, { method: "POST", body: JSON.stringify({ origin: routeOrigin, destination: routeDestination, mode: routeMode }) })); }
    catch (cause) { setRouteError(cause instanceof Error ? cause.message : "Route details are unavailable."); }
    finally { setBusy(false); }
  }

  async function saveBudget(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); const form = new FormData(event.currentTarget);
    try {
      const categories = budgetCategories.flatMap(([category]) => {
        const raw = String(form.get(`category_${category}`) || "").trim();
        const amount = raw ? Number(raw) : null;
        return amount && Number.isFinite(amount) && amount > 0 ? [{ category, planned_amount: amount }] : [];
      });
      const payload = await request<Budget>(`/trips/${tripId}/budget`, { method: "PUT", body: JSON.stringify({ total_amount: String(form.get("total_amount") || "") ? Number(form.get("total_amount")) : null, currency: String(form.get("currency")).toUpperCase(), is_per_person: form.get("is_per_person") === "on", people_count: trip?.traveller_count || 1, categories }) });
      setBudget(payload); setNotice("Budget saved.");
    } catch (cause) { setError(cause instanceof Error ? cause.message : "Budget could not be saved."); }
  }

  async function addExpense(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); const formElement = event.currentTarget; const form = new FormData(formElement);
    try { await request(`/trips/${tripId}/expenses`, { method: "POST", body: JSON.stringify({ category: String(form.get("category")), amount: Number(form.get("amount")), currency: String(form.get("currency")).toUpperCase(), expense_date: String(form.get("expense_date")), note: String(form.get("note") || "") || null }) }); formElement.reset(); await refresh(token!); }
    catch (cause) { setError(cause instanceof Error ? cause.message : "Expense could not be added."); }
  }

  async function deleteExpense(expenseId: string) {
    if (!window.confirm("Delete this expense record?")) return;
    try { await request(`/trips/${tripId}/expenses/${expenseId}`, { method: "DELETE" }); await refresh(token!); setNotice("Expense removed."); }
    catch (cause) { setError(cause instanceof Error ? cause.message : "Expense could not be removed."); }
  }

  async function convertSpend(amount: string, currency: string) {
    if (!budget?.currency || currency === budget.currency) { setConversion({ converted_amount: amount, to_currency: budget?.currency || currency, rate: "1", rate_date: localDateIso() }); return; }
    try {
      const response = await fetch(`${API_BASE}/currency/convert`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ amount: Number(amount), from_currency: currency, to_currency: budget.currency }) });
      if (!response.ok) throw new Error(await getApiError(response, "Conversion not available"));
      setConversion(await response.json() as ApiResult);
    } catch (cause) { setError(cause instanceof Error ? cause.message : "Conversion not available."); }
  }

  async function loadWeather() {
    if (!trip) return; setWeatherError(null); setWeather(null);
    try { const response = await fetch(`${API_BASE}/travel/weather?query=${encodeURIComponent(trip.destination)}&days=5`); setWeather(await parseResponse<ApiResult>(response, "Weather could not be loaded")); }
    catch (cause) { setWeatherError(cause instanceof Error ? cause.message : "Weather could not be loaded."); }
  }

  async function loadEvents() {
    if (!trip) return; setEventsError(null); setEvents(null);
    try { const response = await fetch(`${API_BASE}/travel/events?city=${encodeURIComponent(trip.destination.split(",")[0])}&start_date=${trip.start_date || ""}&end_date=${trip.end_date || ""}`); setEvents(await parseResponse<ApiResult>(response, "Events could not be loaded")); }
    catch (cause) { setEventsError(cause instanceof Error ? cause.message : "Events could not be loaded."); }
  }

  async function addEssential(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); const formElement = event.currentTarget; const form = new FormData(formElement);
    try { await request(`/trips/${tripId}/essentials`, { method: "POST", body: JSON.stringify({ title: String(form.get("title")), category: String(form.get("category")) }) }); formElement.reset(); await refresh(token!); }
    catch (cause) { setError(cause instanceof Error ? cause.message : "Checklist item could not be added."); }
  }

  async function deleteEssential(itemId: string) {
    if (!window.confirm("Remove this checklist item?")) return;
    try { await request(`/trips/${tripId}/essentials/${itemId}`, { method: "DELETE" }); await refresh(token!); }
    catch (cause) { setError(cause instanceof Error ? cause.message : "Checklist item could not be removed."); }
  }

  async function toggleEssential(item: ChecklistItem) {
    try { await request(`/trips/${tripId}/essentials/${item.id}`, { method: "PATCH", body: JSON.stringify({ is_checked: !item.is_checked }) }); await refresh(token!); }
    catch (cause) { setError(cause instanceof Error ? cause.message : "Checklist could not be updated."); }
  }

  async function seedEssentials() {
    setBusy(true);
    try {
      for (const item of starterEssentials) await request(`/trips/${tripId}/essentials`, { method: "POST", body: JSON.stringify(item) });
      await refresh(token!);
    } catch (cause) { setError(cause instanceof Error ? cause.message : "Starter checklist could not be added."); }
    finally { setBusy(false); }
  }

  async function deleteBooking(bookingId: string) {
    if (!window.confirm("Remove this saved booking reference?")) return;
    try { await request(`/trips/${tripId}/bookings/${bookingId}`, { method: "DELETE" }); await refresh(token!); }
    catch (cause) { setError(cause instanceof Error ? cause.message : "Booking reference could not be removed."); }
  }

  async function addBooking(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); const formElement = event.currentTarget; const form = new FormData(formElement);
    try { await request(`/trips/${tripId}/bookings`, { method: "POST", body: JSON.stringify({ category: String(form.get("category")), label: String(form.get("label")), confirmation_reference: String(form.get("reference") || "") || null, starts_at: String(form.get("starts_at") || "") || null, notes: String(form.get("notes") || "") || null }) }); formElement.reset(); await refresh(token!); }
    catch (cause) { setError(cause instanceof Error ? cause.message : "Booking reference could not be saved."); }
  }

  if (!authChecked || loading) return <div className="trip-loading page-wrap" role="status">Gathering your journey…</div>;
  if (!token) return <section className="trip-auth-layout page-wrap"><div className="trip-auth-copy"><span className="eyebrow">YOUR JOURNEY / PRIVATE SPACE</span><h1>This plan is<br /><em>yours to keep.</em></h1><p>Sign in to open your saved itinerary, budget, bookings and on-trip notes.</p></div><div className="trip-auth-card"><h2>Come on in.</h2><p>Sign in or create an account from My Trips.</p><Link href="/trips" className="button-primary">Open My Trips <span>↗</span></Link></div></section>;
  if (error && !trip) return <section className="trip-loading page-wrap"><p className="trip-form-error">{error}</p><Link href="/trips" className="text-link">Back to My Trips ↗</Link></section>;
  if (!trip) return null;
  const remainingBudget = budget?.remaining_in_budget_currency;

  return (
    <section className="trip-detail page-wrap">
      <div className="trip-detail-top"><Link href="/trips" className="text-link">← My trips</Link><span className="eyebrow">CARAVAN / YOUR JOURNEY, IN ONE PLACE</span></div>
      <div className="trip-detail-heading"><div><span className="trip-status trip-status-planned">{trip.status}</span><h1>{trip.title}</h1><p>{trip.destination} · {trip.start_date && trip.end_date ? `${dateLabel(trip.start_date)} — ${dateLabel(trip.end_date)}` : "Dates flexible"}</p><small>{trip.traveller_count} travellers · {trip.pace || "Pace open"} · Revision {trip.revision}</small></div><div className="trip-progress-card"><span>JOURNEY PROGRESS</span><strong>{allStops ? `${completedStops}/${allStops}` : "—"}</strong><div className="trip-progress-track"><span style={{ width: `${allStops ? completedStops / allStops * 100 : 0}%` }} /></div><small>{allStops ? `${Math.round(completedStops / allStops * 100)}% of stops completed` : "Your itinerary is waiting to take shape"}</small></div></div>
      <Link href={`/plan?trip=${encodeURIComponent(trip.id)}`} className="text-link">
        {trip.journey ? `Intercity journey · ${journeyMode(trip.journey.intercity_mode).label}` : "Choose intercity travel mode"} ↗
      </Link>
      <div className="trip-detail-tabs" role="tablist" aria-label="Trip workspace sections">{([ ["itinerary", "Itinerary"], ["maps", "Maps & routes"], ["budget", "Budget"], ["ontrip", "On-trip mode"] ] as [Tab, string][]).map(([id, label]) => <button key={id} type="button" role="tab" aria-selected={activeTab === id} className={activeTab === id ? "is-active" : ""} onClick={() => { setActiveTab(id); setError(null); }}>{label}</button>)}</div>
      {error && <p className="trip-form-error trip-detail-error" role="alert">{error}</p>}{notice && <p className="trip-detail-notice" role="status">{notice}</p>}

      {activeTab === "itinerary" && <div className="trip-detail-content">
        <div className="trip-detail-section-heading"><div><span className="eyebrow">PHASE 05 + 08 / THE SHAPE OF THE DAYS</span><h2>A plan with<br /><em>room to wander.</em></h2><p>Generate a first draft with Gemini, then make it yours. AI suggestions are not verified place listings.</p></div><div className="trip-detail-actions"><button type="button" className="button-primary" disabled={busy || !trip.start_date || !trip.end_date} onClick={() => void generateItinerary(Boolean(itinerary?.total_stops))}>{busy ? "Working…" : itinerary?.total_stops ? "Regenerate draft" : "Build my itinerary"}<span>↗</span></button><small>Requires trip dates and a working Gemini key.</small></div></div>
        {itinerary?.days.length ? <p className="trip-detail-notice">
          {itinerary.planning_budget.conflict?.message ||
            `Provisional itinerary. Known planned subtotal: ${itinerary.planning_budget.currency} ${itinerary.planning_budget.known_planned_spend}.`}
          {itinerary.planning_budget.emergency_reserve !== null && ` Protected reserve: ${itinerary.planning_budget.currency} ${itinerary.planning_budget.emergency_reserve}.`}
        </p> : null}
        {itinerary?.days.length ? <div className="itinerary-day-list">{itinerary.days.map((day) => <article className="itinerary-day-card" key={day.id}><div className="itinerary-day-heading"><span>DAY {String(day.day_number).padStart(2, "0")}</span><strong>{dateLabel(day.date)}</strong><form onSubmit={(event) => void saveDaySummary(event, day)}><input name="summary" defaultValue={day.summary || ""} placeholder="A little note for the day…" aria-label={`Day ${day.day_number} summary`} /><button type="submit" aria-label="Save day note">↗</button></form></div><div className="itinerary-stop-list">{day.stops.map((stop, index) => <div className={`itinerary-stop${stop.completed ? " is-complete" : ""}`} key={stop.id}><button className="stop-complete" type="button" aria-label={stop.completed ? "Mark stop incomplete" : "Mark stop complete"} onClick={() => void toggleStop(stop)}>{stop.completed ? "✓" : String(index + 1).padStart(2, "0")}</button><div className="itinerary-stop-main">{editStopId === stop.id ? <form className="stop-edit-form" onSubmit={(event) => void saveStop(event, stop.id)}><div className="trip-field-grid"><label className="trip-field"><span>Name</span><input name="name" defaultValue={stop.name} required /></label><label className="trip-field"><span>Day</span><select name="day_number" defaultValue={day.day_number}>{itinerary.days.map((item) => <option key={item.id} value={item.day_number}>Day {item.day_number}</option>)}</select></label></div><div className="trip-field-grid"><label className="trip-field"><span>Category</span><select name="category" defaultValue={stop.category}>{["sightseeing", "food", "culture", "nature", "shopping", "activity", "transport", "rest", "other"].map((category) => <option key={category}>{category}</option>)}</select></label><label className="trip-field"><span>Time</span><input type="time" name="start_time" defaultValue={stop.start_time || ""} /></label><label className="trip-field"><span>Minutes</span><input type="number" name="duration_minutes" min="5" max="1440" defaultValue={stop.duration_minutes || 60} /></label><label className="trip-field"><span>Priority</span><select name="priority" defaultValue={stop.priority}><option value="must_do">Must do</option><option value="preferred">Preferred</option><option value="optional">Optional</option></select></label></div><label className="trip-field"><span>Notes</span><textarea name="notes" rows={2} defaultValue={stop.notes || ""} /></label><label className="trip-field"><span>Group cost estimate ({trip.budget_currency})</span><input name="estimated_cost" type="number" min="0" max="99999999.99" step="0.01" defaultValue={stop.cost_currency === trip.budget_currency ? stop.estimated_cost ?? "" : ""} /></label><div className="stop-edit-actions"><button type="submit" disabled={busy}>Save stop</button><button type="button" onClick={() => setEditStopId(null)}>Cancel</button></div></form> : <><div className="itinerary-stop-title"><strong>{stop.name}</strong><span>{stop.category.replace(/_/g, " ")}</span></div><p>{stop.description || stop.notes || (stop.address ? stop.address : "Add a note or address as you refine the plan.")}</p><small>{stop.start_time || "Time open"}{stop.duration_minutes ? ` · ${stop.duration_minutes} min` : ""}{stop.priority ? ` · ${stop.priority.replace(/_/g, " ")}` : ""}</small>{stop.verification_required && <em className="stop-verification">AI suggestion · verify the place and details</em>}{stop.estimated_cost !== null && <small>{stop.cost_currency} {stop.estimated_cost} estimated group cost</small>}</>}</div><div className="itinerary-stop-actions">{editStopId !== stop.id && <><button type="button" title="Move earlier" onClick={() => void moveStop(day, index, -1)} disabled={index === 0}>↑</button><button type="button" title="Move later" onClick={() => void moveStop(day, index, 1)} disabled={index === day.stops.length - 1}>↓</button><button type="button" onClick={() => setEditStopId(stop.id)} disabled={stop.is_locked}>Edit</button><button type="button" onClick={() => void toggleStopLock(stop)} title={stop.is_locked ? "Unlock stop" : "Lock stop"}>{stop.is_locked ? "Unlock" : "Lock"}</button><button type="button" onClick={() => void deleteStop(stop.id)} disabled={stop.is_locked || stop.priority === "must_do"}>×</button></>}</div></div>)}</div><div className="itinerary-day-footer"><span>{day.stops.length} planned stop(s)</span><span>{day.stops.filter((stop) => stop.completed).length} completed</span></div></article>)}</div> : <div className="trip-empty-state trip-itinerary-empty"><span>✳</span><h2>The days are still open.</h2><p>Set your dates on the trip details page, then let Caravan sketch a first draft. You can also add your own stops below.</p></div>}
        <form className="trip-detail-form add-stop-form" onSubmit={addStop}><div className="trip-form-heading"><span className="eyebrow">MAKE IT YOURS</span><h3>Add a stop</h3></div><div className="trip-field-grid"><label className="trip-field"><span>Day</span><select name="day_number" required defaultValue="1">{Array.from({ length: tripDayCount(trip.start_date, trip.end_date) }, (_, i) => i + 1).map((day) => <option key={day} value={day}>Day {day}</option>)}</select></label><label className="trip-field"><span>Stop name</span><input name="name" required minLength={2} maxLength={200} placeholder="A place or activity" /></label><label className="trip-field"><span>Category</span><select name="category"><option value="activity">Activity</option><option value="sightseeing">Sightseeing</option><option value="food">Food</option><option value="culture">Culture</option><option value="nature">Nature</option><option value="shopping">Shopping</option><option value="transport">Transport</option><option value="rest">Rest</option><option value="other">Other</option></select></label><label className="trip-field"><span>Time</span><input type="time" name="start_time" /></label><label className="trip-field"><span>Duration (minutes)</span><input type="number" name="duration_minutes" min="5" max="1440" defaultValue="60" /></label></div><label className="trip-field"><span>Notes</span><textarea name="notes" rows={2} placeholder="Anything worth remembering" /></label><label className="trip-field"><span>Group cost estimate ({trip.budget_currency})</span><input name="estimated_cost" type="number" min="0" max="99999999.99" step="0.01" /></label><button className="button-primary" type="submit" disabled={busy}>Add to itinerary <span>↗</span></button></form>
      </div>}

      {activeTab === "maps" && <div className="trip-detail-content maps-workspace"><div className="trip-detail-section-heading"><div><span className="eyebrow">PHASE 06 / BETWEEN THE STOPS</span><h2>Find your<br /><em>way between.</em></h2><p>Google Routes is wired as an optional provider. Until its key is configured, Caravan opens the requested route in Google Maps without inventing distance or travel-time estimates.</p></div></div><form className="trip-detail-form route-form" onSubmit={calculateRoute}><div className="trip-field-grid"><label className="trip-field"><span>From</span><input value={routeOrigin} onChange={(event) => setRouteOrigin(event.target.value)} required /></label><label className="trip-field"><span>To</span><input value={routeDestination} onChange={(event) => setRouteDestination(event.target.value)} required /></label><label className="trip-field"><span>Travel mode</span><select value={routeMode} onChange={(event) => setRouteMode(event.target.value)}><option value="drive">Driving</option><option value="walk">Walking</option><option value="bicycle">Cycling</option><option value="transit">Public transport</option></select></label></div><button className="button-primary" type="submit" disabled={busy}>{busy ? "Checking…" : "Find this route"}<span>↗</span></button></form>{routeError && <p className="trip-form-error">{routeError}</p>}{routeResult && <div className="route-result-card"><span className="eyebrow">ROUTE RESPONSE</span><strong>{String(routeResult.status) === "computed" ? `${Math.round(Number(routeResult.distance_meters || 0) / 100) / 10} km` : "Continue in Maps"}</strong><p>{String(routeResult.status) === "computed" ? `${Math.round(Number(routeResult.duration_seconds || 0) / 60)} minutes · ${String(routeResult.mode)}` : String(routeResult.message || "Detailed route estimates are not configured.")}</p><a href={String(routeResult.google_maps_url || "#")} target="_blank" rel="noreferrer" className="button-primary">Open in Google Maps ↗</a></div>}{routeResult && String(routeResult.status) === "computed" && typeof routeResult.encoded_polyline === "string" && <GoogleRouteMap encodedPolyline={routeResult.encoded_polyline} />}{(!routeResult || String(routeResult.status) !== "computed") && <div className="map-placeholder-card"><div className="map-placeholder-grid"><span>⌖</span><span>CARAVAN / ROUTE NOTES</span></div><strong>The map layer<br /><em>is ready for your key.</em></strong><p>No route line or travel estimate is displayed until a verified route response is available.</p><small>GOOGLE ROUTES API · OPTIONAL CONNECTION</small></div>}</div>}

      {activeTab === "budget" && <div className="trip-detail-content budget-workspace"><div className="trip-detail-section-heading"><div><span className="eyebrow">PHASE 07 / KEEP A CLEAR EYE ON IT</span><h2>Spend with<br /><em>a little clarity.</em></h2><p>Set a target, record real expenses and compare currencies using dated reference exchange rates.</p></div><div className="budget-total-card"><span>TRIP BUDGET</span><strong>{budget?.total_amount ? `${budget.budget_target_total || budget.total_amount} ${budget.currency}` : "Not set"}</strong><small>{budget?.is_per_person ? `Total for ${budget.people_count} travellers` : "Whole trip"}</small>{remainingBudget !== null && remainingBudget !== undefined && budget && <small className="budget-remaining">{remainingBudget} {budget.currency} remaining</small>}</div></div><form className="trip-detail-form budget-edit-form" onSubmit={saveBudget}><div className="trip-field-grid budget-base-fields"><label className="trip-field"><span>Total budget</span><input name="total_amount" type="number" min="0.01" step="0.01" defaultValue={budget?.total_amount || trip.budget_total || ""} placeholder="Enter a target amount" /></label><label className="trip-field"><span>Currency</span><input name="currency" minLength={3} maxLength={3} pattern="[A-Za-z]{3}" defaultValue={budget?.currency || trip.budget_currency} required /></label><label className="budget-check"><input name="is_per_person" type="checkbox" defaultChecked={budget?.is_per_person || false} /> Per person</label></div><div className="budget-category-grid">{budgetCategories.map(([category, label]) => <label className="trip-field" key={category}><span>{label} allocation</span><input name={`category_${category}`} type="number" min="0.01" step="0.01" placeholder="Optional" defaultValue={budget?.categories.find((item) => item.category === category)?.planned_amount || ""} /></label>)}</div><button className="button-primary" type="submit">Save budget <span>↗</span></button></form><div className="budget-two-column"><form className="trip-detail-form" onSubmit={addExpense}><div className="trip-form-heading"><span className="eyebrow">REAL SPENDING</span><h3>Add an expense</h3></div><div className="trip-field-grid"><label className="trip-field"><span>Amount</span><input name="amount" type="number" min="0.01" step="0.01" required /></label><label className="trip-field"><span>Currency</span><input name="currency" defaultValue={budget?.currency || trip.budget_currency} pattern="[A-Za-z]{3}" required /></label><label className="trip-field"><span>Category</span><select name="category"><option value="food">Food</option><option value="accommodation">Accommodation</option><option value="transport">Transport</option><option value="activities">Activities</option><option value="shopping">Shopping</option><option value="insurance">Insurance</option><option value="other">Other</option></select></label><label className="trip-field"><span>Date</span><input name="expense_date" type="date" defaultValue={localDateIso()} required /></label></div><label className="trip-field"><span>Note</span><input name="note" maxLength={2000} placeholder="Optional detail" /></label><button className="button-primary" type="submit">Record expense <span>↗</span></button></form><div className="expense-list-panel"><div className="trip-form-heading"><span className="eyebrow">THE SPEND SO FAR</span><h3>Expenses</h3></div>{budget?.expenses.length ? budget.expenses.map((expense) => <div className="expense-row" key={expense.id}><div><strong>{expense.category}</strong><small>{expense.expense_date}{expense.note ? ` · ${expense.note}` : ""}</small></div><b>{expense.amount} {expense.currency}</b><button type="button" aria-label={`Convert ${expense.category} expense`} onClick={() => void convertSpend(expense.amount, expense.currency)}>⇄</button><button type="button" aria-label={`Delete ${expense.category} expense`} onClick={() => void deleteExpense(expense.id)}>×</button></div>) : <p className="empty-inline">No expenses recorded yet.</p>}{budget?.spent_by_currency && Object.entries(budget.spent_by_currency).map(([currency, total]) => <p className="spent-summary" key={currency}>Recorded: <strong>{total} {currency}</strong></p>)}{conversion && <div className="conversion-result"><small>REFERENCE CONVERSION</small><strong>{String(conversion.converted_amount)} {String(conversion.to_currency)}</strong><span>Rate {String(conversion.rate)} · {String(conversion.rate_date)}</span></div>}<small className="tool-source">{budget?.calculation_note}</small></div></div></div>}

      {activeTab === "ontrip" && <div className="trip-detail-content ontrip-workspace"><div className="trip-detail-section-heading"><div><span className="eyebrow">PHASE 12 / OUT THERE, IN THE MOMENT</span><h2>Less checking.<br /><em>More being there.</em></h2><p>Your day, progress, useful notes and saved confirmations in one place.</p></div><div className="ontrip-date-stamp"><span>YOUR DAY</span><strong>{onTripDay ? `DAY ${onTripDay.day_number}` : "—"}</strong><small>{onTripDay ? dateLabel(onTripDay.date) : "No itinerary dates yet"}</small></div></div><div className="ontrip-grid"><section className="ontrip-panel ontrip-today"><span className="eyebrow">TODAY&apos;S RHYTHM</span><h3>{onTripDay?.summary || "A little room for the day."}</h3>{onTripDay?.stops.map((stop) => <button type="button" className={`ontrip-stop${stop.completed ? " is-complete" : ""}`} key={stop.id} onClick={() => void toggleStop(stop)}><span>{stop.completed ? "✓" : "○"}</span><div><strong>{stop.name}</strong><small>{stop.start_time || "Time open"} · {stop.duration_minutes || "Flexible"} min</small></div></button>)}{!onTripDay?.stops.length && <p className="empty-inline">Add itinerary stops to see your day here.</p>}</section><section className="ontrip-panel"><span className="eyebrow">WEATHER CHECK</span><h3>Read the sky before heading out.</h3><button className="button-primary" type="button" onClick={() => void loadWeather()}>Check destination weather ↗</button>{weatherError && <p className="tool-error">{weatherError}</p>}{weather && <div className="ontrip-data-result"><strong>{String(weatherCurrent?.temperature_c ?? "—")}°C</strong><span>{String(weatherCurrent?.condition ?? "Current conditions unavailable")}</span><small>{String((weather.location as Record<string, unknown>)?.name || trip.destination)} · data from WeatherAPI</small>{weatherDays.length > 0 && <div className="weather-forecast-list">{weatherDays.map((day, index) => <div key={String(day.date || index)}><strong>{String(day.date || "")}</strong><span>{String(day.condition || "Forecast")}</span><small>{String(day.min_c ?? "—")}° / {String(day.max_c ?? "—")}° · rain {String(day.chance_of_rain ?? "—")}%</small></div>)}</div>}{weatherAlerts.length > 0 && <div className="weather-alert-list"><strong>Weather alerts</strong>{weatherAlerts.map((alert, index) => <p key={String(alert.id || index)}>{String(alert.headline || alert.event || "Official weather alert")}</p>)}</div>}</div>}<div className="ontrip-divider"/><span className="eyebrow">WHAT&apos;S HAPPENING</span><button className="button-quiet" type="button" onClick={() => void loadEvents()}>Look for local events ↗</button>{eventsError && <p className="tool-error">{eventsError}</p>}{events && <><p className="empty-inline">{String(events.total ?? eventRows.length)} Ticketmaster listing(s) returned. Coverage varies by place.</p>{eventRows.slice(0, 6).map((item, index) => <a className="travel-event-row" key={String(item.id || index)} href={typeof item.url === "string" ? item.url : undefined} target="_blank" rel="noreferrer"><strong>{String(item.name || "Untitled event")}</strong><span>{[item.date, item.time, item.venue].filter(Boolean).map(String).join(" · ")}</span></a>)}</>}</section></div>
        <div className="ontrip-grid"><section className="ontrip-panel"><div className="trip-form-heading"><span className="eyebrow">YOUR CHECKLIST</span><h3>Don&apos;t leave the little things.</h3></div>{essentials.length ? <div className="essentials-list">{essentials.map((item) => <div className={`essential-row${item.is_checked ? " is-checked" : ""}`} key={item.id}><label><input type="checkbox" checked={item.is_checked} onChange={() => void toggleEssential(item)} /><span>{item.title}</span></label><small>{item.category}</small><button type="button" aria-label={`Remove ${item.title}`} onClick={() => void deleteEssential(item.id)}>×</button></div>)}</div> : <><p className="empty-inline">Your travel checklist is empty.</p><button type="button" className="button-quiet" onClick={() => void seedEssentials()} disabled={busy}>Add a starter checklist ↗</button></>}<form className="essential-add-form" onSubmit={addEssential}><input name="title" required minLength={2} maxLength={200} placeholder="Add a reminder" /><select name="category"><option value="general">General</option><option value="documents">Documents</option><option value="health">Health</option><option value="packing">Packing</option><option value="money">Money</option><option value="connectivity">Connectivity</option><option value="home">Home</option></select><button type="submit">Add</button></form></section><section className="ontrip-panel"><div className="trip-form-heading"><span className="eyebrow">BOOKING POCKET</span><h3>Keep confirmations close.</h3></div>{bookings.map((booking) => <div className="booking-row" key={booking.id}><span>{booking.category}</span><strong>{booking.label}</strong><button type="button" aria-label={`Remove ${booking.label}`} onClick={() => void deleteBooking(booking.id)}>×</button>{booking.confirmation_reference && <code>{booking.confirmation_reference}</code>}{booking.starts_at && <small>{booking.starts_at}</small>}</div>)}{!bookings.length && <p className="empty-inline">No bookings saved yet.</p>}<form className="booking-add-form" onSubmit={addBooking}><label className="trip-field"><span>Type</span><select name="category"><option value="flight">Flight</option><option value="train">Train</option><option value="bus">Bus</option><option value="stay">Stay</option><option value="activity">Activity</option><option value="rental">Rental</option><option value="other">Other</option></select></label><label className="trip-field"><span>Label</span><input name="label" required placeholder="Hotel / train / flight" /></label><label className="trip-field"><span>Confirmation reference</span><input name="reference" /></label><label className="trip-field"><span>Start time (optional)</span><input name="starts_at" type="datetime-local" /></label><label className="trip-field"><span>Notes</span><input name="notes" /></label><button className="button-primary" type="submit">Save booking <span>↗</span></button></form></section></div><div className="ontrip-footer-note"><strong>A small reminder</strong><p>Keep copies of critical documents offline, check official local guidance, and use local emergency services if you need urgent help. Caravan is a planning companion, not an emergency service.</p></div>
      </div>}
    </section>
  );
}
