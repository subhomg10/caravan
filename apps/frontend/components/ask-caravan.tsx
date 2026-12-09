"use client";

import { afterBrowserPaint } from "@/lib/after-browser-paint";
import { FormEvent, useEffect, useRef, useState } from "react";
import { API_BASE, AUTH_TOKEN_KEY, getApiError } from "@/lib/caravan-api";

type Message = { role: "user" | "assistant"; content: string };

type TripOption = { id: string; title: string; destination: string };

const HISTORY_KEY = "caravan_ask_history_v1";

export function AskCaravan() {
  const [messages, setMessages] = useState<Message[]>([
    { role: "assistant", content: "I'm here. Tell me where you're going, what you're unsure about, or what you'd like to make easier. I won't pretend to know live details I haven't verified." },
  ]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [trips, setTrips] = useState<TripOption[]>([]);
  const [tripId, setTripId] = useState("");
  const scrollRef = useRef<HTMLDivElement>(null);

  useEffect(() => afterBrowserPaint(() => {
    try {
      const saved = window.localStorage.getItem(HISTORY_KEY);
      if (saved) {
        const parsed = JSON.parse(saved) as Message[];
        if (Array.isArray(parsed) && parsed.length) setMessages(parsed.slice(-40));
      }
    } catch {
      window.localStorage.removeItem(HISTORY_KEY);
    }
    const token = window.localStorage.getItem(AUTH_TOKEN_KEY);
    if (!token) return;
    void fetch(`${API_BASE}/trips`, { headers: { Authorization: `Bearer ${token}` }, cache: "no-store" })
      .then((response) => response.ok ? response.json() : null)
      .then((payload) => { if (payload?.trips) setTrips(payload.trips); })
      .catch(() => undefined);
  }), []);

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: "smooth" });
  }, [messages, busy]);

  function clearConversation() {
    const initial = [{ role: "assistant", content: "A fresh page. What are we figuring out?" }] as Message[];
    setMessages(initial);
    window.localStorage.removeItem(HISTORY_KEY);
    setError(null);
  }

  async function sendMessage(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const message = input.trim();
    if (!message || busy) return;
    setBusy(true);
    setError(null);
    const next = [...messages, { role: "user", content: message } as Message];
    setMessages(next);
    setInput("");
    const token = window.localStorage.getItem(AUTH_TOKEN_KEY);
    try {
      const response = await fetch(`${API_BASE}/assistant/chat`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Accept: "application/json",
          ...(token ? { Authorization: `Bearer ${token}` } : {}),
        },
        body: JSON.stringify({ message, trip_id: tripId || null, history: next.slice(-9, -1) }),
      });
      if (!response.ok) throw new Error(await getApiError(response, "Caravan could not answer right now"));
      const payload = await response.json() as { answer: string; notice?: string };
      const completed = [...next, { role: "assistant", content: payload.answer } as Message];
      setMessages(completed);
      window.localStorage.setItem(HISTORY_KEY, JSON.stringify(completed.slice(-40)));
    } catch (cause) {
      setMessages(next);
      setError(cause instanceof Error ? cause.message : "Caravan could not answer right now.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="ask-layout page-wrap">
      <div className="ask-intro">
        <span className="eyebrow"><span className="eyebrow-dot" /> A LOCAL-MINDED SECOND OPINION</span>
        <h1>Good questions.<br /><em>Better journeys.</em></h1>
        <p>Ask about your plans, your pace, what to pack or how to make a day feel less rushed. Caravan can use a saved trip as context, but it won&apos;t make up live facts.</p>
        <label className="trip-field ask-trip-select"><span>Bring a saved trip into the conversation</span>
          <select value={tripId} onChange={(event) => setTripId(event.target.value)}>
            <option value="">No saved trip context</option>
            {trips.map((trip) => <option key={trip.id} value={trip.id}>{trip.title} · {trip.destination}</option>)}
          </select>
        </label>
        <div className="ask-trust-note"><strong>A useful distinction</strong><p>AI suggestions are not live place, route, event, weather, price or availability checks. Use the Explore and Travel Tools sections for retrieved provider data.</p></div>
      </div>
      <div className="ask-chat-card">
        <div className="ask-chat-head"><div><span className="eyebrow">CARAVAN / CONVERSATION</span><strong>Let&apos;s figure it out.</strong></div><button type="button" onClick={clearConversation}>Clear chat ↺</button></div>
        <div className="ask-message-list" ref={scrollRef} aria-live="polite">
          {messages.map((message, index) => <div key={`${index}-${message.role}`} className={`ask-message ask-message-${message.role}`}><span>{message.role === "assistant" ? "CARAVAN" : "YOU"}</span><p>{message.content}</p></div>)}
          {busy && <div className="ask-message ask-message-assistant"><span>CARAVAN</span><p className="ask-typing">Thinking it through<span> · · ·</span></p></div>}
        </div>
        {error && <p className="trip-form-error ask-error" role="alert">{error}</p>}
        <form className="ask-composer" onSubmit={sendMessage}><textarea value={input} onChange={(event) => setInput(event.target.value)} placeholder="What's on your mind?" rows={2} maxLength={4000} aria-label="Message Caravan" /><button className="button-primary" type="submit" disabled={busy || !input.trim()}>{busy ? "One moment…" : "Send"}<span aria-hidden="true">↗</span></button></form>
        <small className="ask-disclaimer">AI-generated responses can be wrong. Confirm important details with official or current sources.</small>
      </div>
    </section>
  );
}
