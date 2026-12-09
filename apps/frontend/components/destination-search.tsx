"use client";

import { afterBrowserPaint } from "@/lib/after-browser-paint";
import { useEffect, useId, useRef, useState } from "react";
import type { FormEvent, KeyboardEvent } from "react";
import { useRouter } from "next/navigation";

type DestinationSuggestion = {
  place_id: string;
  text: string;
  main_text: string;
  secondary_text: string;
  types: string[];
};

type AutocompleteResponse = {
  status: "results" | "no_results";
  provider: "google_places";
  suggestions: DestinationSuggestion[];
};

type ApiError = {
  detail?: { message?: string; code?: string } | string;
};

const API_BASE = (process.env.NEXT_PUBLIC_API_BASE_URL || "http://127.0.0.1:8000/api/v1").replace(/\/$/, "");

function createSessionToken(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  const bytes = new Uint8Array(16);
  crypto.getRandomValues(bytes);
  return Array.from(bytes, (value) => value.toString(16).padStart(2, "0")).join("");
}

async function readError(response: Response): Promise<string> {
  try {
    const payload = (await response.json()) as ApiError;
    if (typeof payload.detail === "string") return payload.detail;
    if (payload.detail?.message) return payload.detail.message;
  } catch {
    // Use the stable fallback below when the API returned a non-JSON response.
  }
  return `Destination search could not be completed (HTTP ${response.status}).`;
}

export function DestinationSearch({ initialQuery = "" }: { initialQuery?: string }) {
  const [query, setQuery] = useState(initialQuery);
  const [suggestions, setSuggestions] = useState<DestinationSuggestion[]>([]);
  const [activeIndex, setActiveIndex] = useState(-1);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [searched, setSearched] = useState(false);
  const sessionToken = useRef<string | null>(null);
  const inputId = useId();
  const listId = useId();
  const router = useRouter();

  useEffect(() => afterBrowserPaint(() => {
    const cleanQuery = query.trim();
    if (cleanQuery.length < 2) {
      setSuggestions([]);
      setError(null);
      setSearched(false);
      setLoading(false);
      return;
    }

    if (!sessionToken.current) sessionToken.current = createSessionToken();
    const controller = new AbortController();
    const timer = window.setTimeout(async () => {
      setLoading(true);
      setError(null);
      setSearched(false);
      try {
        const params = new URLSearchParams({
          query: cleanQuery,
          language_code: typeof navigator !== "undefined" ? (navigator.language || "en") : "en",
          session_token: sessionToken.current || createSessionToken(),
        });
        const response = await fetch(`${API_BASE}/destinations/autocomplete?${params.toString()}`, {
          method: "GET",
          signal: controller.signal,
          headers: { Accept: "application/json" },
          cache: "no-store",
        });
        if (!response.ok) throw new Error(await readError(response));
        const payload = (await response.json()) as AutocompleteResponse;
        setSuggestions(Array.isArray(payload.suggestions) ? payload.suggestions : []);
        setActiveIndex(-1);
        setSearched(true);
      } catch (cause) {
        if (cause instanceof DOMException && cause.name === "AbortError") return;
        if (cause instanceof Error) setError(cause.message);
        else setError("Destination search is temporarily unavailable.");
        setSuggestions([]);
      } finally {
        if (!controller.signal.aborted) setLoading(false);
      }
    }, 320);

    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }), [query]);

  function chooseSuggestion(suggestion: DestinationSuggestion) {
    const params = new URLSearchParams({
      place_id: suggestion.place_id,
      language_code: typeof navigator !== "undefined" ? (navigator.language || "en") : "en",
    });
    if (sessionToken.current) params.set("session_token", sessionToken.current);
    sessionToken.current = null;
    setSuggestions([]);
    setLoading(false);
    router.push(`/explore?${params.toString()}`);
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (suggestions.length > 0) {
      const safeIndex = activeIndex >= 0 ? activeIndex : 0;
      chooseSuggestion(suggestions[safeIndex]);
      return;
    }
    if (query.trim().length < 2) setError("Enter at least two characters to search.");
    else if (!loading) setError("Choose a destination from the suggestions to resolve the right place.");
  }

  function handleKeyDown(event: KeyboardEvent<HTMLInputElement>) {
    if (event.key === "ArrowDown" && suggestions.length) {
      event.preventDefault();
      setActiveIndex((current) => (current + 1) % suggestions.length);
    } else if (event.key === "ArrowUp" && suggestions.length) {
      event.preventDefault();
      setActiveIndex((current) => (current <= 0 ? suggestions.length - 1 : current - 1));
    } else if (event.key === "Escape") {
      setSuggestions([]);
      setActiveIndex(-1);
    }
  }

  return (
    <div className="destination-search-shell">
      <form className="destination-search" onSubmit={submit} role="search" aria-busy={loading}>
        <span className="search-pin" aria-hidden="true">⌖</span>
        <label className="sr-only" htmlFor={inputId}>Where are you headed?</label>
        <input
          id={inputId}
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          onFocus={() => { if (!sessionToken.current) sessionToken.current = createSessionToken(); }}
          onKeyDown={handleKeyDown}
          placeholder="A city, a town, an address, somewhere unexpected…"
          autoComplete="off"
          role="combobox"
          aria-autocomplete="list"
          aria-expanded={suggestions.length > 0}
          aria-controls={listId}
          aria-activedescendant={activeIndex >= 0 ? `${listId}-option-${activeIndex}` : undefined}
        />
        <button type="submit" aria-label="Search destinations" disabled={loading && suggestions.length === 0}>
          {loading ? "Searching" : "Explore"} <span aria-hidden="true">↗</span>
        </button>
      </form>

      {(suggestions.length > 0 || loading || error || (searched && !suggestions.length)) && (
        <div className="destination-suggestions" id={listId} role="listbox" aria-label="Destination suggestions">
          {loading && <p className="destination-search-message">Looking across destinations…</p>}
          {!loading && suggestions.map((suggestion, index) => (
            <button
              className={`destination-suggestion${activeIndex === index ? " is-active" : ""}`}
              id={`${listId}-option-${index}`}
              key={suggestion.place_id}
              type="button"
              role="option"
              aria-selected={activeIndex === index}
              onMouseEnter={() => setActiveIndex(index)}
              onClick={() => chooseSuggestion(suggestion)}
            >
              <span className="suggestion-pin" aria-hidden="true">⌖</span>
              <span className="suggestion-copy">
                <strong>{suggestion.main_text}</strong>
                {suggestion.secondary_text && <small>{suggestion.secondary_text}</small>}
              </span>
              <span className="suggestion-arrow" aria-hidden="true">↗</span>
            </button>
          ))}
          {!loading && error && <p className="destination-search-message is-error" role="alert">{error}</p>}
          {!loading && !error && searched && suggestions.length === 0 && (
            <p className="destination-search-message">Google Maps returned no matching places for that wording. Try another spelling or add a region or country.</p>
          )}
          {suggestions.length > 0 && (
            <div className="destination-attribution" translate="no">Google Maps</div>
          )}
        </div>
      )}
    </div>
  );
}
