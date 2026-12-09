const assert = require("node:assert/strict");
const path = require("node:path");
const fs = require("node:fs");
const { spawn, spawnSync } = require("node:child_process");
const { chromium } = require(process.env.CARAVAN_PLAYWRIGHT_MODULE || "playwright-core");

const root = path.resolve(__dirname, "..");
const frontend = path.join(root, "apps/frontend");
const backend = path.join(root, "apps/backend");
const auditDirectory = path.join(root, ".caravan-local", "audit");
fs.mkdirSync(auditDirectory, { recursive: true });
const localPython = path.join(backend, ".venv", process.platform === "win32" ? "Scripts/python.exe" : "bin/python");
const python = process.env.CARAVAN_TEST_PYTHON || (fs.existsSync(localPython) ? localPython : "python");
const base = "http://127.0.0.1:4087";
const api = "http://127.0.0.1:8087/api/v1";
const auditEnv = {
  ...process.env, PYTHONPATH: [backend, process.env.PYTHONPATH].filter(Boolean).join(path.delimiter),
  CORS_ORIGINS: base, DATABASE_URL: "sqlite:///" + path.join(auditDirectory, "browser.sqlite3").replaceAll("\\", "/"), GEMINI_API_KEY: "fixture-gemini",
  GOOGLE_MAPS_SERVER_KEY: "fixture-places", NEXT_TELEMETRY_DISABLED: "1",
};
const children = [];
const results = [];
let browser;

function service(command, args, cwd, env) {
  const child = spawn(command, args, { cwd, env, windowsHide: true, stdio: ["ignore", "ignore", "inherit"] });
  children.push(child);
  return child;
}

async function ready(url) {
  for (let attempt = 0; attempt < 60; attempt++) {
    try { if ((await fetch(url)).ok) return; } catch {}
    await new Promise((resolve) => setTimeout(resolve, 250));
  }
  throw new Error("Service was unavailable at " + url);
}

async function visitContext(width = 1366) {
  const context = await browser.newContext({ viewport: { width, height: 900 }, acceptDownloads: true });
  await context.route("**/*", (route) => {
    const host = new URL(route.request().url()).hostname;
    if (host === "127.0.0.1") return route.continue();
    if (host === "maps.googleapis.com") {
      return route.fulfill({ contentType: "application/javascript", body: `
        window.google={maps:{
          Map: class { constructor(element) { element.dataset.auditMap = "ready"; } fitBounds() {} },
          Polyline: class { constructor(options) { window.auditPath = options.path; } },
          Marker: class { constructor(options) { (window.auditMarkers ??= []).push(options.label); } },
          LatLngBounds: class { extend() {} }
        }};
      ` });
    }
    return route.abort();
  });
  return context;
}

async function test(name, fn) {
  const context = await visitContext();
  const page = await context.newPage();
  page.setDefaultTimeout(9000);
  const runtime = [];
  page.on("pageerror", (error) => runtime.push(error.message));
  try {
    await fn(page, context);
    assert.deepEqual(runtime, [], "Unhandled page errors");
    results.push({ name, status: "pass" });
    console.log("PASS " + name);
  } catch (error) {
    const detail = String(error).split("\n").slice(0, 4).join(" ");
    results.push({ name, status: "fail", detail });
    console.log("FAIL " + name + " " + detail);
  } finally {
    await context.close();
  }
}

async function choose(page, label, name) {
  const input = page.getByRole("combobox", { name: label });
  await input.fill("");
  await input.fill(name);
  await page.getByRole("option", { name: new RegExp(name) }).click();
}

async function setupPlan(page, origin, destination, mode, budget, cap, quote) {
  await page.goto(base + "/plan");
  await choose(page, "Starting from", origin);
  await choose(page, "Where to?", destination);
  const travel = page.getByRole("combobox", { name: "Travelling by" });
  await travel.selectOption(mode);
  await page.getByRole("combobox", { name: "Getting around" }).selectOption("walk");
  await page.getByLabel("Leaving").fill("2027-02-10");
  await page.getByLabel("Returning").fill("2027-02-11");
  await page.getByText("Minimum required budget: ₹" + cap.toLocaleString("en-IN"), { exact: true }).waitFor();
  await page.locator("#smart-budget").fill(String(budget));
  const details = page.locator("details").filter({ hasText: "Cost estimates and existing bookings" });
  await details.locator("summary").click();
  await page.getByLabel(`Round-trip ${mode} cost`).fill(String(quote));
  await page.getByLabel("Accommodation per room per night").fill("0");
  await page.getByLabel("All meals per person per day").fill("100");
  await page.getByLabel("All local transport for the group per day").fill("0");
  await page.getByLabel("Other costs for the group").fill("0");
}

