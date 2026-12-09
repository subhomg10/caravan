import { journeyDistance, journeyDuration, journeyMode, type IntercityJourney } from "@/lib/intercity-journey";

export type PdfTrip = {
  destination: { name: string; address: string | null };
  trip: { origin: string; start_date: string; end_date: string; days: number; traveller_count: number; pace: string; interests: string[]; travel_mode: string; budget_target: string | null };
  arrival_route: IntercityJourney;
  days: {
    day_number: number;
    date: string;
    title: string;
    summary: string;
    stops: {
      display_name: string;
      formatted_address: string | null;
      start_time: string;
      duration_minutes: number;
      category: string;
      description: string;
      google_maps_uri: string | null;
      route_to_next: { distance_meters: number | null; duration_seconds: number | null; mode: string } | null;
    }[];
  }[];
  budget_estimate: {
    currency: string;
    traveller_count: number;
    per_person: { low: number; typical: number; high: number } | null;
    group: { low: number; typical: number; high: number } | null;
    known_group: { low: number; typical: number; high: number };
    breakdown: { category: string; group: { low: number; typical: number; high: number } | null }[];
    unresolved: string[];
    emergency_reserve: number;
    planned_spend_limit: number;
    discretionary_balance: number | null;
    assumptions: string[];
    estimate_note: string;
  };
  notice: string;
  generated_at: string;
  model_version: string | null;
};

const PAGE_WIDTH = 595;
const PAGE_HEIGHT = 842;
const LEFT = 48;
const RIGHT = 547;

function ascii(value: unknown): string {
  return String(value ?? "")
    .replace(/₹/g, "INR ")
    .replace(/[–—]/g, "-")
    .replace(/[’‘]/g, "'")
    .replace(/[“”]/g, '"')
    .normalize("NFKD")
    .replace(/[\u0300-\u036f]/g, "")
    .replace(/[^\x20-\x7E]/g, "")
    .replace(/\s+/g, " ")
    .trim();
}

function pdfEscape(value: string): string {
  return value.replace(/\\/g, "\\\\").replace(/\(/g, "\\(").replace(/\)/g, "\\)");
}

function wrap(value: string, limit: number): string[] {
  const clean = ascii(value);
  if (!clean) return [""];
  const words = clean.split(" ");
  const lines: string[] = [];
  let current = "";
  for (const word of words) {
    const candidate = current ? `${current} ${word}` : word;
    if (candidate.length > limit && current) {
      lines.push(current);
      current = word;
    } else current = candidate;
  }
  if (current) lines.push(current);
  return lines;
}

function formatDate(value: string): string {
  const date = new Date(`${value}T00:00:00`);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleDateString("en-IN", { day: "numeric", month: "long", year: "numeric" });
}

function formatMoney(value: number, currency: string): string {
  try {
    return new Intl.NumberFormat("en-IN", { style: "currency", currency, minimumFractionDigits: 0, maximumFractionDigits: 2 }).format(value);
  } catch {
    return `${currency} ${Math.round(value).toLocaleString("en-IN")}`;
  }
}

function distance(value: number | null): string {
  if (value === null || !Number.isFinite(value)) return "Not available";
  return value >= 1000 ? `${(value / 1000).toFixed(1)} km` : `${Math.round(value)} m`;
}

function duration(value: number | null): string {
  if (value === null || !Number.isFinite(value)) return "Not available";
  const mins = Math.round(value / 60);
  return mins >= 60 ? `${Math.floor(mins / 60)} hr ${mins % 60} min` : `${mins} min`;
}

