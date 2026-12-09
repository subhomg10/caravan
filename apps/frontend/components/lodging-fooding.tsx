"use client";

import { FormEvent, useEffect, useState } from "react";
import { API_BASE, getApiError } from "@/lib/caravan-api";

type City = { name: string; formatted?: string; latitude: number; longitude: number; state?: string | null; country?: string | null };
type StayPlace = {
  id: string; name: string; address: string; rating: number | null; ratingCount: number | null;
  priceLevel: string | null; website: string | null; mapUrl: string | null; distance: number | null;
  source: string;
};
type GooglePlace = { place_id: string; display_name: string; formatted_address?: string | null; rating?: number | null; user_rating_count?: number | null; price_level?: string | null; website_uri?: string | null; google_maps_uri?: string | null; distance_m?: number | null };
type GeoPlace = { place_id: string; name: string; formatted?: string | null; website?: string | null; map_url?: string | null; distance_m?: number | null; data_source?: string };

function distanceText(value: number | null) {
  if (value === null) return "Distance unavailable";
  return value < 1000 ? `${Math.max(1, Math.round(value))} m away` : `${(value / 1000).toFixed(1)} km away`;
}
function priceText(value: string | null) {
  if (!value) return null;
  const labels: Record<string, string> = {
    PRICE_LEVEL_FREE: "Free", PRICE_LEVEL_INEXPENSIVE: "Budget",
    PRICE_LEVEL_MODERATE: "Mid-range", PRICE_LEVEL_EXPENSIVE: "Upscale",
    PRICE_LEVEL_VERY_EXPENSIVE: "Premium",
  };
  return labels[value] || null;
}

