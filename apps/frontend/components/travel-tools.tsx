"use client";

import { FormEvent, useEffect, useState } from "react";
import { API_BASE, getApiError } from "@/lib/caravan-api";

type Conversion = { amount: string; from_currency: string; to_currency: string; rate: string; converted_amount: string; rate_date: string; disclaimer?: string };
type Forecast = { location: { name: string; country?: string }; current: { temperature_c: number; feels_like_c: number; condition: string; icon?: string; humidity: number; wind_kph: number; last_updated: string }; forecast: { date: string; max_c: number; min_c: number; chance_of_rain: number; condition: string; icon?: string }[]; freshness_note: string };
type Events = { results: { id: string; name: string; date?: string; time?: string; venue?: string; url?: string; category?: string }[]; total: number; coverage_note: string };

const fallbackCurrencies = ["INR", "USD", "EUR", "GBP", "JPY", "AUD", "CAD", "CHF", "SGD", "AED", "THB", "NPR", "LKR", "BDT"].map((currency) => ({ currency, name: currency }));
type CurrencyOption = { currency: string; name: string };

export function TravelTools() {
  const [amount, setAmount] = useState("1000");
  const [from, setFrom] = useState("INR");
  const [to, setTo] = useState("USD");
  const [currencies, setCurrencies] = useState<CurrencyOption[]>(fallbackCurrencies);
  const [currencyListNote, setCurrencyListNote] = useState("Loading supported currencies…");
  const [conversion, setConversion] = useState<Conversion | null>(null);
  const [conversionBusy, setConversionBusy] = useState(false);
  const [conversionError, setConversionError] = useState<string | null>(null);
  const [weatherQuery, setWeatherQuery] = useState("");
  const [weather, setWeather] = useState<Forecast | null>(null);
  const [weatherBusy, setWeatherBusy] = useState(false);
  const [weatherError, setWeatherError] = useState<string | null>(null);
  const [city, setCity] = useState("");
  const [events, setEvents] = useState<Events | null>(null);
  const [eventsBusy, setEventsBusy] = useState(false);
  const [eventsError, setEventsError] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    fetch(`${API_BASE}/currency/currencies`, { signal: controller.signal, cache: "no-store" })
      .then(async (response) => {
        if (!response.ok) throw new Error(await getApiError(response, "Currency list could not be loaded"));
        const payload = await response.json() as { currencies?: CurrencyOption[] };
        if (!Array.isArray(payload.currencies) || payload.currencies.length === 0) throw new Error("The provider returned no currencies.");
        const priority = ["INR", "USD", "EUR", "GBP", "JPY", "AUD", "CAD", "SGD"];
        const sorted = [...payload.currencies].sort((a, b) => {
          const ai = priority.indexOf(a.currency); const bi = priority.indexOf(b.currency);
          return (ai < 0 ? 100 : ai) - (bi < 0 ? 100 : bi) || a.currency.localeCompare(b.currency);
        });
        setCurrencies(sorted);
        setCurrencyListNote(`${sorted.length} currencies available · Frankfurter`);
      })
      .catch((cause) => {
        if (cause instanceof DOMException && cause.name === "AbortError") return;
        setCurrencyListNote("Showing common currencies. Live rates still load when the service is available.");
      });
    return () => controller.abort();
  }, []);

  async function convert(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const numericAmount = Number(amount);
    if (!Number.isFinite(numericAmount) || numericAmount <= 0) { setConversionError("Enter an amount greater than zero."); return; }
    setConversionBusy(true); setConversionError(null); setConversion(null);
    try {
      const response = await fetch(`${API_BASE}/currency/convert`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ amount: Number(amount), from_currency: from, to_currency: to }) });
      if (!response.ok) throw new Error(await getApiError(response, "Currency conversion failed"));
      setConversion(await response.json() as Conversion);
    } catch (error) { setConversionError(error instanceof Error ? error.message : "Currency conversion failed."); }
    finally { setConversionBusy(false); }
  }

  async function loadWeather(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setWeatherBusy(true); setWeatherError(null); setWeather(null);
    try {
      const response = await fetch(`${API_BASE}/travel/weather?query=${encodeURIComponent(weatherQuery)}&days=5`);
      if (!response.ok) throw new Error(await getApiError(response, "Weather could not be loaded"));
      setWeather(await response.json() as Forecast);
    } catch (error) { setWeatherError(error instanceof Error ? error.message : "Weather could not be loaded."); }
    finally { setWeatherBusy(false); }
  }

  async function loadEvents(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setEventsBusy(true); setEventsError(null); setEvents(null);
    try {
      const response = await fetch(`${API_BASE}/travel/events?city=${encodeURIComponent(city)}&size=20`);
      if (!response.ok) throw new Error(await getApiError(response, "Events could not be loaded"));
      setEvents(await response.json() as Events);
    } catch (error) { setEventsError(error instanceof Error ? error.message : "Events could not be loaded."); }
    finally { setEventsBusy(false); }
  }

  return (
    <section className="tools-workspace page-wrap">
      <div className="tools-heading"><span className="eyebrow"><span className="eyebrow-dot" /> THE PRACTICAL LITTLE THINGS</span><h1>A few less things<br /><em>to figure out.</em></h1><p>Reference rates, current forecasts and event listings where the provider has coverage. Each result carries its source; an unavailable feed stays unavailable rather than showing made-up data.</p></div>
      <div className="tools-grid">
        <article className="tool-panel tool-currency"><div className="tool-panel-kicker">01 / MONEY</div><h2>Make the numbers<br /><em>make sense.</em></h2><p>Convert using the latest reference rates published by Frankfurter. Start with INR, or choose any supported currency.</p>
          <form className="tool-form" onSubmit={convert}>
            <label className="trip-field"><span>Amount to convert</span><input type="number" min="0.0001" step="any" inputMode="decimal" value={amount} onChange={(event) => setAmount(event.target.value)} required /></label>
            <div className="tool-currency-row">
              <label className="trip-field"><span>From currency</span><select value={from} onChange={(event) => setFrom(event.target.value)}>{currencies.map((currency) => <option key={currency.currency} value={currency.currency}>{currency.currency} — {currency.name}</option>)}</select></label>
              <button className="tool-swap" type="button" aria-label="Swap currencies" title="Swap currencies" onClick={() => { setFrom(to); setTo(from); setConversion(null); }}>⇄</button>
              <label className="trip-field"><span>To currency</span><select value={to} onChange={(event) => setTo(event.target.value)}>{currencies.map((currency) => <option key={currency.currency} value={currency.currency}>{currency.currency} — {currency.name}</option>)}</select></label>
            </div>
            <button className="button-primary" type="submit" disabled={conversionBusy}>{conversionBusy ? "Getting the rate…" : "Convert currency"}<span>↗</span></button>
            <small className="currency-catalogue-note">{currencyListNote}</small>
          </form>
          {conversionError && <p className="tool-error" role="alert">{conversionError}</p>}
          {conversion && <div className="conversion-result" aria-live="polite"><small>REFERENCE RESULT · {conversion.rate_date}</small><strong>{conversion.converted_amount} <span>{conversion.to_currency}</span></strong><div className="conversion-breakdown"><span>{Number(conversion.amount).toLocaleString()} {conversion.from_currency}</span><b>×</b><span>{Number(conversion.rate).toLocaleString(undefined, { maximumFractionDigits: 6 })}</span><b>=</b><span>{conversion.converted_amount} {conversion.to_currency}</span></div><p>{conversion.disclaimer || "Reference exchange rate only; your provider may apply a different rate or fee."}</p></div>}
        </article>
        <article className="tool-panel tool-weather"><div className="tool-panel-kicker">02 / WEATHER</div><h2>Know what the<br /><em>sky is saying.</em></h2><p>WeatherAPI forecasts, up to the provider&apos;s available forecast window.</p>
          <form className="tool-form" onSubmit={loadWeather}><label className="trip-field"><span>Destination or place</span><input value={weatherQuery} onChange={(event) => setWeatherQuery(event.target.value)} required minLength={2} placeholder="Siliguri, India" /></label><button className="button-primary" type="submit" disabled={weatherBusy}>{weatherBusy ? "Checking…" : "Check forecast"}<span>↗</span></button></form>
          {weatherError && <p className="tool-error" role="alert">{weatherError}</p>}{weather && <div className="weather-result"><div className="weather-current"><span>{weather.location.name}{weather.location.country ? `, ${weather.location.country}` : ""}</span><strong>{weather.current.temperature_c}°C</strong><b>{weather.current.condition}</b><small>Feels like {weather.current.feels_like_c}°C · Humidity {weather.current.humidity}% · Wind {weather.current.wind_kph} km/h</small></div><div className="weather-days">{weather.forecast.map((day) => <div key={day.date}><span>{new Date(`${day.date}T00:00:00`).toLocaleDateString(undefined, { weekday: "short", day: "numeric" })}</span><strong>{Math.round(day.max_c)}° / {Math.round(day.min_c)}°</strong><small>{day.chance_of_rain}% rain</small></div>)}</div><small className="tool-source">Updated {weather.current.last_updated}. {weather.freshness_note}</small></div>}
        </article>
        <article className="tool-panel tool-events"><div className="tool-panel-kicker">03 / WHAT&apos;S ON</div><h2>Something&apos;s<br /><em>happening.</em></h2><p>Ticketmaster Discovery event listings. Coverage varies by market.</p>
          <form className="tool-form" onSubmit={loadEvents}><label className="trip-field"><span>City</span><input value={city} onChange={(event) => setCity(event.target.value)} required minLength={2} placeholder="London" /></label><button className="button-primary" type="submit" disabled={eventsBusy}>{eventsBusy ? "Looking…" : "Find events"}<span>↗</span></button></form>
          {eventsError && <p className="tool-error" role="alert">{eventsError}</p>}{events && <div className="event-results"><small>{events.total} provider result(s)</small>{events.results.map((item) => <a key={item.id} href={item.url} target="_blank" rel="noreferrer"><span>{item.date || "Date not supplied"}{item.time ? ` · ${item.time}` : ""}</span><strong>{item.name}</strong><small>{item.venue || item.category || "Venue not supplied"} ↗</small></a>)}{!events.results.length && <p>No listings were returned for this search. {events.coverage_note}</p>}</div>}
        </article>
      </div>
      <p className="tools-footnote">Rates are indicative reference rates, not a quote from a bank or card issuer. Weather and events depend on provider coverage, quotas and data freshness.</p>
    </section>
  );
}
