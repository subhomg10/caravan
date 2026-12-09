"use client";

import { useEffect, useMemo, useState } from "react";

type PlaceCategory = {
  id: string;
  label: string;
  description: string;
  icon: string;
};

type NearbyPlace = {
  place_id: string;
  display_name: string;
  formatted_address: string | null;
  coordinates: { latitude: number; longitude: number } | null;
  primary_type: string | null;
  types: string[];
  google_maps_uri: string | null;
  distance_m: number | null;
};

type NearbyResponse = {
  status: "results" | "no_results";
  category: string;
  radius_m: number;
  retrieved_at: string;
  results: NearbyPlace[];
  coverage_note: string;
  attribution: string;
};

type PlaceDetails = {
  place_id: string;
  display_name: string;
  formatted_address: string | null;
  coordinates: { latitude: number; longitude: number } | null;
  primary_type: string | null;
  types: string[];
  rating: number | null;
  user_rating_count: number | null;
  price_level: string | null;
  opening_hours: { open_now: boolean | null; weekday_descriptions: string[] } | null;
  website_uri: string | null;
  phone_number: string | null;
  google_maps_uri: string | null;
  retrieved_at: string;
  coverage_note: string;
};

type ApiError = { detail?: { message?: string } | string };

const API_BASE = (process.env.NEXT_PUBLIC_API_BASE_URL || "http://127.0.0.1:8000/api/v1").replace(/\/$/, "");

async function readApiError(response: Response, fallback: string): Promise<string> {
  try {
    const payload = (await response.json()) as ApiError;
    if (typeof payload.detail === "string") return payload.detail;
    if (payload.detail?.message) return payload.detail.message;
  } catch {
    // Keep the user-facing fallback when an intermediary returns non-JSON.
  }
  return `${fallback} (HTTP ${response.status}).`;
}

function formatDistance(distance: number | null): string {
  if (distance === null) return "Distance not supplied";
  if (distance < 1000) return `About ${Math.max(1, distance)} m away`;
  return `About ${(distance / 1000).toFixed(1)} km away`;
}

function formatType(value: string | null): string {
  if (!value) return "Place";
  return value.replace(/_/g, " ").replace(/\b\w/g, (letter) => letter.toUpperCase());
}

function formatPrice(value: string | null): string | null {
  if (!value) return null;
  const labels: Record<string, string> = {
    PRICE_LEVEL_FREE: "Free",
    PRICE_LEVEL_INEXPENSIVE: "Inexpensive",
    PRICE_LEVEL_MODERATE: "Moderate",
    PRICE_LEVEL_EXPENSIVE: "Expensive",
    PRICE_LEVEL_VERY_EXPENSIVE: "Very expensive",
  };
  return labels[value] || null;
}