export function LodgingFooding() {
  const [query, setQuery] = useState("");
  const [city, setCity] = useState<City | null>(null);
  const [mode, setMode] = useState<"stays" | "food">("stays");
  const [radius, setRadius] = useState(5000);
  const [places, setPlaces] = useState<StayPlace[]>([]);
  const [loadingCity, setLoadingCity] = useState(false);
  const [loadingPlaces, setLoadingPlaces] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [sourceNote, setSourceNote] = useState("Search a city to see nearby accommodation and places to eat.");

  async function resolveCity(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (query.trim().length < 2) { setError("Enter a city or town name."); return; }
    setLoadingCity(true); setError(null); setCity(null); setPlaces([]);
    try {
      const response = await fetch(`${API_BASE}/local/resolve?query=${encodeURIComponent(query.trim())}`, { cache: "no-store" });
      if (!response.ok) throw new Error(await getApiError(response, "We could not find that city"));
      const resolved = await response.json() as City;
      setCity(resolved); setQuery(resolved.name);
    } catch (cause) { setError(cause instanceof Error ? cause.message : "City search failed."); }
    finally { setLoadingCity(false); }
  }

  useEffect(() => {
    if (!city) return;
    const controller = new AbortController();
    async function loadPlaces() {
      setLoadingPlaces(true); setError(null); setPlaces([]);
      const googleCategory = mode === "stays" ? "stays" : "food_drink";
      const localCategory = mode === "stays" ? "stays" : "food";
      const googleParams = new URLSearchParams({ latitude: String(city!.latitude), longitude: String(city!.longitude), category: googleCategory, radius_m: String(Math.min(radius, 10000)), max_results: "20", rank_preference: "POPULARITY" });
      try {
        const googleResponse = await fetch(`${API_BASE}/places/nearby?${googleParams.toString()}`, { signal: controller.signal, cache: "no-store" });
        if (googleResponse.ok) {
          const payload = await googleResponse.json() as { results?: GooglePlace[] };
          const rows = (payload.results || []).map((item) => ({
            id: item.place_id, name: item.display_name, address: item.formatted_address || "Address not supplied",
            rating: item.rating ?? null, ratingCount: item.user_rating_count ?? null, priceLevel: item.price_level ?? null,
            website: item.website_uri || null, mapUrl: item.google_maps_uri || `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(item.display_name + " " + city!.name)}`,
            distance: item.distance_m ?? null, source: "Google Places",
          }));
          if (rows.length > 0) {
            setPlaces(rows); setSourceNote("Places, ratings and price levels are shown only when Google supplies them. Distances are straight-line estimates, not route times.");
            setLoadingPlaces(false);
            return;
          }
        }
        if (controller.signal.aborted) return;
      } catch (cause) { if (cause instanceof DOMException && cause.name === "AbortError") return; }

      // Geoapify fallback keeps discovery available if Google Places is not configured.
      const fallbackParams = new URLSearchParams({ latitude: String(city!.latitude), longitude: String(city!.longitude), category: localCategory, radius_m: String(Math.min(radius, 20000)), limit: "24", language: "en" });
      try {
        const fallbackResponse = await fetch(`${API_BASE}/local/nearby?${fallbackParams.toString()}`, { signal: controller.signal, cache: "no-store" });
        if (!fallbackResponse.ok) throw new Error(await getApiError(fallbackResponse, "Nearby places could not be loaded"));
        const payload = await fallbackResponse.json() as { results?: GeoPlace[]; coverage_note?: string; attribution?: string };
        const rows = (payload.results || []).map((item) => ({
          id: item.place_id, name: item.name, address: item.formatted || "Address not supplied",
          rating: null, ratingCount: null, priceLevel: null, website: item.website || null, mapUrl: item.map_url || null,
          distance: item.distance_m ?? null, source: item.data_source || "Geoapify / OpenStreetMap",
        }));
        setPlaces(rows); setSourceNote("Using the open local-place catalogue. This fallback does not provide verified ratings or accommodation price levels. " + (payload.coverage_note || ""));
      } catch (cause) {
        if (cause instanceof DOMException && cause.name === "AbortError") return;
        setPlaces([]); setError(cause instanceof Error ? cause.message : "Nearby places could not be loaded.");
        setSourceNote("Search could not be completed.");
      } finally { if (!controller.signal.aborted) setLoadingPlaces(false); }
    }
    void loadPlaces();
    return () => controller.abort();
  }, [city, mode, radius]);

  return (
    <section className="stay-page page-wrap">
      <header className="stay-intro">
        <span className="eyebrow"><span className="eyebrow-dot" /> THE COMFORT & FLAVOUR GUIDE</span>
        <h1>Find a place to stay.<br /><em>Find something good to eat.</em></h1>
        <p>Discover nearby hotels, guest houses, cafés and restaurants around your destination. Compare provider ratings, check websites and open the map without leaving Caravan.</p>
      </header>
      <form className="stay-search" onSubmit={resolveCity}>
        <label htmlFor="stay-city">YOUR DESTINATION</label>
        <div className="stay-search-row"><span aria-hidden="true">⌖</span><input id="stay-city" value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Try Siliguri, Darjeeling, Kolkata…" /><button className="button-primary" type="submit" disabled={loadingCity}>{loadingCity ? "Finding…" : "Find nearby"}<span>↗</span></button></div>
        <small>Search uses the resolved city centre. Change the radius to look further out.</small>
      </form>
      {error && <p className="stay-error" role="alert">{error}</p>}
      {city && <div className="stay-results">
        <div className="stay-city-banner"><div><span className="eyebrow">YOUR SEARCH AREA</span><h2>{city.name}</h2><p>{city.formatted || [city.state, city.country].filter(Boolean).join(" · ")}</p></div><label>RADIUS <select value={radius} onChange={(event) => setRadius(Number(event.target.value))}><option value={2000}>2 km</option><option value={5000}>5 km</option><option value={10000}>10 km</option><option value={20000}>20 km</option></select></label></div>
        <div className="stay-controls"><div className="stay-tabs" role="group" aria-label="Choose places"><button type="button" className={mode === "stays" ? "active" : ""} aria-pressed={mode === "stays"} onClick={() => setMode("stays")}>⌂ <span>Hotels & stays</span></button><button type="button" className={mode === "food" ? "active" : ""} aria-pressed={mode === "food"} onClick={() => setMode("food")}>⌁ <span>Food & cafés</span></button></div><span className="stay-result-count">{places.length ? `${places.length} places found` : "CURATED BY DISTANCE & POPULARITY"}</span></div>
        {loadingPlaces && <div className="stay-loading"><span /> Looking around {city.name}…</div>}
        {!loadingPlaces && !places.length && !error && <div className="stay-empty"><strong>No places surfaced in this search.</strong><p>Try a wider radius or switch between accommodation and food.</p></div>}
        {!loadingPlaces && places.length > 0 && <div className="stay-grid">{places.map((place, index) => {
          const price = priceText(place.priceLevel);
          const hotelSearch = `https://www.google.com/travel/search?q=${encodeURIComponent(`${place.name} ${city.name}`)}`;
          return <article className="stay-card" key={place.id}>
            <div className="stay-card-top"><span>{mode === "stays" ? "STAY" : "FOOD & DRINK"} / {String(index + 1).padStart(2, "0")}</span><span>{distanceText(place.distance)}</span></div>
            <h3>{place.name}</h3><p className="stay-address">{place.address}</p>
            <div className="stay-metrics">{place.rating !== null ? <span className="stay-rating">★ {place.rating.toFixed(1)}{place.ratingCount ? ` · ${place.ratingCount.toLocaleString()} reviews` : ""}</span> : <span className="stay-muted">Rating not supplied</span>}{price ? <span className="stay-price">{price} price level</span> : <span className="stay-muted">Price level unavailable</span>}</div>
            {mode === "stays" && <p className="stay-rate-note">Indicative provider price category only — not a live nightly room rate.</p>}
            <div className="stay-card-links">{place.website && <a href={place.website} target="_blank" rel="noreferrer">Official website ↗</a>}{mode === "stays" && <a href={hotelSearch} target="_blank" rel="noreferrer">Check room rates ↗</a>}{place.mapUrl && <a href={place.mapUrl} target="_blank" rel="noreferrer">Open map ↗</a>}</div>
            <small className="stay-source">{place.source}</small>
          </article>;
        })}</div>}
        <p className="stay-source-note">{sourceNote} Hotel rates and room availability depend on your dates; confirm them with the hotel or booking provider before travelling.</p>
      </div>}
    </section>
  );
}
