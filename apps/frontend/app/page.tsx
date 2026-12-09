import type { Metadata } from "next";
import { CaravanHomeFrame } from "./caravan-home-frame";

export const metadata: Metadata = {
  title: { absolute: "CARAVAN — Make Room For Somewhere New" },
};

export default function HomePage() {
  return <CaravanHomeFrame />;
}