export function PlaceDiscovery({
  latitude,
  longitude,
  destinationName,
}: {
  latitude: number;
  longitude: number;
  destinationName: string;
}) {
  const [categories, setCategories] = useState<PlaceCategory[]>([]);
  const [category, setCategory] = useState("food_drink");
  const [radius, setRadius] = useState(3000);
  const [rank, setRank] = useState<"POPULARITY" | "DISTANCE">("POPULARITY");
  const [places, setPlaces] = useState<NearbyPlace[]>([]);
  const [loadingCategories, setLoadingCategories] = useState(true);
  const [loadingPlaces, setLoadingPlaces] = useState(false);
  const [categoryError, setCategoryError] = useState<string | null>(null);
  const [placesError, setPlacesError] = useState<string | null>(null);
  const [coverageNote, setCoverageNote] = useState("");
  const [retrievedAt, setRetrievedAt] = useState<string | null>(null);
  const [selectedPlaceId, setSelectedPlaceId] = useState<string | null>(null);
  const [details, setDetails] = useState<PlaceDetails | null>(null);
  const [detailsLoading, setDetailsLoading] = useState(false);
  const [detailsError, setDetailsError] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    async function loadCategories() {
      setLoadingCategories(true);
      setCategoryError(null);
      try {
        const response = await fetch(`${API_BASE}/places/categories`, {
          signal: controller.signal,
          headers: { Accept: "application/json" },
          cache: "no-store",
        });
        if (!response.ok) throw new Error(await readApiError(response, "Place categories could not be loaded"));
        const payload = (await response.json()) as { categories?: PlaceCategory[] };
        const nextCategories = Array.isArray(payload.categories) ? payload.categories : [];
        setCategories(nextCategories);
        if (nextCategories.length && !nextCategories.some((item) => item.id === category)) {
          setCategory(nextCategories[0].id);
        }
      } catch (cause) {
        if (cause instanceof DOMException && cause.name === "AbortError") return;
        setCategoryError(cause instanceof Error ? cause.message : "Place categories could not be loaded.");
      } finally {
        if (!controller.signal.aborted) setLoadingCategories(false);
      }
    }
    void loadCategories();
    return () => controller.abort();
    // The category is intentionally omitted: the catalogue is loaded once.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (loadingCategories || categoryError || !categories.length || !category) return;
    const controller = new AbortController();
    async function loadNearbyPlaces() {
      setLoadingPlaces(true);
      setPlacesError(null);
      setSelectedPlaceId(null);
      setDetails(null);
      setDetailsError(null);
      const params = new URLSearchParams({
        latitude: String(latitude),
        longitude: String(longitude),
        category,
        radius_m: String(radius),
        max_results: "20",
        language_code: typeof navigator !== "undefined" ? navigator.language || "en" : "en",
        rank_preference: rank,
      });
      try {
        const response = await fetch(`${API_BASE}/places/nearby?${params.toString()}`, {
          signal: controller.signal,
          headers: { Accept: "application/json" },
          cache: "no-store",
        });
        if (!response.ok) throw new Error(await readApiError(response, "Nearby places could not be loaded"));
        const payload = (await response.json()) as NearbyResponse;
        setPlaces(Array.isArray(payload.results) ? payload.results : []);
        setCoverageNote(payload.coverage_note || "");
        setRetrievedAt(payload.retrieved_at || null);
      } catch (cause) {
        if (cause instanceof DOMException && cause.name === "AbortError") return;
        setPlaces([]);
        setPlacesError(cause instanceof Error ? cause.message : "Nearby places could not be loaded.");
      } finally {
        if (!controller.signal.aborted) setLoadingPlaces(false);
      }
    }
    void loadNearbyPlaces();
    return () => controller.abort();
  }, [latitude, longitude, category, radius, rank, loadingCategories, categoryError, categories.length]);

  useEffect(() => {
    if (!selectedPlaceId) return;
    const controller = new AbortController();
    async function loadPlaceDetails(placeId: string) {
      setDetailsLoading(true);
      setDetailsError(null);
      setDetails(null);
      try {
        const language = typeof navigator !== "undefined" ? navigator.language || "en" : "en";
        const response = await fetch(`${API_BASE}/places/${encodeURIComponent(placeId)}?language_code=${encodeURIComponent(language)}`, {
          signal: controller.signal,
          headers: { Accept: "application/json" },
          cache: "no-store",
        });
        if (!response.ok) throw new Error(await readApiError(response, "Place details could not be loaded"));
        setDetails((await response.json()) as PlaceDetails);
      } catch (cause) {
        if (cause instanceof DOMException && cause.name === "AbortError") return;
        setDetailsError(cause instanceof Error ? cause.message : "Place details could not be loaded.");
      } finally {
        if (!controller.signal.aborted) setDetailsLoading(false);
      }
    }
    void loadPlaceDetails(selectedPlaceId);
    return () => controller.abort();
  }, [selectedPlaceId]);

  const selectedCategory = useMemo(() => categories.find((item) => item.id === category), [categories, category]);
  const updatedLabel = useMemo(() => {
    if (!retrievedAt) return null;
    const value = new Date(retrievedAt);
    return Number.isNaN(value.getTime()) ? "just now" : value.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
  }, [retrievedAt]);

  return (
    <section className="place-discovery" aria-labelledby="place-discovery-heading">
      <div className="place-discovery-heading">
        <div>
          <span className="eyebrow"><span className="eyebrow-dot" /> THE LOCAL LAYER</span>
          <h2 id="place-discovery-heading">A little closer to <em>{destinationName}</em>.</h2>
          <p>Find somewhere to eat, something worth seeing, or the useful things nearby.</p>
        </div>
        <span className="place-live-note">LIVE PLACE DATA<br />NOT A CURATED RANKING</span>
      </div>

      {categoryError ? (
        <p className="place-state place-state-error" role="alert">{categoryError}</p>
      ) : (
        <>
          <div className="place-controls">
            <div className="place-category-list" role="group" aria-label="Place category">
              {categories.map((item) => (
                <button
                  type="button"
                  key={item.id}
                  className={`place-category-button${category === item.id ? " is-active" : ""}`}
                  aria-pressed={category === item.id}
                  onClick={() => setCategory(item.id)}
                  disabled={loadingCategories}
                >
                  <span aria-hidden="true">{item.icon}</span>{item.label}
                </button>
              ))}
            </div>
            <div className="place-filters">
              <label>Within <select value={radius} onChange={(event) => setRadius(Number(event.target.value))}>
                <option value={1000}>1 km</option>
                <option value={3000}>3 km</option>
                <option value={5000}>5 km</option>
                <option value={10000}>10 km</option>
              </select></label>
              <label>Order <select value={rank} onChange={(event) => setRank(event.target.value as "POPULARITY" | "DISTANCE")}>
                <option value="POPULARITY">Popular</option>
                <option value="DISTANCE">Nearest</option>
              </select></label>
            </div>
          </div>

          {selectedCategory && <p className="place-category-description">{selectedCategory.description}</p>}
          {loadingPlaces && (
            <div className="place-loading" aria-live="polite"><span className="place-loading-dot" /> Looking for {selectedCategory?.label.toLowerCase() || "places"} around {destinationName}…</div>
          )}
          {placesError && <p className="place-state place-state-error" role="alert">{placesError}</p>}
          {!loadingPlaces && !placesError && places.length === 0 && (
            <div className="place-empty-state"><span>⌖</span><strong>Nothing surfaced in this search.</strong><p>Try a wider radius or another category. A quiet result does not prove there are no places nearby.</p></div>
          )}
          {!placesError && places.length > 0 && (
            <>
              <div className="place-results-meta"><span>{places.length} result{places.length === 1 ? "" : "s"} · within {radius / 1000} km</span>{updatedLabel && <span>Updated {updatedLabel}</span>}</div>
              <div className="place-results-grid">
                {places.map((place, index) => (
                  <article className={`place-result-card${selectedPlaceId === place.place_id ? " is-selected" : ""}`} key={place.place_id}>
                    <div className="place-result-topline"><span>LOCAL FIND / {String(index + 1).padStart(2, "0")}</span><span>{formatDistance(place.distance_m)}</span></div>
                    <h3>{place.display_name}</h3>
                    <p className="place-result-type">{formatType(place.primary_type)}</p>
                    <p className="place-result-address">{place.formatted_address || "Address not supplied by Google Maps."}</p>
                    <div className="place-result-actions">
                      <button
                        type="button"
                        className="place-detail-button"
                        aria-expanded={selectedPlaceId === place.place_id}
                        onClick={() => setSelectedPlaceId((current) => current === place.place_id ? null : place.place_id)}
                      >
                        {selectedPlaceId === place.place_id ? "Close details" : "A closer look"} <span aria-hidden="true">↗</span>
                      </button>
                      {place.google_maps_uri && <a href={place.google_maps_uri} target="_blank" rel="noreferrer">Google Maps ↗</a>}
                    </div>
                  </article>
                ))}
              </div>
            </>
          )}

          {selectedPlaceId && (
            <div className="place-detail-panel" aria-live="polite">
              {detailsLoading && <p className="place-state">Opening the place details…</p>}
              {detailsError && <p className="place-state place-state-error" role="alert">{detailsError}</p>}
              {details && (
                <>
                  <div className="place-detail-panel-heading">
                    <div><span className="eyebrow">PLACE NOTE / VERIFIED FIELDS</span><h3>{details.display_name}</h3><p>{details.formatted_address || "Address not supplied."}</p></div>
                    <button type="button" className="place-detail-close" onClick={() => setSelectedPlaceId(null)} aria-label="Close place details">×</button>
                  </div>
                  <div className="place-detail-facts">
                    <div><small>TYPE</small><strong>{formatType(details.primary_type)}</strong></div>
                    <div><small>RATING</small><strong>{details.rating === null ? "Not supplied" : `${details.rating.toFixed(1)} / 5${details.user_rating_count === null ? "" : ` · ${details.user_rating_count.toLocaleString()} ratings`}`}</strong></div>
                    <div><small>PRICE INDICATOR</small><strong>{formatPrice(details.price_level) || "Not supplied"}</strong></div>
                    <div><small>RIGHT NOW</small><strong className={details.opening_hours?.open_now === true ? "place-open" : details.opening_hours?.open_now === false ? "place-closed" : ""}>{details.opening_hours?.open_now === true ? "Reported open" : details.opening_hours?.open_now === false ? "Reported closed" : "Not supplied"}</strong></div>
                  </div>
                  {details.opening_hours?.weekday_descriptions.length ? (
                    <div className="place-hours"><strong>Opening hours supplied by Google</strong>{details.opening_hours.weekday_descriptions.map((line) => <p key={line}>{line}</p>)}</div>
                  ) : null}
                  <div className="place-detail-links">
                    {details.website_uri && <a href={details.website_uri} target="_blank" rel="noreferrer">Website ↗</a>}
                    {details.phone_number && <a href={`tel:${details.phone_number.replace(/[^+\d]/g, "")}`}>{details.phone_number}</a>}
                    {details.google_maps_uri && <a href={details.google_maps_uri} target="_blank" rel="noreferrer">Open in Google Maps ↗</a>}
                  </div>
                  <p className="place-detail-disclaimer">{details.coverage_note}</p>
                </>
              )}
            </div>
          )}
          {coverageNote && <p className="place-coverage-note">{coverageNote}</p>}
          <div className="place-attribution-row"><span className="destination-attribution" translate="no">Google Maps</span><span>Provider data · shown as received · not stored by Caravan</span></div>
        </>
      )}
    </section>
  );
}
