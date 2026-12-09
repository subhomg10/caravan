"use client";

import { afterBrowserPaint } from "@/lib/after-browser-paint";
import { useCallback, useEffect, useMemo, useState } from "react";
import { useRouter } from "next/navigation";

type LocalCategory = { id: string; label: string; description: string; icon: string };
type City = { name: string; formatted: string; latitude: number; longitude: number; state?: string | null; country?: string | null; country_code?: string | null; confidence?: number | null };
type LocalPlace = { place_id: string; name: string; formatted: string | null; latitude: number; longitude: number; categories: string[]; primary_category: string; distance_m: number | null; website: string | null; phone: string | null; opening_hours: string | null; data_source: string; map_url: string };
type NearbyPayload = { results: LocalPlace[]; coverage_note: string; retrieved_at: string; attribution: string; status: string };
type CultureNotes = { culture: string; foods: string[]; local_note: string; notice: string };
type ApiError = { detail?: { message?: string } | string };

const API_BASE = (process.env.NEXT_PUBLIC_API_BASE_URL || "http://127.0.0.1:8000/api/v1").replace(/\/$/, "");
const CITY_CARDS = [
  { name: "Kolkata", region: "West Bengal · India", image: "https://images.unsplash.com/photo-1693074466947-f0fc0b4f44b5?auto=format&fit=crop&w=900&q=78", note: "Old lanes, river light, tiny institutions" },
  { name: "Darjeeling", region: "West Bengal · India", image: "https://images.unsplash.com/photo-1544735716-392fe2489ffa?auto=format&fit=crop&w=900&q=78", note: "Tea gardens and mountain mornings" },
  { name: "Siliguri", region: "West Bengal · India", image: "https://images.unsplash.com/photo-1500530855697-b586d89ba3ee?auto=format&fit=crop&w=900&q=78", note: "A gateway with its own local rhythm" },
  { name: "Gangtok", region: "Sikkim · India", image: "https://images.unsplash.com/photo-1626621341517-bbf3d9990a23?auto=format&fit=crop&w=900&q=78", note: "Hillside neighbourhoods and viewpoints" },
  { name: "Jaipur", region: "Rajasthan · India", image: "https://images.unsplash.com/photo-1599661046827-dacff0c0f09a?auto=format&fit=crop&w=900&q=78", note: "Beyond the palaces and pink walls" },
  { name: "Varanasi", region: "Uttar Pradesh · India", image: "https://images.unsplash.com/photo-1561361513-2d000a50f0dc?auto=format&fit=crop&w=900&q=78", note: "The city between the ghats" },
];

async function parseError(response: Response, fallback: string): Promise<string> {
  try {
    const payload = (await response.json()) as ApiError;
    if (typeof payload.detail === "string") return payload.detail;
    if (payload.detail?.message) return payload.detail.message;
  } catch { /* keep fallback */ }
  return `${fallback} (HTTP ${response.status})`;
}

function slugify(value: string) {
  return value.trim().toLowerCase().replace(/[^\p{L}\p{N}]+/gu, "-").replace(/^-|-$/g, "");
}

function readableCitySlug(value: string) {
  return decodeURIComponent(value).replace(/[-_]+/g, " ").replace(/\s+/g, " ").trim();
}

function distanceLabel(meters: number | null) {
  if (meters === null) return "Distance not available";
  return meters < 1000 ? `${Math.max(1, Math.round(meters))} m from centre` : `${(meters / 1000).toFixed(1)} km from centre`;
}

function categoryLabel(value: string) {
  return value.split(".").slice(-1)[0].replace(/_/g, " ").replace(/\b\w/g, (letter) => letter.toUpperCase());
}

