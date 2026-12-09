"use client";

import { useEffect, useRef, useState } from "react";

type Coordinate = { lat: number; lng: number };
type GoogleMapInstance = { fitBounds: (bounds: GoogleBounds) => void };
type GoogleBounds = { extend: (point: Coordinate) => void };
type GoogleMapsNamespace = {
  Map: new (element: HTMLElement, options: Record<string, unknown>) => GoogleMapInstance;
  Polyline: new (options: Record<string, unknown>) => unknown;
  Marker: new (options: Record<string, unknown>) => unknown;
  LatLngBounds: new () => GoogleBounds;
};

const browserKeys = [...new Set((process.env.NEXT_PUBLIC_GOOGLE_MAPS_BROWSER_KEYS || process.env.NEXT_PUBLIC_GOOGLE_MAPS_BROWSER_KEY || "")
  .split(/[;,]/).map((key) => key.trim()).filter(Boolean))];

declare global {
  interface Window {
    google?: { maps?: GoogleMapsNamespace };
    gm_authFailure?: () => void;
  }
}

function decodePolyline(encoded: string): Coordinate[] {
  const points: Coordinate[] = [];
  let index = 0;
  let latitude = 0;
  let longitude = 0;

  while (index < encoded.length) {
    let result = 0;
    let shift = 0;
    let byte: number;
    do {
      if (index >= encoded.length) return points;
      byte = encoded.charCodeAt(index++) - 63;
      result |= (byte & 0x1f) << shift;
      shift += 5;
    } while (byte >= 0x20);
    latitude += (result & 1) ? ~(result >> 1) : result >> 1;

    result = 0;
    shift = 0;
    do {
      if (index >= encoded.length) return points;
      byte = encoded.charCodeAt(index++) - 63;
      result |= (byte & 0x1f) << shift;
      shift += 5;
    } while (byte >= 0x20);
    longitude += (result & 1) ? ~(result >> 1) : result >> 1;
    points.push({ lat: latitude / 100_000, lng: longitude / 100_000 });
  }

  return points;
}

export function GoogleRouteMap({ encodedPolyline }: { encodedPolyline: string }) {
  const mapElement = useRef<HTMLDivElement>(null);
  const [loadError, setLoadError] = useState<string | null>(null);

  useEffect(() => {
    if (!browserKeys.length || !encodedPolyline || !mapElement.current) return;
    const listenerController = new AbortController();
    let active = true;
    let script: HTMLScriptElement | null = null;
    let activeKeyIndex = -1;
    let completed = false;
    let pendingTimer: number | undefined;

    const handleScriptLoad = (event: Event) => {
      if (event.currentTarget !== script) return;
      const loadedKeyIndex = activeKeyIndex;
      window.clearTimeout(pendingTimer);
      pendingTimer = window.setTimeout(() => renderMap(loadedKeyIndex), 650);
    };

    const removeScript = () => {
      window.clearTimeout(pendingTimer);
      script?.removeEventListener("load", handleScriptLoad);
      script?.remove();
    };

    const renderMap = (expectedKeyIndex = activeKeyIndex) => {
      if (!active || !mapElement.current || completed || expectedKeyIndex !== activeKeyIndex) return;
      const maps = window.google?.maps;
      if (!maps) {
        tryNextKey("Google Maps loaded without its map library.");
        return;
      }
      // A day may have several routed legs. Draw each separately so a missing
      // transfer never creates a straight-line connection on the map.
      const paths = encodedPolyline.split("\n").map(decodePolyline).filter((points) =>
        points.length >= 2 && points.every(({ lat, lng }) => Math.abs(lat) <= 90 && Math.abs(lng) <= 180));
      if (!paths.length) {
        setLoadError("The route provider did not return a usable path for the map.");
        return;
      }

      try {
        const map = new maps.Map(mapElement.current, {
        center: paths[0][0],
        zoom: 12,
        mapTypeControl: false,
        streetViewControl: false,
        fullscreenControl: true,
        clickableIcons: false,
      });
      for (const path of paths) new maps.Polyline({
        path,
        map,
        geodesic: true,
        strokeColor: "#69385C",
        strokeOpacity: 0.86,
        strokeWeight: 5,
      });
      new maps.Marker({ position: paths[0][0], map, title: "First mapped point", label: "A" });
      const lastPath = paths[paths.length - 1];
      new maps.Marker({ position: lastPath[lastPath.length - 1], map, title: "Last mapped point", label: "B" });

        const bounds = new maps.LatLngBounds();
        for (const path of paths) path.forEach((point) => bounds.extend(point));
        map.fitBounds(bounds);
        completed = true;
      } catch {
        setLoadError("The interactive map could not initialize. Open the route in Google Maps for directions.");
      }
    };

    const tryNextKey = (reason?: string) => {
      if (!active || completed) return;
      activeKeyIndex += 1;
      removeScript();
      // Google installs a global namespace even when a credential is rejected.
      // Clear it between candidates so the next script can initialise cleanly.
      if (activeKeyIndex > 0 && window.google) delete window.google;
      if (activeKeyIndex >= browserKeys.length) {
        setLoadError(reason || "Google Maps could not load with the configured browser keys. Check billing and Maps JavaScript API restrictions.");
        return;
      }
      setLoadError(null);
      const currentIndex = activeKeyIndex;
      script = document.createElement("script");
      script.id = "caravan-google-maps-script";
      script.async = true;
      script.defer = true;
      script.src = `https://maps.googleapis.com/maps/api/js?key=${encodeURIComponent(browserKeys[currentIndex])}&v=weekly`;
      // Allow Google's gm_authFailure callback to fire before treating the
      // script as authenticated and constructing the map instance.
      script.addEventListener("load", handleScriptLoad, { once: true });
      script.addEventListener("error", () => {
        if (active && currentIndex === activeKeyIndex) tryNextKey();
      }, { once: true, signal: listenerController.signal });
      document.head.appendChild(script);
      pendingTimer = window.setTimeout(() => tryNextKey("Google Maps took too long to load."), 8000);
    };

    const previousAuthFailure = window.gm_authFailure;
    window.gm_authFailure = () => {
      if (active && !completed) tryNextKey("Google Maps rejected all configured browser keys. Check referrer restrictions and API permissions.");
      previousAuthFailure?.();
    };

    if (window.google?.maps) {
      renderMap();
    } else {
      tryNextKey();
    }

    return () => {
      active = false;
      listenerController.abort();
      removeScript();
      if (window.gm_authFailure) window.gm_authFailure = previousAuthFailure;
    };
  }, [encodedPolyline]);

  if (!browserKeys.length) {
    return (
      <div className="google-map-unavailable">
        <strong>The route is ready; the map key is not.</strong>
        <p>Add a separate browser key in <code>apps/frontend/.env.local</code> and restart the web app to display the route here.</p>
      </div>
    );
  }

  return (
    <div className="google-route-map-wrap">
      {loadError && <p className="tool-error" role="alert">{loadError}</p>}
      <div ref={mapElement} className="google-route-map" aria-label="Map showing the computed route" />
      <small className="tool-source">Map data © Google. Route line and endpoints are based on the Routes API response.</small>
    </div>
  );
}
