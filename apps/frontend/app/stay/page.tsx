import type { Metadata } from "next";
import { LodgingFooding } from "@/components/lodging-fooding";

export const metadata: Metadata = { title: "Lodging & Fooding" };

export default function StayPage() { return <LodgingFooding />; }