async function checkPlan(page, origin, destination, mode, budget, cap, quote) {
  await setupPlan(page, origin, destination, mode, budget, cap, quote);
  const responsePromise = page.waitForResponse((response) => response.url().endsWith("/planner/generate"));
  await page.getByRole("button", { name: "Build my trip plan" }).click();
  const response = await responsePromise;
  const payload = await response.json();
  assert.equal(response.status(), 200, JSON.stringify(payload));
  assert.equal(payload.trip.travel_mode, "walk");
  assert.equal(payload.trip.intercity_mode, mode);
  assert.equal(payload.budget_estimate.emergency_reserve, budget / 10);
  assert.equal(payload.budget_estimate.group.high, quote + 400);
  assert.ok(payload.budget_estimate.discretionary_balance >= 0);
  assert.equal(payload.days[0].stops[1].start_time, "11:15");
  const panel = page.locator(".smart-arrival-panel");
  await panel.getByText({ road: "Road distance", train: "Railway distance", flight: "Air distance" }[mode]).waitFor();
  if (mode !== "road") assert.equal(await panel.getByText("Estimated driving time").count(), 0);
  await page.getByText("Within entered budget", { exact: true }).waitFor();
  if (mode === "road") {
    await page.getByRole("button", { name: "Show day map" }).first().click();
    await page.locator("[data-audit-map=ready]").waitFor();
    await page.getByRole("button", { name: "Hide day map" }).click();
    assert.equal(await page.locator("[data-audit-map=ready]").count(), 0);
  }
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "Download trip PDF" }).click();
  assert.match((await download).suggestedFilename(), /\.pdf$/);
}

