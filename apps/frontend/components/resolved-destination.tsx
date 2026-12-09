"use client";

import { afterBrowserPaint } from "@/lib/after-browser-paint";
import { useEffect, useState } from "react";
import { PlaceDiscovery } from "@/components/place-discovery";

type Capability = {
  status: "available" | "unavailable" | "not_implemented" | "not_checked";
  source?: string | null;
  note?: string | null;
};

type DestinationContext = {
  place_id: string;
  display_name: string;
  formatted_address: string | null;
  coordinates: { latitude: number; longitude: number } | null;
  locality: string | null;
  region: string | null;
  country: string | null;
  country_code: string | null;
  administrative_hierarchy: string[];
  timezone: string | null;
  timezone_version: string | null;
  language_hint: string;
  place_types: string[];
  google_maps_uri: string | null;
  source: string;
  provider: string;
  retrieved_at: string;
  capabilities: Record<string, Capability>;
  coverage_note: string;
};

type CultureNotes = { culture: string; foods: string[]; local_note: string; notice: string };
type ApiError = { detail?: { message?: string } | string };

const API_BASE = (process.env.NEXT_PUBLIC_API_BASE_URL || "http://127.0.0.1:8000/api/v1").replace(/\/$/, "");

function getErrorMessage(payload: ApiError, fallback: string): string {
  if (typeof payload.detail === "string") return payload.detail;
  return payload.detail?.message || fallback;
}

function capabilityLabel(status: Capability["status"]): string {
  switch (status) {
    case "available": return "Available";
    case "unavailable": return "Not returned";
    case "not_implemented": return "Coming in a later build phase";
    case "not_checked": return "Not checked";
  }
}

