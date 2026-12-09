"use client";

import { afterBrowserPaint } from "@/lib/after-browser-paint";
import Link from "next/link";
import { FormEvent, useEffect, useState } from "react";
import { API_BASE, AUTH_TOKEN_KEY, getApiError } from "@/lib/caravan-api";

type WorkspaceMode = "create" | "list";
type AuthMode = "login" | "register";

type User = {
  id: string;
  email: string;
  display_name: string;
};

type Trip = {
  id: string;
  title: string;
  destination: string;
  status: "draft" | "planned" | "completed" | "cancelled";
  start_date: string | null;
  end_date: string | null;
  traveller_count: number;
  pace: "relaxed" | "balanced" | "packed" | null;
  interests: string[];
  budget_total: string | null;
  budget_currency: string;
  notes: string | null;
  revision: number;
  created_at: string;
  updated_at: string;
};

type TripListPayload = { trips: Trip[]; total: number };
type TokenPayload = { access_token: string; user: User };
type ApiError = { detail?: string | { message?: string } };

const INTERESTS = [
  { id: "food", label: "Food & cafés", symbol: "✳" },
  { id: "culture", label: "Culture", symbol: "⌂" },
  { id: "history", label: "History", symbol: "◷" },
  { id: "nature", label: "Nature", symbol: "❋" },
  { id: "adventure", label: "Adventure", symbol: "↗" },
  { id: "shopping", label: "Shopping", symbol: "◇" },
  { id: "art", label: "Art & design", symbol: "▧" },
  { id: "nightlife", label: "Nightlife", symbol: "☾" },
  { id: "family", label: "Family", symbol: "♡" },
  { id: "photography", label: "Photography", symbol: "◎" },
  { id: "relaxation", label: "Slow days", symbol: "～" },
] as const;

const PACES = [
  { id: "relaxed", label: "Unhurried", detail: "More breathing room" },
  { id: "balanced", label: "A little of both", detail: "A considered mix" },
  { id: "packed", label: "Full days", detail: "Make the most of it" },
] as const;

function formatDateRange(start: string | null, end: string | null): string {
  if (!start || !end) return "Dates still flexible";
  const format = (value: string) => new Intl.DateTimeFormat(undefined, {
    day: "numeric",
    month: "short",
    year: "numeric",
  }).format(new Date(`${value}T00:00:00`));
  return `${format(start)} — ${format(end)}`;
}

function formatBudget(amount: string | null, currency: string): string {
  if (!amount) return "Budget not set";
  const numeric = Number(amount);
  if (!Number.isFinite(numeric)) return `${amount} ${currency}`;
  try {
    return new Intl.NumberFormat(undefined, {
      style: "currency",
      currency,
      maximumFractionDigits: 2,
    }).format(numeric);
  } catch {
    return `${amount} ${currency}`;
  }
}

async function errorFromResponse(response: Response, fallback: string): Promise<string> {
  try {
    const payload = (await response.json()) as ApiError;
    if (typeof payload.detail === "string") return payload.detail;
    if (payload.detail?.message) return payload.detail.message;
  } catch {
    // Keep a useful fallback when the API returned a non-JSON response.
  }
  return `${fallback} (HTTP ${response.status}).`;
}

