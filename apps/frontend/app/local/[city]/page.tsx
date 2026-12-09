import type { Metadata } from "next";
import { LocalPlaces } from "@/components/local-places";

export const metadata: Metadata = { title: "Local city guide" };

export default async function LocalCityPage({ params }: { params: Promise<{ city: string }> }) {
  const { city } = await params;
  return <LocalPlaces citySlug={city} />;
}
