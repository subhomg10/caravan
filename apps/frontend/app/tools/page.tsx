import type { Metadata } from "next";
import { TravelTools } from "@/components/travel-tools";

export const metadata: Metadata = { title: "Travel tools" };

export default function ToolsPage() { return <TravelTools />; }
