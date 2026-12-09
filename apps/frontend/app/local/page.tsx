import type { Metadata } from "next";
import { LocalPlaces } from "@/components/local-places";

export const metadata: Metadata = { title: "Local places" };

export default function LocalPage() {
  return <LocalPlaces />;
}
