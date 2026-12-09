import type { Metadata } from "next";
import { TripWorkspace } from "@/components/trip-workspace";

export const metadata: Metadata = { title: "My trips" };

export default function TripsPage() {
  return <TripWorkspace mode="list" />;
}
