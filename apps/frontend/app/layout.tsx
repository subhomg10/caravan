import type { Metadata, Viewport } from "next";
import "./globals.css";
import { SiteHeader } from "@/components/site-header";
import { SiteFooter } from "@/components/site-footer";
import { CaravanAudioProvider } from "@/components/caravan-audio";

export const metadata: Metadata = {
  title: {
    default: "Caravan — Make room for somewhere new.",
    template: "%s · Caravan",
  },
  description:
    "Find destinations, build day-by-day itineraries, map travel routes and estimate your trip budget with Caravan.",
  applicationName: "Caravan",
  icons: { icon: "/caravan-favicon.png", shortcut: "/caravan-favicon.png", apple: "/caravan-favicon.png" },
  manifest: "/manifest.webmanifest",
};

export const viewport: Viewport = {
  themeColor: "#D3BDB0",
  width: "device-width",
  initialScale: 1,
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en">
      <body>
        <CaravanAudioProvider>
          <SiteHeader />
          <main>{children}</main>
          <SiteFooter />
        </CaravanAudioProvider>
      </body>
    </html>
  );
}