export function downloadTripPdf(trip: PdfTrip): void {
  const pages: string[] = [];
  let commands: string[] = [];
  let y = 0;
  let pageCount = 0;

  const textCommand = (value: string, x: number, baseline: number, size: number, bold = false, color = "0.08 0.08 0.07") => {
    commands.push(`BT /${bold ? "F2" : "F1"} ${size} Tf ${color} rg 1 0 0 1 ${x} ${baseline} Tm (${pdfEscape(value)}) Tj ET`);
  };

  const startPage = () => {
    commands = [];
    pageCount += 1;
    commands.push("0.96 0.95 0.92 rg 0 0 595 842 re f");
    commands.push("0.08 0.08 0.07 rg 0 790 595 52 re f");
    textCommand("CARAVAN  /  YOUR TRIP DOSSIER", LEFT, 810, 9, true, "0.96 0.95 0.92");
    textCommand("A THOUGHTFUL WAY THROUGH", RIGHT - 145, 810, 7, false, "0.78 0.77 0.73");
    y = 758;
  };

  const finishPage = () => {
    commands.push("0.78 0.77 0.73 RG 48 42 m 547 42 l S");
    textCommand("CARAVAN  /  PLAN LESS BLINDLY. GO MORE FREELY.", LEFT, 26, 7, false, "0.42 0.41 0.38");
    textCommand(`PAGE ${pageCount}`, RIGHT - 35, 26, 7, true, "0.42 0.41 0.38");
    pages.push(commands.join("\n"));
  };

  const ensure = (height: number) => {
    if (y - height < 52) {
      finishPage();
      startPage();
    }
  };

  const line = (value: string, size = 10, bold = false, color = "0.16 0.16 0.15", indent = 0, gap = 5) => {
    const limit = size >= 18 ? 48 : size >= 13 ? 68 : 92;
    for (const part of wrap(value, limit)) {
      ensure(size + gap + 2);
      textCommand(part, LEFT + indent, y, size, bold, color);
      y -= size + gap;
    }
  };

  const section = (title: string) => {
    ensure(38);
    y -= 8;
    commands.push("0.78 0.29 0.19 RG 48 " + (y - 3) + " m 82 " + (y - 3) + " l 2.2 w S");
    y -= 15;
    line(title.toUpperCase(), 9, true, "0.49 0.28 0.21", 0, 8);
  };

  startPage();
  line(trip.destination.name, 29, true, "0.08 0.08 0.07", 0, 2);
  line("Your journey, thoughtfully put together.", 13, false, "0.42 0.41 0.38", 0, 16);
  line(`${formatDate(trip.trip.start_date)} - ${formatDate(trip.trip.end_date)}   /   ${trip.trip.traveller_count} ${trip.trip.traveller_count === 1 ? "traveller" : "travellers"}`, 9, true, "0.49 0.28 0.21", 0, 14);
  commands.push("0.85 0.82 0.77 RG 48 " + (y + 3) + " m 547 " + (y + 3) + " l S");
  y -= 14;

  section("The trip at a glance");
  line(`Starting point: ${trip.trip.origin}`);
  line(`Destination: ${trip.destination.name}${trip.destination.address ? ` - ${trip.destination.address}` : ""}`);
  line(`Travel style: ${ascii(trip.trip.pace)} pace / ${ascii(trip.trip.travel_mode)} / ${trip.trip.days} days`);
  line(`Interests: ${trip.trip.interests.join(", ") || "Not specified"}`);

  section("Journey overview");
  const journey = trip.arrival_route;
  const mode = journeyMode(journey.mode);
  const estimated = journey.status === "estimated";
  line(`${journey.origin} to ${journey.destination} / ${mode.label}`);
  line(`${mode.distance}: ${journeyDistance(journey.distance_meters, estimated)} / ${mode.duration}: ${journeyDuration(journey.duration_seconds, estimated)}`);
  if (journey.origin_hub && journey.destination_hub) line(`${journey.origin_hub} to ${journey.destination_hub}`);
  if (journey.mode === "flight" && journey.total_duration_seconds !== null) {
    line(`Check-in buffer ${journeyDuration(journey.check_in_seconds)} / Airport transfers ${journeyDuration(journey.transfer_seconds)}`);
    line(`Estimated total journey time: ${journeyDuration(journey.total_duration_seconds, true)}`);
  }
  line(journey.message, 9, false, "0.42 0.41 0.38");
  if (journey.google_maps_url) line(`Google Maps: ${journey.google_maps_url}`, 8, false, "0.25 0.34 0.42");

  section("Your day-by-day itinerary");
  for (const day of trip.days) {
    line(`DAY ${String(day.day_number).padStart(2, "0")}  /  ${day.title}  /  ${formatDate(day.date)}`, 13, true, "0.08 0.08 0.07", 0, 5);
    if (day.summary) line(day.summary, 9, false, "0.42 0.41 0.38", 0, 7);
    for (const stop of day.stops) {
      line(`${stop.start_time}  -  ${stop.display_name}`, 10, true, "0.08 0.08 0.07", 10, 3);
      line(`${ascii(stop.category).replace(/_/g, " ")}  /  ${stop.duration_minutes} min${stop.formatted_address ? `  /  ${stop.formatted_address}` : ""}`, 8, false, "0.42 0.41 0.38", 10, 4);
      if (stop.description) line(stop.description, 9, false, "0.20 0.20 0.19", 10, 4);
      if (stop.google_maps_uri) line(`Place on Google Maps: ${stop.google_maps_uri}`, 7, false, "0.25 0.34 0.42", 10, 4);
      if (stop.route_to_next) line(`Next leg: ${distance(stop.route_to_next.distance_meters)} / ${duration(stop.route_to_next.duration_seconds)} by ${stop.route_to_next.mode}`, 8, false, "0.42 0.41 0.38", 10, 7);
      y -= 3;
    }
    y -= 6;
  }

  section("Budget estimate");
  const budget = trip.budget_estimate;
  const money = (amount: number) => formatMoney(amount, budget.currency);
  line(`${budget.group ? "Estimated group range" : "Provisional plan, known subtotal"}: ${money(budget.known_group.low)} - ${money(budget.known_group.high)}`, 13, true, "0.08 0.08 0.07");
  if (budget.group && budget.per_person) {
    line(`Typical group spend: ${money(budget.group.typical)} / Typical per person: ${money(budget.per_person.typical)}`, 9, false, "0.42 0.41 0.38");
  } else {
    line(`Costs to verify: ${budget.unresolved.join(", ")}`, 9, false, "0.42 0.41 0.38");
  }
  line(`Protected reserve: ${money(budget.emergency_reserve)} / Spending limit: ${money(budget.planned_spend_limit)}`, 9, false, "0.42 0.41 0.38");
  if (budget.discretionary_balance !== null) {
    line(`Remaining after upper estimates: ${money(budget.discretionary_balance)}`, 9, false, "0.42 0.41 0.38");
  }
  for (const item of budget.breakdown) {
    const range = item.group ? `${money(item.group.low)} - ${money(item.group.high)} (typical ${money(item.group.typical)})` : "Cost unresolved";
    line(`${item.category}: ${range}`, 9, false, "0.20 0.20 0.19", 8, 5);
  }
  if (budget.assumptions.length) {
    section("Assumptions to keep in mind");
    for (const assumption of budget.assumptions) line(`- ${assumption}`, 9, false, "0.42 0.41 0.38", 4, 5);
  }
  if (budget.estimate_note) {
    section("A note on the numbers");
    line(budget.estimate_note, 9, false, "0.42 0.41 0.38");
  }
  if (trip.notice) {
    section("Planning note");
    line(trip.notice, 9, false, "0.42 0.41 0.38");
  }
  y -= 5;
  line(`Prepared by Caravan on ${new Date(trip.generated_at).toLocaleString("en-IN")}.`, 7, false, "0.51 0.50 0.47");
  line("Place suggestions, route availability and estimated costs can change. Recheck current opening hours, ticket prices and travel conditions before departure.", 7, false, "0.51 0.50 0.47");
  finishPage();

  const objects: string[] = [];
  const addObject = (body: string) => { objects.push(body); return objects.length; };
  const catalogId = addObject("");
  const pagesId = addObject("");
  const fontRegularId = addObject("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>");
  const fontBoldId = addObject("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>");
  const pageIds: number[] = [];

  for (const pageContent of pages) {
    const contentId = addObject(`<< /Length ${pageContent.length} >>\nstream\n${pageContent}\nendstream`);
    const pageId = addObject(`<< /Type /Page /Parent ${pagesId} 0 R /MediaBox [0 0 ${PAGE_WIDTH} ${PAGE_HEIGHT}] /Resources << /Font << /F1 ${fontRegularId} 0 R /F2 ${fontBoldId} 0 R >> >> /Contents ${contentId} 0 R >>`);
    pageIds.push(pageId);
  }
  objects[catalogId - 1] = `<< /Type /Catalog /Pages ${pagesId} 0 R >>`;
  objects[pagesId - 1] = `<< /Type /Pages /Kids [${pageIds.map((id) => `${id} 0 R`).join(" ")}] /Count ${pageIds.length} >>`;

  let pdf = "%PDF-1.4\n%CARAVAN\n";
  const offsets = [0];
  objects.forEach((object, index) => {
    offsets.push(pdf.length);
    pdf += `${index + 1} 0 obj\n${object}\nendobj\n`;
  });
  const xrefOffset = pdf.length;
  pdf += `xref\n0 ${objects.length + 1}\n0000000000 65535 f \n`;
  for (let index = 1; index < offsets.length; index += 1) pdf += `${String(offsets[index]).padStart(10, "0")} 00000 n \n`;
  pdf += `trailer\n<< /Size ${objects.length + 1} /Root ${catalogId} 0 R >>\nstartxref\n${xrefOffset}\n%%EOF`;

  const blob = new Blob([pdf], { type: "application/pdf" });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  const safeName = ascii(trip.destination.name).toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") || "trip";
  anchor.href = url;
  anchor.download = `Caravan-${safeName}-trip-plan.pdf`;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}
