import type { Metadata } from "next";
import { TripDetailWorkspace } from "@/components/trip-detail-workspace";

export const metadata: Metadata = { title: "Trip workspace" };

export default async function TripDetailPage({ params }: { params: Promise<{ tripId: string }> }) {
  const { tripId } = await params;
  return <TripDetailWorkspace tripId={tripId} />;
}
