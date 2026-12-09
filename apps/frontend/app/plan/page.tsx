import type { Metadata } from "next";
import { SmartPlanner } from "@/components/smart-planner";

export const metadata: Metadata = { title: "Smart trip planner" };

export default function PlanPage() {
  return <SmartPlanner variant="page" />;
}
