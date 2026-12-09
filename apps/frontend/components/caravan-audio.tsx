"use client";

import { createContext, useContext, useEffect, useRef, useState, useSyncExternalStore, type ReactNode } from "react";
import "./caravan-audio.css";

const TRACK_URL = "/audio/caravan-theme.mp3";
const PREFERENCE_KEY = "caravan:background-music";
const PLAYBACK_VOLUME = 0.18;
const FADE_IN_MS = 420;
const FADE_OUT_MS = 140;

type PlaybackState = "off" | "starting" | "playing" | "unavailable";
type AudioGraph = { context: AudioContext; gain: GainNode };

const CaravanAudioContext = createContext<{ state: PlaybackState; toggle: () => void } | null>(null);

function readPreference() {
  try {
    return window.localStorage.getItem(PREFERENCE_KEY) === "on";
  } catch {
    return false;
  }
}

function savePreference(enabled: boolean) {
  try {
    window.localStorage.setItem(PREFERENCE_KEY, enabled ? "on" : "off");
  } catch {
    // Playback still works when browser storage is blocked.
  }
}

function subscribeToPreference(listener: () => void) {
  window.addEventListener("storage", listener);
  return () => window.removeEventListener("storage", listener);
}

function createAudioGraph(track: HTMLAudioElement): AudioGraph {
  const context = new AudioContext();
  try {
    const gain = context.createGain();
    gain.gain.value = 0;
    gain.connect(context.destination);
    context.createMediaElementSource(track).connect(gain);
    return { context, gain };
  } catch (error) {
    void context.close().catch(() => {});
    throw error;
  }
}

function setGain(graph: AudioGraph, volume: number, fadeMs = 0) {
  const time = graph.context.currentTime;
  const gain = graph.gain.gain;
  gain.cancelScheduledValues(time);
  if (fadeMs) {
    gain.setTargetAtTime(volume, time, fadeMs / 1000 / 5);
  } else {
    gain.setValueAtTime(volume, time);
  }
}

function silence(track: HTMLAudioElement) {
  track.muted = true;
  track.pause();
}

export function CaravanAudioProvider({ children }: { children: ReactNode }) {
  const audio = useRef<HTMLAudioElement>(null);
  const graph = useRef<AudioGraph | null>(null);
  const activeRequest = useRef<symbol | null>(null);
  const pauseTimer = useRef<number | undefined>(undefined);
  const [state, setState] = useState<PlaybackState>("off");

  useEffect(() => {
    const track = audio.current;
    return () => {
      activeRequest.current = null;
      window.clearTimeout(pauseTimer.current);
      if (track) silence(track);
      if (graph.current) {
        void graph.current.context.close().catch(() => {});
        graph.current = null;
      }
    };
  }, []);

  function stopPlayback(track: HTMLAudioElement) {
    silence(track);
    void graph.current?.context.suspend().catch(() => {});
  }

  function playbackFailed(track: HTMLAudioElement) {
    if (!activeRequest.current) return;
    activeRequest.current = null;
    stopPlayback(track);
    setState("unavailable");
  }

  function toggle() {
    const track = audio.current;
    if (!track) return;
    window.clearTimeout(pauseTimer.current);

    if (activeRequest.current) {
      activeRequest.current = null;
      setState("off");
      savePreference(false);

      if (state === "playing" && graph.current) {
        setGain(graph.current, 0, FADE_OUT_MS);
        pauseTimer.current = window.setTimeout(() => stopPlayback(track), FADE_OUT_MS);
      } else {
        stopPlayback(track);
      }
      return;
    }

    const request = Symbol();
    activeRequest.current = request;
    setState("starting");

    try {
      if (!graph.current && typeof AudioContext !== "undefined") {
        graph.current = createAudioGraph(track);
      }
      const audioGraph = graph.current;
      if (audioGraph) {
        if (track.paused) setGain(audioGraph, 0);
      } else {
        track.volume = PLAYBACK_VOLUME;
      }

      if (!track.hasAttribute("src")) track.src = TRACK_URL;
      else if (track.error) track.load();
      track.muted = false;

      // Start both APIs inside the button gesture so browser activation applies to each.
      const play = track.play();
      const resume = audioGraph?.context.resume();
      void Promise.all([play, resume]).then(() => {
        if (activeRequest.current !== request) return;
        if (audioGraph) setGain(audioGraph, PLAYBACK_VOLUME, FADE_IN_MS);
        savePreference(true);
        setState("playing");
      }).catch(() => {
        if (activeRequest.current === request) playbackFailed(track);
      });
    } catch {
      playbackFailed(track);
    }
  }

  return (
    <CaravanAudioContext.Provider value={{ state, toggle }}>
      <audio
        ref={audio}
        preload="none"
        loop
        hidden
        onError={(event) => playbackFailed(event.currentTarget)}
        onPause={(event) => {
          if (state === "playing" && activeRequest.current && event.currentTarget.paused) {
            activeRequest.current = null;
            stopPlayback(event.currentTarget);
            setState("off");
          }
        }}
      />
      <CaravanMusicButton />
      {children}
    </CaravanAudioContext.Provider>
  );
}

function CaravanMusicButton() {
  const controller = useContext(CaravanAudioContext);
  const preferred = useSyncExternalStore(subscribeToPreference, readPreference, () => false);
  if (!controller) return null;

  const { state, toggle } = controller;
  const pressed = state === "starting" || state === "playing";
  const title = pressed ? "Mute background music" : preferred ? "Resume background music" : "Play background music";

  return (
    <div className="caravan-music">
      <span className="caravan-music-status" role="status">
        {state === "unavailable" ? "Music couldn’t play. Tap or press the button to retry." : ""}
      </span>
      <button
        className="caravan-music-button"
        type="button"
        aria-label="Background music"
        aria-pressed={pressed}
        title={title}
        onClick={toggle}
      >
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.65" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false">
          <path d="M3 9h4l5-4v14l-5-4H3z" />
          {pressed ? (
            <g className={state === "playing" ? "caravan-music-waves" : undefined}>
              <path d="M15.5 9a4.25 4.25 0 0 1 0 6" />
              <path d="M18.5 6.5a7.75 7.75 0 0 1 0 11" />
            </g>
          ) : (
            <path d="m16 9.5 5 5m0-5-5 5" />
          )}
        </svg>
      </button>
    </div>
  );
}
