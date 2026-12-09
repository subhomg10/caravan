import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // Hide the Next.js development badge in the corner of the app.
  // Build and runtime errors will still be reported in the terminal/overlay.
  devIndicators: false,
  poweredByHeader: false,
  reactStrictMode: true,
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
