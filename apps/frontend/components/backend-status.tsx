"use client";

import { useEffect, useState } from "react";

type Status = "checking" | "online" | "offline";

export function BackendStatus() {
  const [status, setStatus] = useState<Status>(process.env.NEXT_PUBLIC_API_BASE_URL ? "checking" : "offline");

  useEffect(() => {
    const baseUrl = process.env.NEXT_PUBLIC_API_BASE_URL;
    if (!baseUrl) return;

    const controller = new AbortController();
    const timeout = window.setTimeout(() => controller.abort(), 3500);
    fetch(`${baseUrl.replace(/\/$/, "")}/health/live`, { signal: controller.signal, cache: "no-store" })
      .then((response) => setStatus(response.ok ? "online" : "offline"))
      .catch(() => setStatus("offline"))
      .finally(() => window.clearTimeout(timeout));

    return () => {
      controller.abort();
      window.clearTimeout(timeout);
    };
  }, []);

  const label = status === "online" ? "API connected" : status === "checking" ? "Checking API" : "API offline";
  return (
    <span className={`backend-status status-${status}`} aria-live="polite">
      <i aria-hidden="true" /> {label}
    </span>
  );
}