export function LocalPlaces({ citySlug }: { citySlug?: string }) {
  const router = useRouter();
  const [query, setQuery] = useState(citySlug ? readableCitySlug(citySlug) : "");
  const [city, setCity] = useState<City | null>(null);
  const [categories, setCategories] = useState<LocalCategory[]>([]);
  const [category, setCategory] = useState("offbeat");
  const [radius, setRadius] = useState(5000);
  const [places, setPlaces] = useState<LocalPlace[]>([]);
  const [coverageNote, setCoverageNote] = useState("");
  const [attribution, setAttribution] = useState("Geoapify · OpenStreetMap contributors");
  const [loadingCity, setLoadingCity] = useState(false);
  const [loadingPlaces, setLoadingPlaces] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [placesError, setPlacesError] = useState<string | null>(null);
  const [cultureNotes, setCultureNotes] = useState<CultureNotes | null>(null);
  const [cultureBusy, setCultureBusy] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    fetch(`${API_BASE}/local/categories`, { signal: controller.signal, cache: "no-store" })
      .then(async (response) => {
        if (!response.ok) throw new Error(await parseError(response, "Categories could not be loaded"));
        const payload = (await response.json()) as { categories?: LocalCategory[] };
        setCategories(Array.isArray(payload.categories) ? payload.categories : []);
      })
      .catch((cause) => {
        if (!(cause instanceof DOMException && cause.name === "AbortError")) setError(cause instanceof Error ? cause.message : "Local categories could not be loaded.");
      });
    return () => controller.abort();
  }, []);

  const resolveCity = useCallback(async (value: string, pushRoute = true) => {
    const clean = value.trim();
    if (clean.length < 2) { setError("Enter at least two characters to search for a city."); return; }
    setLoadingCity(true);
    setError(null);
    setPlacesError(null);
    setCity(null);
    setPlaces([]);
    try {
      const response = await fetch(`${API_BASE}/local/resolve?query=${encodeURIComponent(clean)}`, { cache: "no-store" });
      if (!response.ok) throw new Error(await parseError(response, "That city could not be resolved"));
      const result = (await response.json()) as City;
      setCity(result);
      setQuery(result.name || clean);
      setCategory("offbeat");
      if (pushRoute) router.push(`/local/${slugify(result.name || clean)}`);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "The city could not be resolved.");
    } finally {
      setLoadingCity(false);
    }
  }, [router]);

  useEffect(() => afterBrowserPaint(() => {
    if (!citySlug) return;
    void resolveCity(readableCitySlug(citySlug), false);
  }), [citySlug, resolveCity]);

  useEffect(() => {
    if (!city) return;
    const { latitude, longitude } = city;
    const controller = new AbortController();
    async function loadPlaces() {
      setLoadingPlaces(true);
      setPlacesError(null);
      const params = new URLSearchParams({
        latitude: String(latitude), longitude: String(longitude), category,
        radius_m: String(radius), limit: "24", language: typeof navigator !== "undefined" ? navigator.language || "en" : "en",
      });
      try {
        const response = await fetch(`${API_BASE}/local/nearby?${params.toString()}`, { signal: controller.signal, cache: "no-store" });
        if (!response.ok) throw new Error(await parseError(response, "Nearby places could not be loaded"));
        const payload = (await response.json()) as NearbyPayload;
        setPlaces(Array.isArray(payload.results) ? payload.results : []);
        setCoverageNote(payload.coverage_note || "");
        setAttribution(payload.attribution || "Geoapify · OpenStreetMap contributors");
      } catch (cause) {
        if (cause instanceof DOMException && cause.name === "AbortError") return;
        setPlaces([]);
        setPlacesError(cause instanceof Error ? cause.message : "Nearby places could not be loaded.");
      } finally {
        if (!controller.signal.aborted) setLoadingPlaces(false);
      }
    }
    void loadPlaces();
    return () => controller.abort();
  }, [city, category, radius]);

  useEffect(() => afterBrowserPaint(() => {
    if (!city) { setCultureNotes(null); return; }
    const controller = new AbortController();
    setCultureBusy(true);
    setCultureNotes(null);
    const params = new URLSearchParams({ city: city.name, region: city.state || "", country: city.country || "" });
    fetch(`${API_BASE}/local/culture?${params.toString()}`, { signal: controller.signal, cache: "no-store" })
      .then(async (response) => {
        if (!response.ok) throw new Error(await parseError(response, "City notes are not available right now"));
        setCultureNotes(await response.json() as CultureNotes);
      })
      .catch((cause) => {
        if (!(cause instanceof DOMException && cause.name === "AbortError")) setCultureNotes(null);
      })
      .finally(() => { if (!controller.signal.aborted) setCultureBusy(false); });
    return () => controller.abort();
  }), [city]);

  const activeCategory = useMemo(() => categories.find((item) => item.id === category), [categories, category]);

  return (
    <section className="local-page page-wrap">
      <div className="local-page-intro">
        <div>
          <span className="eyebrow"><span className="eyebrow-dot" /> THE LOCAL LAYER / FIELD NOTES</span>
          <h1>Find the city<br /><em>between the landmarks.</em></h1>
          <p>Pick a city. Browse the smaller corners, local places and useful stops that rarely make the first page of a travel guide.</p>
        </div>
        <form className="local-city-search" onSubmit={(event) => { event.preventDefault(); void resolveCity(query); }}>
          <label htmlFor="local-city-input">CHOOSE A CITY OR TOWN</label>
          <div className="local-city-input-row">
            <span aria-hidden="true">⌖</span>
            <input id="local-city-input" value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Try Kolkata, Darjeeling…" />
            <button type="submit" disabled={loadingCity}>{loadingCity ? "Finding" : "Explore"} <span aria-hidden="true">↗</span></button>
          </div>
          {error && <p className="local-error" role="alert">{error}</p>}
        </form>
      </div>

      {!city && !loadingCity && (
        <div className="local-city-selection">
          <div className="local-section-title"><div><span className="eyebrow">START WITH SOMEWHERE FAMILIAR</span><h2>Choose a city to wander.</h2></div><span>01 — 06 / CITY INDEX</span></div>
          <div className="local-city-grid">
            {CITY_CARDS.map((item, index) => (
              <button className="local-city-card" key={item.name} type="button" onClick={() => { setQuery(item.name); void resolveCity(item.name); }}>
                <div className="local-city-image" style={{ backgroundImage: `linear-gradient(180deg, transparent 20%, rgba(24,17,24,.76) 100%), url("${item.image}")` }}>
                  <span className="local-city-number">0{index + 1}</span><span className="local-city-arrow">↗</span>
                  <div><small>{item.region}</small><strong>{item.name}</strong></div>
                </div>
                <p>{item.note}</p>
              </button>
            ))}
          </div>
        </div>
      )}

      {loadingCity && <div className="local-loading-panel"><span className="local-loading-orbit" /><strong>Finding the city on the map…</strong><small>Resolving its centre before we look around.</small></div>}

      {city && (
        <div className="local-results-area">
          <div className="local-city-banner">
            <div><span className="eyebrow">CITY / DESTINATION RESOLVED</span><h2>{city.name}</h2><p>{city.formatted}</p></div>
            <button type="button" className="local-change-city" onClick={() => { setCity(null); setPlaces([]); setError(null); setQuery(""); router.push("/local"); }}>Choose another city ↗</button>
          </div>
          <section className="local-culture-panel" aria-label={`Culture and food in ${city.name}`}>
            <div className="local-culture-heading"><span className="eyebrow">A LITTLE LOCAL CONTEXT</span><span className="local-culture-tag">CULTURE · FOOD · ETIQUETTE</span></div>
            {cultureBusy && <p className="local-culture-loading">Putting together a few useful local notes…</p>}
            {cultureNotes && (
              <div className="local-culture-grid">
                <div><h3>What shapes the place</h3><p>{cultureNotes.culture}</p></div>
                <div><h3>Worth trying</h3><div className="local-food-chips">{cultureNotes.foods.map((food) => <span key={food}>{food}</span>)}</div></div>
                {cultureNotes.local_note && <div className="local-culture-note"><h3>Local note</h3><p>{cultureNotes.local_note}</p></div>}
                <small className="local-culture-disclaimer">{cultureNotes.notice}</small>
              </div>
            )}
            {!cultureBusy && !cultureNotes && <p className="local-culture-loading">Culture and food notes are temporarily unavailable. Nearby places are still ready to explore.</p>}
          </section>
          <div className="local-results-heading"><div><span className="eyebrow">WHAT&apos;S AROUND HERE</span><h3>Take the <em>less obvious</em> route.</h3></div><label className="local-radius">SEARCH RADIUS <select value={radius} onChange={(event) => setRadius(Number(event.target.value))}><option value={2000}>2 km</option><option value={5000}>5 km</option><option value={10000}>10 km</option><option value={20000}>20 km</option></select></label></div>
          <div className="local-category-tabs" role="group" aria-label="Local place categories">
            {categories.map((item) => <button type="button" key={item.id} className={category === item.id ? "is-active" : ""} onClick={() => setCategory(item.id)} aria-pressed={category === item.id}><span>{item.icon}</span>{item.label}</button>)}
          </div>
          {activeCategory && <p className="local-category-description">{activeCategory.description}</p>}
          {loadingPlaces && <div className="local-loading-inline" aria-live="polite"><span /> Looking for {activeCategory?.label.toLowerCase() || "local places"} around {city.name}…</div>}
          {placesError && <p className="local-error" role="alert">{placesError}</p>}
          {!loadingPlaces && !placesError && places.length === 0 && <div className="local-empty"><span>⌖</span><strong>No matches surfaced in this category.</strong><p>Try a wider search radius or choose another category. A quiet result does not mean there is nothing worth finding.</p></div>}
          {!placesError && places.length > 0 && <div className="local-place-grid">
            {places.map((place, index) => <article className="local-place-card" key={place.place_id}>
              <div className="local-place-topline"><span>FIELD FIND / {String(index + 1).padStart(2, "0")}</span><span>{distanceLabel(place.distance_m)}</span></div>
              <div className="local-place-pin">⌖</div>
              <h4>{place.name}</h4>
              <p className="local-place-type">{categoryLabel(place.primary_category)}</p>
              <p className="local-place-address">{place.formatted || "Address not supplied by the place catalogue."}</p>
              {place.opening_hours && <p className="local-place-hours">{place.opening_hours}</p>}
              <div className="local-place-footer"><span>{place.data_source}</span><div>{place.website && <a href={place.website} target="_blank" rel="noreferrer">Website ↗</a>}{place.phone && <a href={`tel:${place.phone}`}>Call</a>}<a href={place.map_url} target="_blank" rel="noreferrer">Map ↗</a></div></div>
            </article>)}
          </div>}
          <p className="local-coverage-note">{coverageNote} <span>{attribution}</span></p>
        </div>
      )}
    </section>
  );
}