export function TripWorkspace({ mode }: { mode: WorkspaceMode }) {
  const [authChecked, setAuthChecked] = useState(false);
  const [token, setToken] = useState<string | null>(null);
  const [user, setUser] = useState<User | null>(null);
  const [authMode, setAuthMode] = useState<AuthMode>("login");
  const [authBusy, setAuthBusy] = useState(false);
  const [authError, setAuthError] = useState<string | null>(null);
  const [trips, setTrips] = useState<Trip[]>([]);
  const [tripsBusy, setTripsBusy] = useState(false);
  const [tripsError, setTripsError] = useState<string | null>(null);
  const [expandedTripId, setExpandedTripId] = useState<string | null>(null);
  const [editingTripId, setEditingTripId] = useState<string | null>(null);
  const [editBusy, setEditBusy] = useState(false);
  const [editError, setEditError] = useState<string | null>(null);
  const [formBusy, setFormBusy] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [createdTrip, setCreatedTrip] = useState<Trip | null>(null);

  useEffect(() => afterBrowserPaint(() => {
    let active = true;
    const storedToken = window.localStorage.getItem(AUTH_TOKEN_KEY);
    if (!storedToken) {
      setAuthChecked(true);
      return () => { active = false; };
    }

    void fetch(`${API_BASE}/auth/me`, {
      headers: { Authorization: `Bearer ${storedToken}`, Accept: "application/json" },
      cache: "no-store",
    }).then(async (response) => {
      if (!response.ok) {
        if (response.status === 401 || response.status === 403) {
          window.localStorage.removeItem(AUTH_TOKEN_KEY);
          throw new Error("Your session has expired. Please sign in again.");
        }
        throw new Error(await getApiError(response, "Caravan could not check your account"));
      }
      const profile = (await response.json()) as User;
      if (!active) return;
      setToken(storedToken);
      setUser(profile);
    }).catch((cause: unknown) => {
      if (!active) return;
      setToken(null);
      setUser(null);
      setAuthError(cause instanceof Error ? cause.message : "Caravan could not check your account.");
    }).finally(() => {
      if (active) setAuthChecked(true);
    });

    return () => { active = false; };
  }), []);

  useEffect(() => afterBrowserPaint(() => {
    if (mode !== "list" || !token) return;
    let active = true;
    setTripsBusy(true);
    setTripsError(null);
    void fetch(`${API_BASE}/trips`, {
      headers: { Authorization: `Bearer ${token}`, Accept: "application/json" },
      cache: "no-store",
    }).then(async (response) => {
      if (!response.ok) throw new Error(await getApiError(response, "Saved trips could not be loaded"));
      return (await response.json()) as TripListPayload;
    }).then((payload) => {
      if (active) setTrips(payload.trips);
    }).catch((cause: unknown) => {
      if (active) setTripsError(cause instanceof Error ? cause.message : "Saved trips could not be loaded.");
    }).finally(() => {
      if (active) setTripsBusy(false);
    });
    return () => { active = false; };
  }), [mode, token]);

  async function submitAuth(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setAuthBusy(true);
    setAuthError(null);
    const form = new FormData(event.currentTarget);
    const email = String(form.get("email") || "").trim();
    const password = String(form.get("password") || "");
    const displayName = String(form.get("display_name") || "").trim();
    const endpoint = authMode === "register" ? "/auth/register" : "/auth/login";
    const body = authMode === "register"
      ? { email, password, display_name: displayName }
      : { email, password };

    try {
      const response = await fetch(`${API_BASE}${endpoint}`, {
        method: "POST",
        headers: { "Content-Type": "application/json", Accept: "application/json" },
        body: JSON.stringify(body),
      });
      if (!response.ok) throw new Error(await errorFromResponse(response, "Account access could not be completed"));
      const payload = (await response.json()) as TokenPayload;
      window.localStorage.setItem(AUTH_TOKEN_KEY, payload.access_token);
      setToken(payload.access_token);
      setUser(payload.user);
    } catch (cause) {
      setAuthError(cause instanceof Error ? cause.message : "Account access could not be completed.");
    } finally {
      setAuthBusy(false);
    }
  }

  function signOut() {
    window.localStorage.removeItem(AUTH_TOKEN_KEY);
    setToken(null);
    setUser(null);
    setTrips([]);
    setCreatedTrip(null);
    setExpandedTripId(null);
    setEditingTripId(null);
  }

  async function submitTripEdit(event: FormEvent<HTMLFormElement>, trip: Trip) {
    event.preventDefault();
    if (!token) return;
    setEditBusy(true);
    setEditError(null);
    const form = new FormData(event.currentTarget);
    const startDate = String(form.get("start_date") || "") || null;
    const endDate = String(form.get("end_date") || "") || null;
    if ((startDate === null) !== (endDate === null)) {
      setEditError("Add both dates, or clear both dates.");
      setEditBusy(false);
      return;
    }
    if (startDate && endDate && endDate < startDate) {
      setEditError("The end date needs to be on or after the start date.");
      setEditBusy(false);
      return;
    }
    const currency = String(form.get("budget_currency") || "").trim().toUpperCase();
    if (!/^[A-Z]{3}$/.test(currency)) {
      setEditError("Use a three-letter currency code, such as INR, USD or EUR.");
      setEditBusy(false);
      return;
    }
    const budgetRaw = String(form.get("budget_total") || "").trim();
    const budgetAmount = budgetRaw ? Number(budgetRaw) : null;
    if (budgetAmount !== null && (!Number.isFinite(budgetAmount) || budgetAmount <= 0)) {
      setEditError("Enter a budget greater than zero, or leave it blank.");
      setEditBusy(false);
      return;
    }
    const payload = {
      title: String(form.get("title") || "").trim(),
      destination: String(form.get("destination") || "").trim(),
      start_date: startDate,
      end_date: endDate,
      traveller_count: Number(form.get("traveller_count") || 1),
      pace: String(form.get("pace") || "balanced"),
      interests: form.getAll("interests").map(String),
      budget_total: budgetAmount,
      budget_currency: currency,
      notes: String(form.get("notes") || "").trim() || null,
      status: String(form.get("status") || trip.status),
    };
    try {
      const response = await fetch(`${API_BASE}/trips/${trip.id}`, {
        method: "PATCH",
        headers: {
          "Content-Type": "application/json",
          Accept: "application/json",
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify(payload),
      });
      if (!response.ok) throw new Error(await errorFromResponse(response, "Your trip could not be updated"));
      const updated = (await response.json()) as Trip;
      setTrips((current) => current.map((item) => item.id === updated.id ? updated : item));
      setEditingTripId(null);
      setExpandedTripId(updated.id);
    } catch (cause) {
      setEditError(cause instanceof Error ? cause.message : "Your trip could not be updated.");
    } finally {
      setEditBusy(false);
    }
  }

  async function submitTrip(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!token) return;
    setFormBusy(true);
    setFormError(null);
    setCreatedTrip(null);
    const form = new FormData(event.currentTarget);
    const startDate = String(form.get("start_date") || "") || null;
    const endDate = String(form.get("end_date") || "") || null;
    if ((startDate === null) !== (endDate === null)) {
      setFormError("Add both dates, or leave both dates open for now.");
      setFormBusy(false);
      return;
    }
    if (startDate && endDate && endDate < startDate) {
      setFormError("The return date needs to be on or after the start date.");
      setFormBusy(false);
      return;
    }

    const selectedInterests = form.getAll("interests").map(String);
    const budgetRaw = String(form.get("budget_total") || "").trim();
    const destination = String(form.get("destination") || "").trim();
    const title = String(form.get("title") || "").trim();
    const currency = String(form.get("budget_currency") || "USD").trim().toUpperCase();
    const budgetAmount = budgetRaw ? Number(budgetRaw) : null;
    if (budgetAmount !== null && (!Number.isFinite(budgetAmount) || budgetAmount <= 0)) {
      setFormError("Enter a budget greater than zero, or leave it blank.");
      setFormBusy(false);
      return;
    }
    if (!/^[A-Z]{3}$/.test(currency)) {
      setFormError("Use a three-letter currency code, such as INR, USD or EUR.");
      setFormBusy(false);
      return;
    }

    const payload = {
      title: title || null,
      destination,
      start_date: startDate,
      end_date: endDate,
      traveller_count: Number(form.get("traveller_count") || 1),
      pace: String(form.get("pace") || "balanced"),
      interests: selectedInterests,
      budget_total: budgetAmount,
      budget_currency: currency,
      notes: String(form.get("notes") || "").trim() || null,
    };

    try {
      const response = await fetch(`${API_BASE}/trips`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Accept: "application/json",
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify(payload),
      });
      if (!response.ok) throw new Error(await errorFromResponse(response, "Your trip could not be saved"));
      const trip = (await response.json()) as Trip;
      setCreatedTrip(trip);
    } catch (cause) {
      setFormError(cause instanceof Error ? cause.message : "Your trip could not be saved.");
    } finally {
      setFormBusy(false);
    }
  }

  if (!authChecked) {
    return <div className="trip-loading" role="status">Checking your Caravan account…</div>;
  }

  if (!user || !token) {
    return (
      <section className="trip-auth-layout page-wrap">
        <div className="trip-auth-copy">
          <span className="eyebrow"><span className="eyebrow-dot" /> YOUR JOURNEY, YOUR SPACE</span>
          <h1>{mode === "create" ? <>A journey worth<br /><em>making yours.</em></> : <>Your journeys,<br /><em>all together.</em></>}</h1>
          <p>{mode === "create"
            ? "Sign in to keep the details together. Start with a destination, choose your rhythm, and save a trip you can come back to."
            : "Sign in to see the trips you have saved, pick up a plan, and keep the important details close."}</p>
          <div className="trip-auth-stamp"><span>CARAVAN / FIELD NOTE 04</span><strong>Less rush.<br />More real life.</strong></div>
        </div>
        <div className="trip-auth-card">
          <span className="eyebrow">{authMode === "login" ? "WELCOME BACK" : "A PLACE TO BEGIN"}</span>
          <h2>{authMode === "login" ? "Come on in." : "Let’s get you started."}</h2>
          <p>{authMode === "login" ? "Sign in to return to your plans." : "Create an account to save your journeys."}</p>
          <form onSubmit={submitAuth} className="trip-form-stack">
            {authMode === "register" && (
              <label className="trip-field">
                <span>Your name</span>
                <input name="display_name" type="text" minLength={2} maxLength={100} autoComplete="name" required placeholder="What should we call you?" />
              </label>
            )}
            <label className="trip-field">
              <span>Email address</span>
              <input name="email" type="email" autoComplete="email" required placeholder="you@example.com" />
            </label>
            <label className="trip-field">
              <span>Password</span>
              <input name="password" type="password" minLength={authMode === "register" ? 12 : 1} maxLength={128} autoComplete={authMode === "register" ? "new-password" : "current-password"} required placeholder={authMode === "register" ? "At least 12 characters" : "Your password"} />
            </label>
            {authError && <p className="trip-form-error" role="alert">{authError}</p>}
            <button className="trip-submit-button" type="submit" disabled={authBusy}>
              {authBusy ? "One moment…" : authMode === "login" ? "Sign in" : "Create account"}<span aria-hidden="true">↗</span>
            </button>
          </form>
          <div className="trip-auth-switch">
            {authMode === "login" ? "New to Caravan?" : "Already have an account?"}
            <button type="button" onClick={() => { setAuthMode(authMode === "login" ? "register" : "login"); setAuthError(null); }}>
              {authMode === "login" ? "Create an account" : "Sign in instead"}
            </button>
          </div>
          <small className="trip-auth-footnote">Account access uses Caravan’s current email-and-password foundation. Email verification and recovery are not part of this slice.</small>
        </div>
      </section>
    );
  }

  return (
    <section className="trip-workspace page-wrap">
      <div className="trip-workspace-heading">
        <div>
          <span className="eyebrow"><span className="eyebrow-dot" /> {mode === "create" ? "TRIP CREATION / 04" : "YOUR SAVED JOURNEYS"}</span>
          <h1>{mode === "create" ? <>A plan with room<br /><em>to wander.</em></> : <>The journeys<br /><em>taking shape.</em></>}</h1>
          <p>{mode === "create"
            ? "Start with the essentials. Your dates can stay flexible, your pace can be personal, and the plan can grow from here."
            : "The trips you have started, with the details you chose to keep."}</p>
        </div>
        <div className="trip-session-card">
          <span>SIGNED IN AS</span>
          <strong>{user.display_name}</strong>
          <small>{user.email}</small>
          <button type="button" onClick={signOut}>Sign out <span aria-hidden="true">↗</span></button>
        </div>
      </div>

      {mode === "create" ? (
        <div className="trip-builder-grid">
          <div className="trip-builder-aside">
            <span className="trip-aside-index">A SMALL BEGINNING / 01</span>
            <div className="trip-aside-route"><span className="trip-route-start">✳</span><i /><span className="trip-route-end">⌖</span></div>
            <h2>First, the<br /><em>where.</em></h2>
            <p>Then the when, who, and how. Nothing here needs to be perfect before you begin.</p>
            <div className="trip-aside-note"><small>A NOTE FROM CARAVAN</small><strong>Leave a little<br />room for wonder.</strong></div>
          </div>
          <div className="trip-form-card">
            <div className="trip-form-heading"><span>YOUR TRIP DETAILS</span><small>01 — 04</small></div>
            <form onSubmit={submitTrip} className="trip-create-form">
              <div className="trip-form-section">
                <div className="trip-section-heading"><span>01</span><div><h2>Where are we going?</h2><p>A destination is enough to get started.</p></div></div>
                <label className="trip-field">
                  <span>Destination <i>Required</i></span>
                  <input name="destination" type="text" minLength={2} maxLength={180} required placeholder="A city, town, region or somewhere new" />
                </label>
                <label className="trip-field">
                  <span>Give this trip a name <i>Optional</i></span>
                  <input name="title" type="text" maxLength={160} placeholder="A slow week in the hills" />
                </label>
              </div>

              <div className="trip-form-section">
                <div className="trip-section-heading"><span>02</span><div><h2>When and with whom?</h2><p>Leave dates open if you are still figuring them out.</p></div></div>
                <div className="trip-field-grid">
                  <label className="trip-field"><span>Start date</span><input name="start_date" type="date" /></label>
                  <label className="trip-field"><span>End date</span><input name="end_date" type="date" /></label>
                </div>
                <label className="trip-field trip-traveller-field">
                  <span>Travellers</span>
                  <select name="traveller_count" defaultValue="1">
                    {Array.from({ length: 20 }, (_, index) => index + 1).map((count) => <option value={count} key={count}>{count} {count === 1 ? "traveller" : "travellers"}</option>)}
                  </select>
                </label>
              </div>

              <div className="trip-form-section">
                <div className="trip-section-heading"><span>03</span><div><h2>What should it feel like?</h2><p>Choose a pace that sounds like your kind of day.</p></div></div>
                <div className="trip-pace-options">
                  {PACES.map((pace) => (
                    <label className="trip-pace-option" key={pace.id}>
                      <input type="radio" name="pace" value={pace.id} defaultChecked={pace.id === "balanced"} />
                      <span><strong>{pace.label}</strong><small>{pace.detail}</small></span>
                    </label>
                  ))}
                </div>
                <div className="trip-interest-heading"><strong>Things you are drawn to</strong><small>Pick a few, or none yet.</small></div>
                <div className="trip-interest-grid">
                  {INTERESTS.map((interest) => (
                    <label className="trip-interest-chip" key={interest.id}>
                      <input type="checkbox" name="interests" value={interest.id} />
                      <span className="trip-interest-symbol">{interest.symbol}</span>{interest.label}
                    </label>
                  ))}
                </div>
              </div>

              <div className="trip-form-section">
                <div className="trip-section-heading"><span>04</span><div><h2>Keep a budget in mind.</h2><p>Optional. This is your starting estimate, not a live cost calculation.</p></div></div>
                <div className="trip-budget-row">
                  <label className="trip-field trip-budget-amount"><span>Total budget <i>Optional</i></span><input name="budget_total" type="number" min="0.01" step="0.01" placeholder="e.g. 25000" /></label>
                  <label className="trip-field trip-budget-currency"><span>Currency</span><input name="budget_currency" type="text" maxLength={3} minLength={3} pattern="[A-Za-z]{3}" defaultValue="INR" aria-label="Three-letter budget currency code" /></label>
                </div>
                <label className="trip-field trip-notes-field">
                  <span>Anything else to remember? <i>Optional</i></span>
                  <textarea name="notes" rows={3} maxLength={3000} placeholder="A special occasion, a slower first morning, a place you would love to see…" />
                </label>
              </div>

              {formError && <p className="trip-form-error" role="alert">{formError}</p>}
              <button className="trip-submit-button trip-save-button" type="submit" disabled={formBusy}>
                {formBusy ? "Saving your trip…" : "Save this trip"}<span aria-hidden="true">↗</span>
              </button>
              <p className="trip-form-disclaimer">This creates a saved trip draft. It does not generate an itinerary, calculate routes or verify costs yet.</p>
            </form>
            {createdTrip && (
              <div className="trip-created-notice" role="status">
                <span>✳</span><div><strong>{createdTrip.title} is saved.</strong><p>Your trip is now in My trips. You can return and update the details as the plan takes shape.</p><Link href="/trips">Open My trips ↗</Link></div>
              </div>
            )}
          </div>
        </div>
      ) : (
        <div className="trip-list-area">
          <div className="trip-list-toolbar"><div><span className="eyebrow">A LITTLE COLLECTION OF SOMEWHERE</span><p>{trips.length} {trips.length === 1 ? "trip" : "trips"} saved</p></div><Link href="/plan" className="button-primary">Start a new trip <span aria-hidden="true">↗</span></Link></div>
          {tripsBusy && <div className="trip-loading" role="status">Gathering your saved journeys…</div>}
          {tripsError && <p className="trip-form-error" role="alert">{tripsError}</p>}
          {!tripsBusy && !tripsError && trips.length === 0 && (
            <div className="trip-empty-state"><span>⌖</span><h2>There is room for a first journey.</h2><p>Start with somewhere you would like to go. The dates, details and shape of the trip can come together over time.</p><Link href="/plan" className="button-primary">Make your first trip <span aria-hidden="true">↗</span></Link></div>
          )}
          <div className="trip-saved-grid">
            {trips.map((trip, index) => (
              <article className={`trip-saved-card trip-card-tone-${index % 3}`} key={trip.id}>
                <div className="trip-card-topline"><span>JOURNEY / {String(index + 1).padStart(2, "0")}</span><span className={`trip-status trip-status-${trip.status}`}>{trip.status}</span></div>
                <span className="trip-card-pin">⌖</span>
                <h2>{trip.title}</h2>
                <p className="trip-card-destination">{trip.destination}</p>
                <div className="trip-card-date">{formatDateRange(trip.start_date, trip.end_date)}</div>
                <div className="trip-card-facts"><span>{trip.traveller_count} {trip.traveller_count === 1 ? "traveller" : "travellers"}</span><span>{trip.pace || "Pace open"}</span></div>
                <div className="trip-card-bottom"><strong>{formatBudget(trip.budget_total, trip.budget_currency)}</strong><button type="button" onClick={() => setExpandedTripId(expandedTripId === trip.id ? null : trip.id)} aria-expanded={expandedTripId === trip.id}>{expandedTripId === trip.id ? "Close details" : "Trip details"} <span aria-hidden="true">{expandedTripId === trip.id ? "−" : "↗"}</span></button></div>
                <Link className="trip-open-link" href={`/trips/${trip.id}`}>Open trip workspace <span aria-hidden="true">↗</span></Link>
                {expandedTripId === trip.id && (
                  <div className="trip-card-expanded">
                    <strong>What draws you there</strong>
                    <p>{trip.interests.length ? trip.interests.map((interest) => interest.replace(/_/g, " ")).join(" · ") : "Interests not chosen yet."}</p>
                    {trip.notes && <><strong>Your note</strong><p>{trip.notes}</p></>}
                    <small>Saved {new Date(trip.updated_at).toLocaleDateString()} · Revision {trip.revision}</small>
                    <button className="trip-edit-trigger" type="button" onClick={() => { setEditingTripId(editingTripId === trip.id ? null : trip.id); setEditError(null); }}>
                      {editingTripId === trip.id ? "Close editor" : "Edit trip details"} <span aria-hidden="true">↗</span>
                    </button>
                    {editingTripId === trip.id && (
                      <form className="trip-edit-form" onSubmit={(event) => submitTripEdit(event, trip)}>
                        <label className="trip-field"><span>Trip name</span><input name="title" defaultValue={trip.title} minLength={2} maxLength={160} required /></label>
                        <label className="trip-field"><span>Destination</span><input name="destination" defaultValue={trip.destination} minLength={2} maxLength={180} required /></label>
                        <div className="trip-field-grid">
                          <label className="trip-field"><span>Start date</span><input name="start_date" type="date" defaultValue={trip.start_date || ""} /></label>
                          <label className="trip-field"><span>End date</span><input name="end_date" type="date" defaultValue={trip.end_date || ""} /></label>
                        </div>
                        <div className="trip-field-grid">
                          <label className="trip-field"><span>Travellers</span><select name="traveller_count" defaultValue={trip.traveller_count}>{Array.from({ length: 20 }, (_, index) => index + 1).map((count) => <option key={count} value={count}>{count}</option>)}</select></label>
                          <label className="trip-field"><span>Pace</span><select name="pace" defaultValue={trip.pace || "balanced"}>{PACES.map((pace) => <option key={pace.id} value={pace.id}>{pace.label}</option>)}</select></label>
                        </div>
                        <div className="trip-field-grid">
                          <label className="trip-field"><span>Budget</span><input name="budget_total" type="number" min="0.01" step="0.01" defaultValue={trip.budget_total || ""} placeholder="Optional" /></label>
                          <label className="trip-field"><span>Currency</span><input name="budget_currency" minLength={3} maxLength={3} pattern="[A-Za-z]{3}" defaultValue={trip.budget_currency} required /></label>
                        </div>
                        <label className="trip-field"><span>Status</span><select name="status" defaultValue={trip.status}><option value="draft">Draft</option><option value="planned">Planned</option><option value="completed">Completed</option><option value="cancelled">Cancelled</option></select></label>
                        <div className="trip-edit-interests"><strong>Interests</strong><div className="trip-interest-grid">{INTERESTS.map((interest) => <label className="trip-interest-chip" key={interest.id}><input type="checkbox" name="interests" value={interest.id} defaultChecked={trip.interests.includes(interest.id)} /><span className="trip-interest-symbol">{interest.symbol}</span>{interest.label}</label>)}</div></div>
                        <label className="trip-field"><span>Notes</span><textarea name="notes" rows={3} maxLength={3000} defaultValue={trip.notes || ""} /></label>
                        {editError && <p className="trip-form-error" role="alert">{editError}</p>}
                        <button className="trip-submit-button" type="submit" disabled={editBusy}>{editBusy ? "Updating…" : "Save changes"}<span aria-hidden="true">↗</span></button>
                      </form>
                    )}
                  </div>
                )}
              </article>
            ))}
          </div>
        </div>
      )}
    </section>
  );
}
