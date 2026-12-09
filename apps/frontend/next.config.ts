import type { NextConfig } from "next";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

const privateGoogleNames = [
  "GOOGLE_MAPS_SERVER_KEY", "GOOGLE_MAPS_SERVER_KEYS", "GOOGLE_MAPS_ROUTES_KEY", "GOOGLE_MAPS_ROUTES_KEYS",
] as const;
const splitKeys = (value = "") => value.split(/[;,]/).map((item) => item.trim()).filter(Boolean);
const privateGoogleKeys = new Set(privateGoogleNames.flatMap((name) => splitKeys(process.env[name])));
try {
  const backendEnvironment = readFileSync(resolve(process.cwd(), "../../.env"), "utf8");
  for (const line of backendEnvironment.split(/\r?\n/)) {
    const match = line.match(/^\s*(?:export\s+)?(GOOGLE_MAPS_(?:SERVER|ROUTES)_KEYS?)\s*=\s*([^#]+)/);
    if (match) splitKeys(match[2].trim().replace(/^["']|["']$/g, "")).forEach((key) => privateGoogleKeys.add(key));
  }
} catch (error) {
  if ((error as NodeJS.ErrnoException).code !== "ENOENT") throw error;
}
const requestedBrowserKeys = splitKeys(process.env.NEXT_PUBLIC_GOOGLE_MAPS_BROWSER_KEYS || process.env.NEXT_PUBLIC_GOOGLE_MAPS_BROWSER_KEY);
const browserKeys = requestedBrowserKeys.filter((key) => !privateGoogleKeys.has(key));
if (browserKeys.length !== requestedBrowserKeys.length) {
  console.warn("Caravan excluded a Google Maps browser key that also appears in server configuration.");
}

const nextConfig: NextConfig = {
  // Hide the Next.js development badge in the corner of the app.
  // Build and runtime errors will still be reported in the terminal/overlay.
  devIndicators: false,
  poweredByHeader: false,
  reactStrictMode: true,
  env: {
    NEXT_PUBLIC_GOOGLE_MAPS_BROWSER_KEY: "",
    NEXT_PUBLIC_GOOGLE_MAPS_BROWSER_KEYS: browserKeys.join(","),
  },
  async redirects() {
    return [{
      source: "/caravan-home.html",
      missing: [{ type: "query", key: "embedded" }],
      destination: "/",
      permanent: false,
    }];
  },
};

export default nextConfig;