export function ResolvedDestination({
  placeId,
  sessionToken,
  languageCode = "en",
}: {
  placeId: string;
  sessionToken?: string;
  languageCode?: string;
}) {
  const [destination, setDestination] = useState<DestinationContext | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [cultureNotes, setCultureNotes] = useState<CultureNotes | null>(null);
  const [cultureBusy, setCultureBusy] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    async function loadDestination() {
      setLoading(true);
      setError(null);
      try {
        const response = await fetch(`${API_BASE}/destinations/resolve`, {
          method: "POST",
          signal: controller.signal,
          headers: { "Content-Type": "application/json", Accept: "application/json" },
          cache: "no-store",
          body: JSON.stringify({
            place_id: placeId,
            language_code: languageCode,
            ...(sessionToken ? { session_token: sessionToken } : {}),
          }),
        });
        if (!response.ok) {
          let payload: ApiError = {};
          try { payload = (await response.json()) as ApiError; } catch { /* fallback below */ }
          throw new Error(getErrorMessage(payload, `Destination could not be resolved (HTTP ${response.status}).`));
        }
        const payload = (await response.json()) as DestinationContext;
        setDestination(payload);
      } catch (cause) {
        if (cause instanceof DOMException && cause.name === "AbortError") return;
        setError(cause instanceof Error ? cause.message : "The selected destination could not be loaded.");
      } finally {
        if (!controller.signal.aborted) {
          setLoading(false);
          if (typeof window !== "undefined" && sessionToken) {
            const url = new URL(window.location.href);
            url.searchParams.delete("session_token");
            window.history.replaceState(window.history.state, "", `${url.pathname}${url.search}${url.hash}`);
          }
        }
      }
    }
    void loadDestination();
    return () => controller.abort();
  }, [placeId, sessionToken, languageCode]);

  useEffect(() => afterBrowserPaint(() => {
    if (!destination) {
      setCultureNotes(null);
      setCultureBusy(false);
      return;
    }
    const controller = new AbortController();
    setCultureBusy(true);
    setCultureNotes(null);
    const params = new URLSearchParams({
      city: destination.locality || destination.display_name,
      region: destination.region || "",
      country: destination.country || "",
    });
    fetch(`${API_BASE}/local/culture?${params.toString()}`, { signal: controller.signal, cache: "no-store" })
      .then(async (response) => {
        if (!response.ok) throw new Error(`Culture notes unavailable (HTTP ${response.status})`);
        setCultureNotes(await response.json() as CultureNotes);
      })
      .catch((cause) => {
        if (!(cause instanceof DOMException && cause.name === "AbortError")) setCultureNotes(null);
      })
      .finally(() => { if (!controller.signal.aborted) setCultureBusy(false); });
    return () => controller.abort();
  }), [destination]);

  if (loading) {
    return (
      <div className="resolved-destination-state" aria-live="polite">
        <span className="eyebrow">DESTINATION CONTEXT</span>
        <h2>Getting the details right…</h2>
        <p>Resolving the selected place, its location and local time zone.</p>
      </div>
    );
  }

  if (error || !destination) {
    return (
      <div className="resolved-destination-state is-error" role="alert">
        <span className="eyebrow">DESTINATION COULD NOT BE RESOLVED</span>
        <h2>That place needs another look.</h2>
        <p>{error || "No destination details were returned."}</p>
        <p className="destination-retry-note">The search result is not treated as confirmed until its details are retrieved successfully.</p>
      </div>
    );
  }

  const capabilities = Object.entries(destination.capabilities) as [string, Capability][];
  const lastChecked = new Date(destination.retrieved_at);
  const lastCheckedText = Number.isNaN(lastChecked.getTime()) ? "just now" : lastChecked.toLocaleString();

  return (
    <div className="resolved-destination">
      <div className="resolved-destination-heading">
        <span className="eyebrow"><span className="eyebrow-dot" /> DESTINATION RESOLVED</span>
        <h2>{destination.display_name}</h2>
        <p>{destination.formatted_address || "Address not supplied by the provider."}</p>
      </div>

      <div className="destination-context-grid">
        <div><small>LOCALITY</small><strong>{destination.locality || "Not supplied"}</strong></div>
        <div><small>REGION</small><strong>{destination.region || "Not supplied"}</strong></div>
        <div><small>COUNTRY</small><strong>{destination.country || "Not supplied"}{destination.country_code ? ` · ${destination.country_code}` : ""}</strong></div>
        <div><small>LOCAL TIME ZONE</small><strong>{destination.timezone || "Not returned"}</strong></div>
      </div>

      <section className="local-culture-panel destination-culture-panel" aria-label={`Culture and food in ${destination.display_name}`}>
        <div className="local-culture-heading">
          <span className="eyebrow">A LITTLE LOCAL CONTEXT</span>
          <span className="local-culture-tag">CULTURE · FOOD · EVERYDAY LIFE</span>
        </div>
        {cultureBusy && <p className="local-culture-loading">Putting together a few useful local notes…</p>}
        {cultureNotes && (
          <div className="local-culture-grid">
            <div><h3>What shapes the place</h3><p>{cultureNotes.culture}</p></div>
            <div><h3>Worth trying</h3><div className="local-food-chips">{cultureNotes.foods.map((food) => <span key={food}>{food}</span>)}</div></div>
            {cultureNotes.local_note && <div className="local-culture-note"><h3>Local note</h3><p>{cultureNotes.local_note}</p></div>}
            <small className="local-culture-disclaimer">{cultureNotes.notice}</small>
          </div>
        )}
        {!cultureBusy && !cultureNotes && <p className="local-culture-loading">Culture and food notes are temporarily unavailable. Destination details and nearby place search are still available.</p>}
      </section>

      <div className="destination-capabilities">
        <div className="destination-capabilities-heading">
          <div><span className="eyebrow">WHAT WE CAN CONFIRM</span><h3>Destination capabilities</h3></div>
          <span className="capability-updated">Checked {lastCheckedText}</span>
        </div>
        <div className="capability-list">
          {capabilities.map(([key, capability]) => (
            <div className="capability-row" key={key}>
              <span>{key.replace(/_/g, " ")}</span>
              <strong className={`capability-status status-${capability.status}`}>{capabilityLabel(capability.status)}</strong>
            </div>
          ))}
        </div>
        <p className="coverage-note">{destination.coverage_note}</p>
      </div>

      <div className="destination-source-row">
        <span className="destination-attribution" translate="no">Google Maps</span>
        <span>Live provider response · not stored by Caravan</span>
        {destination.google_maps_uri && <a href={destination.google_maps_uri} target="_blank" rel="noreferrer">Open in Google Maps ↗</a>}
      </div>
      {destination.coordinates && (
        <>
          <p className="destination-coordinate-note">Coordinates returned for this selection: {destination.coordinates.latitude.toFixed(5)}, {destination.coordinates.longitude.toFixed(5)}. Used transiently to search nearby places; Caravan does not save the coordinates or provider place records.</p>
          <PlaceDiscovery
            latitude={destination.coordinates.latitude}
            longitude={destination.coordinates.longitude}
            destinationName={destination.display_name}
          />
        </>
      )}
    </div>
  );
}
