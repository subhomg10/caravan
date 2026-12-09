export const INTERCITY_MODES = [
  { value: "road", label: "By road", distance: "Road distance", duration: "Estimated driving time" },
  { value: "train", label: "By train", distance: "Railway distance", duration: "Estimated train journey time" },
  { value: "flight", label: "By flight", distance: "Air distance", duration: "Estimated flight duration" },
] as const;

export type IntercityMode = (typeof INTERCITY_MODES)[number]["value"];

export type IntercityJourney = {
  mode: IntercityMode;
  origin: string;
  destination: string;
  status: "computed" | "estimated" | "unavailable";
  message: string;
  distance_meters: number | null;
  duration_seconds: number | null;
  total_duration_seconds: number | null;
  origin_hub: string | null;
  destination_hub: string | null;
  check_in_seconds: number | null;
  transfer_seconds: number | null;
  google_maps_url: string | null;
  encoded_polyline: string | null;
};

export type JourneyQuote = { low: string; typical: string; high: string };

export type SavedJourney = {
  intercity_mode: IntercityMode;
  origin_place_id: string;
  destination_place_id: string;
  travel_mode: string;
  quote_currency: string;
  intercity_by_mode: Partial<Record<IntercityMode, JourneyQuote>>;
};

export function isIntercityMode(value: string | null): value is IntercityMode {
  return INTERCITY_MODES.some((mode) => mode.value === value);
}

export function journeyMode(mode: IntercityMode) {
  return INTERCITY_MODES.find((option) => option.value === mode)!;
}

export function journeyDistance(meters: number | null, estimated: boolean): string {
  if (meters === null) return "Unavailable";
  const km = meters / 1000;
  if (estimated) return `About ${Math.max(1, km >= 100 ? Math.round(km / 10) * 10 : Math.round(km))} km`;
  return meters < 1000 ? `${Math.round(meters)} m` : `${Math.round(km * 10) / 10} km`;
}

export function journeyDuration(seconds: number | null, estimated = false): string {
  if (seconds === null) return "Unavailable";
  const minutes = estimated ? Math.max(15, Math.round(seconds / 900) * 15) : Math.round(seconds / 60);
  const hours = Math.floor(minutes / 60);
  const remainder = minutes % 60;
  const label = hours ? `${hours} h${remainder ? ` ${remainder} min` : ""}` : `${minutes} min`;
  return estimated ? `About ${label}` : label;
}
