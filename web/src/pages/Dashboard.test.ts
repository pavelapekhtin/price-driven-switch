import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/svelte";
import { createClient, type Schemas } from "../api/client";
import { strings } from "../strings";
import Dashboard from "./Dashboard.svelte";
import { axeViolations } from "../axe";

const s = strings.dashboard;
const DATE = "2026-12-08";

function hours(source: "spot" | "norgespris", includeGrid = true): Schemas["HourPrice"][] {
  return Array.from({ length: 24 }, (_, h) => {
    const night = h < 8 || h >= 20;
    const energy = source === "spot" ? 40 + h * 4 : 50;
    const grid_rent = night ? 30 : 45;
    return {
      hour: h,
      start: `${DATE}T${String(h).padStart(2, "0")}:00:00+01:00`,
      energy,
      grid_rent,
      grid_rate: night ? "night" : "day",
      night,
      total: energy + (includeGrid ? grid_rent : 0),
    };
  });
}

function prices(over: Partial<Schemas["PricesResponse"]> = {}): Schemas["PricesResponse"] {
  return {
    date: DATE,
    day: "today",
    fetched_at: `${DATE}T13:21:00`,
    hours: hours(over.price_source ?? "spot"),
    include_grid_rent: true,
    night_window: { start: 20, end: 8 },
    norgespris_rate: 50,
    price_source: "spot",
    published: true,
    stale: false,
    tomorrow_published: true,
    ...over,
  };
}

function appliance(
  name: string,
  on: boolean,
  reason: Schemas["CurrentState"]["reason"] = on ? "within_limit" : "above_limit",
): Schemas["ApplianceSchedule"] {
  return {
    name,
    moved: [],
    mode: "price_limit",
    setpoint: 0.5,
    cutoff: 94.4,
    hours_per_day: null,
    spread: 0.5,
    day_min_hours: 0,
    day_max_hours: null,
    night_min_hours: 0,
    night_max_hours: null,
    warnings: [],
    hours: Array.from({ length: 24 }, (_, h) => h < 12),
    forced: Array(24).fill(null),
    current: { on, price_on: on || reason === "held_off", reason, next_change: `${DATE}T17:00:00` },
  };
}

function schedule(apps = [appliance("Heater", true), appliance("Boiler", false)]) {
  return { date: DATE, day: "today", published: true, appliances: apps };
}

function status(
  over: { power_w?: number | null; connected?: boolean; enabled?: boolean; token?: boolean } = {},
) {
  return {
    last_decision_at: `${DATE}T14:00:00`,
    power: {
      budget_kw: 10,
      headroom_w: over.power_w === null ? null : 10000 - (over.power_w ?? 3200),
      power_w: over.power_w === undefined ? 3200 : over.power_w,
      limiting_enabled: over.enabled ?? true,
      last_limiting_event: null,
    },
    subscription: {
      connected: over.connected ?? true,
      last_reading_at: `${DATE}T13:55:00`,
      power_w: over.power_w ?? 3200,
      reading_age_s: 3,
    },
    tibber_api: {
      state: over.token === false ? "no_token" : "ok",
      token_configured: over.token ?? true,
      today_prices: true,
      tomorrow_prices: true,
      prices_fetched_at: null,
    },
    tomorrow: { expected_at: `${DATE}T13:20:00`, published: true, published_at: null },
  };
}

const settings = {
  appliances: [],
  grid_rent: {},
  power_limit: { enabled: true, budget_kw: 10 },
  price: { energy_source: "spot", include_grid_rent: true, norgespris_rate: 50 },
  tibber: { token_configured: true },
};

type Routes = Record<string, (url: URL, init: RequestInit) => unknown>;

function fakeApi(routes: Partial<Routes> = {}) {
  let source: "spot" | "norgespris" = "spot";
  const all: Routes = {
    "GET /api/ui/prices": (url) =>
      url.searchParams.get("day") === "tomorrow"
        ? prices({ day: "tomorrow", date: "2026-12-09", price_source: source })
        : prices({ price_source: source }),
    "GET /api/ui/schedule": () => schedule(),
    "GET /api/ui/status": () => status(),
    "GET /api/ui/settings": () => ({ ...settings, price: { ...settings.price, energy_source: source } }),
    "PUT /api/ui/settings/price": (_url, init) => {
      const body = JSON.parse(String(init.body));
      source = body.energy_source;
      return body;
    },
    ...routes,
  } as Routes;
  const fetch = vi.fn(async (input: RequestInfo | URL, init: RequestInit = {}) => {
    const url = new URL(String(input), "http://x");
    const key = `${init.method ?? "GET"} ${url.pathname}`;
    const handler = all[key];
    if (!handler) return new Response("{}", { status: 404 });
    const body = handler(url, init);
    if (body instanceof Response) return body;
    return new Response(JSON.stringify(body), { status: 200 });
  });
  return { client: createClient({ fetch: fetch as typeof globalThis.fetch }), fetch };
}

