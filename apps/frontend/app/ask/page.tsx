import type { Metadata } from "next";
import { AskCaravan } from "@/components/ask-caravan";

export const metadata: Metadata = { title: "Ask Caravan" };

export default function AskPage() { return <AskCaravan />; }