async function main() {
  const migration = spawnSync(python, ["-m", "alembic", "upgrade", "head"], { cwd: backend, env: auditEnv, windowsHide: true, encoding: "utf8" });
  assert.equal(migration.status, 0, migration.stderr);
  service(python, [path.join(__dirname, "browser-fixtures.py")], backend, auditEnv);
  service(process.execPath, ["node_modules/next/dist/bin/next", "start", "-p", "4087", "-H", "127.0.0.1"], frontend, auditEnv);
  await Promise.all([ready(api + "/health/live"), ready(base)]);
  browser = await chromium.launch({
    channel: "chrome",
    headless: true, args: ["--disable-background-networking"],
  });
  for (const args of [
    ["Siliguri", "Kolkata", "road", 5000, 5000, 3000],
    ["Siliguri", "Darjeeling", "train", 5000, 5000, 2500],
    ["Kolkata", "Delhi", "train", 20000, 20000, 8400],
    ["Mumbai", "Bengaluru", "flight", 20000, 20000, 12500],
    ["Mumbai", "Paris", "flight", 100000, 100000, 66000],
    ["Siliguri", "Kalimpong", "road", 5000, 5000, 1000],
  ]) {
    await test(`${args[0]} to ${args[1]} by ${args[2]}`, (page) => checkPlan(page, ...args));
  }

  await test("Siliguri to Vietnam shows an estimated flight and a budget without quotes", async (page) => {
    await page.goto(base + "/plan");
    await choose(page, "Starting from", "Siliguri");
    await choose(page, "Where to?", "Vietnam");
    await page.getByRole("combobox", { name: "Travelling by" }).selectOption("flight");
    await page.getByRole("combobox", { name: "Getting around" }).selectOption("walk");
    await page.getByLabel("Leaving").fill("2027-02-10");
    await page.getByLabel("Returning").fill("2027-02-11");
    await page.locator("#smart-budget").fill("600000");
    await page.getByText("Minimum required budget: ₹1,00,000", { exact: true }).waitFor();
    const pending = page.waitForResponse((response) => response.url().endsWith("/planner/generate"));
    await page.getByRole("button", { name: "Build my trip plan" }).click();
    const response = await pending;
    const plan = await response.json();
    assert.equal(response.status(), 200, JSON.stringify(plan));
    assert.equal(plan.arrival_route.status, "estimated");
    assert.ok(plan.arrival_route.distance_meters > 0);
    assert.ok(plan.arrival_route.duration_seconds > 0);
    assert.ok(plan.days.every((day) => day.stops.every((stop) => stop.place_id.startsWith("Hanoi-"))));
    assert.ok(plan.budget_estimate.group.high > 0 && plan.budget_estimate.group.high <= 540000);
    assert.equal(plan.budget_estimate.emergency_reserve, 60000);
    assert.deepEqual(plan.budget_estimate.unresolved, []);
    await page.getByText("Within budget at estimated costs", { exact: true }).waitFor();
    const journey = page.locator(".smart-arrival-panel");
    await journey.getByText("Air distance", { exact: true }).waitFor();
    assert.equal(await journey.getByText("Unavailable", { exact: true }).count(), 0);
  });

  await test("Three minimum boundaries and an infeasible flight", async (page) => {
    for (const [from, to, cap] of [["Siliguri", "Kolkata", 5000], ["Siliguri", "Mumbai", 20000], ["Kolkata", "Tokyo", 100000]]) {
      await setupPlan(page, from, to, "flight", cap - 1, cap, cap + 1000);
      const build = page.getByRole("button", { name: "Build my trip plan" });
      assert.equal(await build.isEnabled(), false);
      await page.locator("#smart-budget").fill(String(cap));
      const pending = page.waitForResponse((response) => response.url().endsWith("/planner/generate"));
      await build.click();
      const response = await pending;
      assert.equal(response.status(), 422);
      assert.equal((await response.json()).detail.code, "budget_infeasible");
      await page.getByRole("alert").filter({ hasText: "spending limit" }).waitFor();
      assert.equal(await page.locator("#smart-budget").inputValue(), String(cap));
      assert.equal(await page.getByRole("combobox", { name: "Travelling by" }).inputValue(), "flight");
    }
  });

  await test("13 arbitrary destinations and stale search cancellation", async (page) => {
    await page.goto(base + "/plan");
    const field = page.getByRole("combobox", { name: "Starting from" });
    for (const city of ["Siliguri", "Kolkata", "Darjeeling", "Gangtok", "Dehradun", "Delhi", "Mumbai", "Bengaluru", "Varanasi", "Kalimpong", "Tokyo", "Paris", "London"]) {
      await choose(page, "Starting from", city);
    }
    await field.fill("zzzzzz");
    await page.getByText(/No matching places|No matching destinations|No results|No places/).first().waitFor({ timeout: 8000 });
    await field.fill("Slow");
    await page.waitForRequest((request) => request.url().includes("query=Slow"));
    await field.fill("Paris");
    await page.getByRole("option", { name: /Paris/ }).waitFor();
    await page.waitForTimeout(1700);
    assert.equal(await page.getByRole("option", { name: /Siliguri/ }).count(), 0);
    await field.press("ArrowDown");
    await field.press("Enter");
    assert.match(await field.inputValue(), /^Paris/);
  });

  await test("Guest draft restores trip choices and survives invalid storage", async (page) => {
    await page.addInitScript(() => {
      if (!sessionStorage.getItem("release-audit-initialized")) {
        sessionStorage.setItem("caravan.plan.brief.v1", "{invalid");
        sessionStorage.setItem("release-audit-initialized", "1");
      }
    });
    await setupPlan(page, "Siliguri", "Kolkata", "train", 6000, 5000, 2000);
    await page.reload();
    await page.getByText("Minimum required budget: ₹5,000", { exact: true }).waitFor();
    assert.equal(await page.locator("#smart-budget").inputValue(), "6000");
    assert.equal(await page.getByRole("combobox", { name: "Travelling by" }).inputValue(), "train");
    assert.equal(await page.getByRole("combobox", { name: "Getting around" }).inputValue(), "walk");
    assert.equal(await page.getByLabel("Leaving").inputValue(), "2027-02-10");
    const details = page.locator("details").filter({ hasText: "Cost estimates and existing bookings" });
    await details.locator("summary").click();
    assert.equal(await page.getByLabel("Round-trip train cost").inputValue(), "2000");
  });

  await test("Guest venue choices and traveller preferences persist and affect planning", async (page) => {
    await setupPlan(page, "Siliguri", "Kolkata", "road", 5000, 5000, 2800);
    const details = page.locator("details").filter({ hasText: "Visit choices and traveller needs" });
    await details.locator("summary").click();
    const preferences = page.getByLabel("Group, dietary, or accessibility preferences");
    await preferences.fill("Two adults. Vegetarian meals.");
    await choose(page, "Find a place for this choice", "Kolkata Museum 2");
    await page.getByLabel("Place choice").selectOption("excluded");
    await choose(page, "Find a place for this choice", "Kolkata Museum 1");
    await page.getByRole("button", { name: "Remove Kolkata Museum 1 choice" }).waitFor();
    await page.reload();
    await page.getByText("Minimum required budget: ₹5,000", { exact: true }).waitFor();
    await details.locator("summary").click();
    assert.equal(await preferences.inputValue(), "Two adults. Vegetarian meals.");
    await page.getByRole("button", { name: "Remove Kolkata Museum 2 choice" }).waitFor();
    const pending = page.waitForResponse((response) => response.url().endsWith("/planner/generate"));
    await page.getByRole("button", { name: "Build my trip plan" }).click();
    const response = await pending;
    const payload = await response.json();
    assert.equal(response.status(), 200, JSON.stringify(payload));
    const request = response.request().postDataJSON();
    assert.deepEqual(request.must_visit_place_ids, ["Kolkata-museum-2"]);
    assert.deepEqual(request.excluded_place_ids, ["Kolkata-museum-1"]);
    assert.equal(request.extra_preferences, "Two adults. Vegetarian meals.");
    const stopIds = payload.days.flatMap((day) => day.stops.map((stop) => stop.place_id));
    assert.ok(stopIds.includes("Kolkata-museum-2"));
    assert.ok(!stopIds.includes("Kolkata-museum-1"));
    await page.getByText("Within entered budget", { exact: true }).waitFor();
  });

  await test("Malformed and rate-limited minimum responses recover without losing inputs", async (page) => {
    let calls = 0;
    await page.route("**/planner/budget-minimum", (route) => {
      calls += 1;
      if (calls === 1) return route.fulfill({
        status: 429, json: { detail: { message: "Provider quota exceeded. Try again." } },
        headers: { "Access-Control-Allow-Origin": base },
      });
      if (calls === 2) return route.fulfill({
        status: 200, body: "broken json", headers: { "Access-Control-Allow-Origin": base, "Content-Type": "application/json" },
      });
      return route.continue();
    });
    await page.goto(base + "/plan");
    await choose(page, "Starting from", "Siliguri");
    await choose(page, "Where to?", "Kolkata");
    await page.getByRole("combobox", { name: "Travelling by" }).selectOption("road");
    await page.locator("#smart-budget").fill("5000");
    await page.getByText("Provider quota exceeded. Try again.").waitFor();
    assert.equal(await page.getByRole("button", { name: "Build my trip plan" }).isEnabled(), false);
    await page.getByRole("button", { name: "Check again" }).click();
    await page.getByText("Caravan could not verify the minimum budget. Try again.").waitFor();
    await page.getByRole("button", { name: "Check again" }).click();
    await page.getByText("Minimum required budget: ₹5,000", { exact: true }).waitFor();
    assert.equal(await page.locator("#smart-budget").inputValue(), "5000");
  });

  await test("Saved-trip editing, map, lock, budget rollback and assistant", async (page, context) => {
    const email = "audit-" + Date.now() + "@example.com";
    const registered = await context.request.post(api + "/auth/register", { data: { email, password: "release-audit-password", display_name: "Audit tester" } });
    assert.equal(registered.status(), 201);
    const { access_token } = await registered.json();
    const headers = { Authorization: "Bearer " + access_token };
    await page.addInitScript((token) => localStorage.setItem("caravan_access_token", token), access_token);
    const saved = await context.request.post(api + "/trips", { headers, data: {
      title: "Audit trip", destination: "Kolkata", start_date: "2027-02-10", end_date: "2027-02-11",
      interests: ["culture"], budget_total: 5000, budget_currency: "INR",
    } });
    assert.equal(saved.status(), 201);
    const trip = await saved.json();
    const root = "/trips/" + trip.id;
    await page.goto(base + root);
    const add = page.locator(".add-stop-form");
    await add.locator("[name=name]").fill("Locked museum");
    await add.locator("[name=start_time]").fill("10:00");
    await add.locator("[name=estimated_cost]").fill("2500");
    await add.getByRole("button", { name: "Add to itinerary" }).click();
    const stop = page.locator(".itinerary-stop").filter({ hasText: "Locked museum" });
    await stop.getByRole("button", { name: "Lock", exact: true }).click();
    await stop.getByRole("button", { name: "Unlock", exact: true }).waitFor();

    await page.getByRole("tab", { name: "Budget" }).click();
    await page.locator(".budget-edit-form [name=total_amount]").fill("2600");
    await page.getByRole("button", { name: "Save budget" }).click();
    await page.locator(".trip-detail-error").filter({ hasText: "spending limit" }).waitFor();
    assert.equal((await (await context.request.get(api + root, { headers })).json()).budget_total, "5000.00");

    await page.getByRole("tab", { name: "Maps & routes" }).click();
    await page.locator(".route-form").getByRole("textbox", { name: "From" }).fill("Siliguri");
    await page.getByRole("button", { name: "Find this route" }).click();
    await page.locator("[data-audit-map=ready]").waitFor();
    assert.deepEqual(await page.evaluate(() => window.auditMarkers), ["A", "B"]);
    assert.equal(await page.evaluate(() => window.auditPath.length), 3);

    await page.getByRole("link", { name: /Choose intercity travel mode/ }).click();
    await page.getByText(/Choose your starting point, destination and intercity mode/).waitFor();
    await choose(page, "Starting from", "Siliguri");
    await choose(page, "Where to?", "Kolkata");
    await page.getByRole("combobox", { name: "Travelling by" }).selectOption("train");
    await page.getByRole("button", { name: "Save journey" }).click();
    await page.getByText("Journey choices saved to My Trips.").waitFor();
    await page.reload();
    await page.waitForFunction(() => [...document.querySelectorAll("select")].some((select) => select.value === "train"));
    assert.equal(await page.getByRole("combobox", { name: "Travelling by" }).inputValue(), "train");
    await page.getByRole("button", { name: "Check journey" }).click();
    await page.getByText("Railway distance", { exact: true }).waitFor();

    await page.goto(base + "/ask");
    await page.getByRole("textbox", { name: "Message Caravan" }).fill("How can I keep the trip within budget?");
    await page.getByRole("button", { name: "Send" }).click();
    await page.getByText("The transport plan uses the mode and budget selected by the traveller.").waitFor();
    const itinerary = await (await context.request.get(api + root + "/itinerary", { headers })).json();
    assert.equal(itinerary.days[0].stops[0].is_locked, true);
  });

  for (const width of [360, 390, 768, 1366, 1920]) {
    await test(`Rendered layout at ${width}px`, async (page) => {
      await page.setViewportSize({ width, height: 900 });
      for (const route of ["/", "/plan", "/explore", "/stay", "/tools", "/ask", "/trips", "/guide", "/local", "/play"]) {
        const response = await page.goto(base + route);
        assert.equal(response.status(), 200, route);
        const dimensions = await page.evaluate(() => [document.documentElement.scrollWidth, innerWidth]);
        assert.ok(dimensions[0] <= dimensions[1] + 1, `${route} overflows at ${width}px (${dimensions})`);
      }
      const notFound = await page.goto(base + "/not-a-caravan-page");
      assert.equal(notFound.status(), 404);
    });
  }

  await test("Offline landing fallback keeps its planner link usable", async (page) => {
    await page.goto(base + "/");
    const home = page.frameLocator("iframe[title='Caravan home']");
    await home.locator("#intro-overlay").waitFor({ state: "hidden" });
    await home.getByRole("link", { name: "Plan Trip", exact: true }).first().click();
    await page.waitForURL(base + "/plan");
    await page.getByRole("combobox", { name: "Travelling by" }).waitFor();
  });
}

main().catch((error) => { console.error(error); process.exitCode = 1; }).finally(async () => {
  if (browser) await browser.close();
  for (const child of children) child.kill();
  fs.writeFileSync(path.join(auditDirectory, "browser-results.json"), JSON.stringify(results, null, 2));
  console.log(`BROWSER SUMMARY ${results.filter((item) => item.status === "pass").length} passed, ${results.filter((item) => item.status === "fail").length} failed`);
  if (results.some((item) => item.status === "fail")) process.exitCode = 1;
});

process.once("SIGINT", () => {
  for (const child of children) child.kill();
  process.exit(130);
});