// The hero region is there while loading; wait for the price itself.
async function loaded() {
  await screen.findByText(s.hero.total);
  return screen.getByRole("region", { name: s.hero.label });
}

const calls = (fetch: ReturnType<typeof vi.fn>, path: string) =>
  fetch.mock.calls.filter(([u]) => {
    const url = new URL(String(u), "http://x/");
    return (url.pathname + url.search).startsWith(path);
  }).length;

describe("Dashboard", () => {
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ["setInterval", "clearInterval", "Date"] });
    vi.setSystemTime(new Date(2026, 11, 8, 14, 10));
  });

  afterEach(() => {
    cleanup();
    vi.useRealTimers();
  });

  it("shows skeletons while loading", () => {
    const { client } = fakeApi();
    render(Dashboard, { props: { client } });
    expect(screen.getByText(s.loading)).toBeTruthy();
  });

  it("has no axe violations once loaded, on today and tomorrow", async () => {
    const { client } = fakeApi();
    const { container } = render(Dashboard, { props: { client } });
    await loaded();
    await screen.findAllByText("Heater");
    expect(await axeViolations(container)).toEqual([]);
    await fireEvent.click(screen.getByRole("tab", { name: s.chart.tomorrow }));
    expect(await axeViolations(container)).toEqual([]);
  });

  it("shows the total price now, its tier and the hours that are cheaper", async () => {
    const { client } = fakeApi();
    render(Dashboard, { props: { client } });
    // 14:00 spot: 40 + 56 = 96 energy + 45 day grid rent = 141.
    const hero = await loaded();
    expect(hero.textContent).toContain("141");
    expect(hero.textContent).toContain(s.hero.gridRate.day);
    expect(hero.textContent).toContain(s.hero.cheaper(14, 24));
    expect(hero.textContent).toContain(strings.ui.tierChip.normal);
    expect(hero.textContent).toContain(s.hero.noCheapLeft);
    expect(hero.textContent).toContain(s.hero.notIncluded);
  });

  it("lists appliances now with their state, until-when and limit, linked to their page", async () => {
    const { client } = fakeApi({
      "GET /api/ui/schedule": () =>
        schedule([appliance("Heater", true), appliance("Boiler", false, "held_off")]),
    });
    render(Dashboard, { props: { client } });
    const heater = await screen.findByRole("link", { name: /Heater/ });
    expect(heater.getAttribute("href")).toBe("#/appliance/Heater");
    expect(heater.textContent).toContain(strings.ui.pill.on);
    expect(heater.textContent).toContain(s.appliances.onUntil("17:00"));
    expect(heater.textContent).toContain(s.appliances.limitOre(94));
    const boiler = screen.getByRole("link", { name: /Boiler/ });
    expect(boiler.textContent).toContain(strings.ui.pill.held);
  });

  it("shows the hour chart with the now marker and the appliance rows", async () => {
    const { client } = fakeApi();
    render(Dashboard, { props: { client } });
    expect(await screen.findByRole("img", { name: /^14:00, 141 øre per kWh, .*, now$/ })).toBeTruthy();
    expect(screen.getByText(s.chart.low(70))).toBeTruthy();
    expect(screen.getByText(s.chart.high(162))).toBeTruthy();
  });

  it("shows the power budget strip and the limiting state", async () => {
    const { client } = fakeApi({
      "GET /api/ui/schedule": () => schedule([appliance("Boiler", false, "held_off")]),
    });
    render(Dashboard, { props: { client } });
    const strip = await screen.findByRole("region", { name: s.power.label });
    await waitFor(() => expect(strip.textContent).toContain(s.power.draw("3.2", "10.0")));
    expect(strip.textContent).toContain(s.power.headroom("6.8"));
    expect(strip.textContent).toContain(s.power.limiting(1));
  });

  it("says limiting is paused without a live power reading", async () => {
    const { client } = fakeApi({ "GET /api/ui/status": () => status({ power_w: null }) });
    render(Dashboard, { props: { client } });
    const strip = await screen.findByRole("region", { name: s.power.label });
    await waitFor(() => expect(strip.textContent).toContain(s.power.pausedSince("13:55")));
  });

  it("switching the price source saves it and reloads prices and states", async () => {
    const { client, fetch } = fakeApi();
    render(Dashboard, { props: { client } });
    await loaded();
    await waitFor(() => expect(calls(fetch, "/api/ui/settings")).toBe(1));
    const before = calls(fetch, "/api/ui/schedule");
    await fireEvent.click(screen.getByRole("radio", { name: s.source.norgespris }));
    await waitFor(() =>
      expect(screen.getByRole("region", { name: s.hero.label }).textContent).toContain("95"),
    );
    const put = fetch.mock.calls.find(([, init]) => init?.method === "PUT");
    expect(JSON.parse(String(put?.[1]?.body))).toEqual({
      energy_source: "norgespris",
      include_grid_rent: true,
      norgespris_rate: 50,
    });
    expect(calls(fetch, "/api/ui/schedule")).toBeGreaterThan(before);
    expect(screen.getByText(s.source.noteNorgespris(50))).toBeTruthy();
  });

  it("says tomorrow is not published yet and offers Check now", async () => {
    const { client, fetch } = fakeApi({
      "GET /api/ui/prices": (url) =>
        url.searchParams.get("day") === "tomorrow"
          ? prices({ day: "tomorrow", published: false, hours: [], tomorrow_published: false })
          : prices({ tomorrow_published: false }),
    });
    render(Dashboard, { props: { client } });
    await loaded();
    await fireEvent.click(screen.getByRole("tab", { name: s.chart.tomorrow }));
    expect(await screen.findByText(s.chart.notPublished)).toBeTruthy();
    const before = calls(fetch, "/api/ui/prices");
    await fireEvent.click(screen.getByRole("button", { name: s.chart.checkNow }));
    await waitFor(() => expect(calls(fetch, "/api/ui/prices")).toBeGreaterThan(before));
  });

  it("warns when prices are stale and retries on request", async () => {
    const { client, fetch } = fakeApi({
      "GET /api/ui/prices": () => prices({ stale: true, fetched_at: "2026-12-07T13:21:00" }),
    });
    render(Dashboard, { props: { client } });
    expect(await screen.findByText(s.stale.title)).toBeTruthy();
    expect(screen.getByText(s.stale.message("13:21"))).toBeTruthy();
    const hero = await loaded();
    expect(hero.classList.contains("stale")).toBe(true);
    expect(hero.textContent).toContain(s.hero.stale);
    const before = calls(fetch, "/api/ui/prices");
    await fireEvent.click(screen.getByRole("button", { name: s.stale.retry }));
    await waitFor(() => expect(calls(fetch, "/api/ui/prices")).toBeGreaterThan(before));
  });

  it("prompts to add an appliance when there are none", async () => {
    const { client } = fakeApi({ "GET /api/ui/schedule": () => schedule([]) });
    render(Dashboard, { props: { client } });
    const add = await screen.findByRole("link", { name: s.appliances.add });
    expect(add.getAttribute("href")).toBe("#/settings");
  });

  it("shows an error with retry when the API cannot be reached", async () => {
    const { client } = fakeApi({
      "GET /api/ui/prices": () => new Response("boom", { status: 500 }),
    });
    render(Dashboard, { props: { client } });
    expect(await screen.findByText(s.error.title)).toBeTruthy();
  });

  it("polls live power every 10 s and pauses while the tab is hidden", async () => {
    const { client, fetch } = fakeApi();
    render(Dashboard, { props: { client } });
    await loaded();
    const start = calls(fetch, "/api/ui/status");
    await vi.advanceTimersByTimeAsync(10_000);
    expect(calls(fetch, "/api/ui/status")).toBe(start + 1);

    Object.defineProperty(document, "hidden", { configurable: true, get: () => true });
    await vi.advanceTimersByTimeAsync(30_000);
    expect(calls(fetch, "/api/ui/status")).toBe(start + 1);

    Object.defineProperty(document, "hidden", { configurable: true, get: () => false });
    document.dispatchEvent(new Event("visibilitychange"));
    await waitFor(() => expect(calls(fetch, "/api/ui/status")).toBe(start + 2));
  });

  it("refetches prices when the hour changes", async () => {
    const { client, fetch } = fakeApi();
    render(Dashboard, { props: { client } });
    await loaded();
    const start = calls(fetch, "/api/ui/prices?day=today");
    vi.setSystemTime(new Date(2026, 11, 8, 15, 0, 5));
    await vi.advanceTimersByTimeAsync(30_000);
    await waitFor(() =>
      expect(calls(fetch, "/api/ui/prices?day=today")).toBeGreaterThan(start),
    );
  });

  it("shows the connect screen on first run without a token", async () => {
    let token = false;
    const { client, fetch } = fakeApi({
      "GET /api/ui/status": () => status({ token }),
      "PUT /api/ui/settings/tibber-token": () => {
        token = true;
        return { token_configured: true, valid: true, restart_required: false };
      },
    });
    render(Dashboard, { props: { client } });
    expect(await screen.findByRole("heading", { name: strings.connect.title })).toBeTruthy();
    expect(screen.queryByRole("region", { name: s.hero.label })).toBeNull();

    const before = calls(fetch, "/api/ui/prices");
    await fireEvent.input(screen.getByLabelText(strings.connect.tokenLabel), {
      target: { value: "abc" },
    });
    await fireEvent.click(screen.getByRole("button", { name: strings.connect.save }));
    await loaded();
    expect(screen.queryByRole("heading", { name: strings.connect.title })).toBeNull();
    expect(calls(fetch, "/api/ui/prices")).toBeGreaterThan(before);
  });

  it("keeps the connect screen with a clear message when Tibber rejects the token", async () => {
    const { client } = fakeApi({
      "GET /api/ui/status": () => status({ token: false }),
      "PUT /api/ui/settings/tibber-token": () =>
        new Response(JSON.stringify({ detail: "Tibber rejected the token" }), { status: 422 }),
    });
    render(Dashboard, { props: { client } });
    await fireEvent.input(await screen.findByLabelText(strings.connect.tokenLabel), {
      target: { value: "bad" },
    });
    await fireEvent.click(screen.getByRole("button", { name: strings.connect.save }));
    expect((await screen.findByRole("alert")).textContent).toContain(strings.connect.rejected);
    expect(screen.getByRole("heading", { name: strings.connect.title })).toBeTruthy();
  });
  describe("capacity strip", () => {
    const capacity = (over: Partial<Schemas["CapacityResponse"]> = {}): Schemas["CapacityResponse"] => ({
      month: "2026-12",
      protect: true,
      margin_kw: 0.5,
      tariff_valid_from: "2026-01-01",
      peak_count: 3,
      one_per_day: true,
      peaks: [{ day: "2026-12-03", start: "2026-12-03T17:00:00+01:00", kw: 9, live: false }],
      average_kw: 9.0,
      complete: false,
      step: { index: 3, lower_kw: 5, upper_kw: 10, price_per_month: 415 },
      headroom_up_kw: 1.0,
      headroom_down_kw: 4.0,
      next_step_extra_per_month: 450,
      lower_step_saving_per_month: 225,
      soft_cap_kw: 9.5,
      steps: [],
      ...over,
    });

    it("shows the step, the average and the headroom, linked to the Usage page", async () => {
      const { client } = fakeApi({ "GET /api/ui/capacity": () => capacity() });
      render(Dashboard, { props: { client } });
      const link = await screen.findByRole("link", { name: new RegExp(s.capacity.line(3, "9.0", "1.0", 4)) });
      expect(link.getAttribute("href")).toBe("#/usage");
      expect(link.textContent).not.toContain(s.capacity.near);
      expect(link.querySelector<HTMLElement>(".cap")).toBeTruthy();
    });

    it("warns in words when the headroom is under the margin", async () => {
      const { client } = fakeApi({
        "GET /api/ui/capacity": () => capacity({ average_kw: 9.7, headroom_up_kw: 0.3 }),
      });
      render(Dashboard, { props: { client } });
      const link = await screen.findByRole("link", { name: new RegExp(s.capacity.near) });
      expect(link.classList.contains("near")).toBe(true);
    });

    it("leaves out the soft-cap tick when protection is off", async () => {
      const { client } = fakeApi({ "GET /api/ui/capacity": () => capacity({ protect: false }) });
      render(Dashboard, { props: { client } });
      const link = await screen.findByRole("link", { name: new RegExp(s.capacity.label) });
      expect(link.querySelector(".cap")).toBeNull();
    });

    it("is hidden without a capacity tariff or when the request fails", async () => {
      const { client } = fakeApi({
        "GET /api/ui/capacity": () => capacity({ tariff_valid_from: null, step: null }),
      });
      render(Dashboard, { props: { client } });
      await loaded();
      expect(screen.queryByRole("link", { name: new RegExp(s.capacity.label) })).toBeNull();
      cleanup();

      const failing = fakeApi();
      render(Dashboard, { props: { client: failing.client } });
      await loaded();
      expect(screen.queryByRole("link", { name: new RegExp(s.capacity.label) })).toBeNull();
    });

    it("refetches every 60 s", async () => {
      const { client, fetch } = fakeApi({ "GET /api/ui/capacity": () => capacity() });
      render(Dashboard, { props: { client } });
      await screen.findByRole("link", { name: new RegExp(s.capacity.label) });
      const before = calls(fetch, "/api/ui/capacity");
      vi.advanceTimersByTime(60_000);
      expect(calls(fetch, "/api/ui/capacity")).toBe(before + 1);
    });
  });
});
