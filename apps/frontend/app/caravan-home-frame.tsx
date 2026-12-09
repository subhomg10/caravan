"use client";

import { useRouter } from "next/navigation";
import { useEffect } from "react";
import "./caravan-home-frame.css";

export function CaravanHomeFrame() {
  const router = useRouter();

  useEffect(() => {
    function navigate(event: Event) {
      const href: unknown = (event as CustomEvent).detail;
      if (typeof href !== "string" || !href.startsWith("/")) return;

      const url = new URL(href, window.location.origin);
      if (url.origin !== window.location.origin) return;

      event.preventDefault();
      router.push(`${url.pathname}${url.search}${url.hash}`);
    }

    window.addEventListener("caravan:home-navigate", navigate);
    return () => window.removeEventListener("caravan:home-navigate", navigate);
  }, [router]);

  return (
    <iframe
      className="caravan-home-frame"
      src="/caravan-home.html?embedded=1"
      title="Caravan home"
    />
  );
}
