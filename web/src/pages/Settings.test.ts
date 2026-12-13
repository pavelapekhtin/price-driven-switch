import { readdirSync, readFileSync } from "node:fs";
import { dirname } from "node:path";
import { fileURLToPath } from "node:url";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/svelte";
import { createClient, type Schemas } from "../api/client";
import { strings } from "../strings";
import Settings from "./Settings.svelte";
import { axeViolations } from "../axe";

const s = strings.settings;
const TOKEN = "secret-token-abc123";

type SettingsResponse = Schemas["SettingsResponse"];

function settingsFixture(): SettingsResponse {
  const appliance = {
    mode: "price_limit" as const,
    setpoint: 0.5,
    spread: 0.5,
    day_min_hours: 0,
    night_min_hours: 0,
    hours_per_day: null,
    day_max_hours: null,
    night_max_hours: null,
  };
  return {
    appliances: [
      { ...appliance, name: "Water heater", power_kw: 2, priority: 1 },
      { ...appliance, name: "Floor heating", mode: "cheapest_hours", hours_per_day: 6, power_kw: 1.5, priority: 2 },
    ],
    power_limit: { enabled: true, budget_kw: 10 },
    price: { include_grid_rent: true, norgespris_rate: 50, energy_source: "norgespris" },
    grid_rent: {
      base: { jan_mar: { day: 50.94, night: 38.21 }, apr_dec: { day: 59.86, night: 47.13 } },
      periods: [
        {
          valid_from: "2027-01-01",
          night_start: 20,
          night_end: 8,
          jan_mar: { day: 60, night: 30 },
          apr_dec: { day: 60, night: 30 },
        },
      ],
    },
    tibber: { token_configured: true },
    stagger: { enabled: false, tolerance: 0.05, baseline_kw: 0 },
    capacity: {
      protect: false,
      margin_kw: 1,
      margin_limit_kw: 2,
      tariff_valid_from: "2026-01-01",
      next_tariff_from: "2027-01-01",
    },
    history: { recording: true, retention_months: 13 },
  };
}

type Handler = (body: unknown) => Response | Promise<Response>;

function json(body: unknown, status = 200): Response {
  return new Response(body === undefined ? null : JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function setup(
  overrides: Record<string, Handler> = {},
  data: SettingsResponse = settingsFixture(),
  today = "2026-12-08",
) {
  const routes: Record<string, Handler> = {
    "GET api/ui/settings": () => json(data),
    "POST api/ui/settings/tibber-token/check": () => json({ valid: true }),
    "PUT api/ui/settings/price": (b) => json(b),
    "PUT api/ui/settings/power-limit": (b) => json(b),
    "PUT api/ui/settings/stagger": (b) => json(b),
    "PUT api/ui/settings/capacity": (b) => json({ ...data.capacity, ...(b as object) }),
    "PUT api/ui/settings/history": (b) => json(b),
    "PUT api/ui/settings/grid-rent": (b) => json(b),
    "POST api/ui/settings/appliances": (b) => json(b, 201),
    "DELETE api/ui/settings/appliances/Floor%20heating": () => new Response(null, { status: 204 }),
    "PUT api/ui/settings/tibber-token": () =>
      json({ token_configured: true, valid: true, restart_required: false }),
    ...overrides,
  };
  const fetchFn = vi.fn(async (url: string, init: RequestInit) => {
    const key = `${init.method} ${url}`;
    const handler = routes[key];
    if (!handler) return json({ detail: `no route ${key}` }, 404);
    return handler(init.body ? JSON.parse(init.body as string) : undefined);
  });
  const client = createClient({ fetch: fetchFn as unknown as typeof fetch });
  render(Settings, { props: { client, saveDelay: 0, today } });
  const calls = (key: string) =>
    fetchFn.mock.calls
      .filter(([url, init]) => `${init.method} ${url}` === key)
      .map(([, init]) => (init.body ? JSON.parse(init.body as string) : undefined));
  return { fetchFn, calls };
}

async function loaded() {
  await screen.findByRole("heading", { name: s.appliances.title });
}

afterEach(cleanup);

describe("Settings page", () => {
  it("has no axe violations once loaded", async () => {
    setup();
    await loaded();
    expect(await axeViolations(document.body)).toEqual([]);
  });

  it("shows every section and the version", async () => {
    setup();
    await loaded();
    for (const title of [
      s.appliances.title,
      s.powerLimit.title,
      s.stagger.title,
      s.capacity.title,
      s.history.title,
      s.price.title,
      s.gridRent.title,
      s.tibber.title,
    ]) {
      expect(screen.getByRole("heading", { name: title })).toBeTruthy();
    }
    expect(screen.getByText(new RegExp(`${s.version} \\d+\\.\\d+\\.\\d+`))).toBeTruthy();
  });

  it("shows an error with a retry when loading fails", async () => {
    let fail = true;
    setup({
      "GET api/ui/settings": () => (fail ? json({ detail: "down" }, 500) : json(settingsFixture())),
    });
    await screen.findByText(new RegExp(s.loadFailed));
    fail = false;
    await fireEvent.click(screen.getByRole("button", { name: s.retry }));
    await loaded();
  });

  it("lists appliances, each linking to its page", async () => {
    setup();
    await loaded();
    const link = screen.getByRole("link", { name: /Water heater/ });
    expect(link.getAttribute("href")).toBe("#/appliance/Water%20heater");
    expect(link.textContent).toContain("Price limit 50 %");
    expect(screen.getByRole("link", { name: /Floor heating/ }).textContent).toContain("Cheapest 6 h");
  });

  it("adds an appliance with defaults", async () => {
    const { calls } = setup();
    await loaded();
    await fireEvent.input(screen.getByLabelText(s.appliances.newName), { target: { value: "Dryer" } });
    await fireEvent.click(screen.getByRole("button", { name: s.appliances.add }));
    await screen.findByRole("link", { name: /Dryer/ });
    expect(calls("POST api/ui/settings/appliances")[0]).toMatchObject({
      name: "Dryer",
      mode: "price_limit",
      setpoint: 0.5,
      power_kw: 1,
      priority: 1,
    });
  });

  it("removes an appliance only after a confirm", async () => {
    const { calls } = setup();
    await loaded();
    await fireEvent.click(screen.getByRole("button", { name: "Remove Floor heating" }));
    expect(calls("DELETE api/ui/settings/appliances/Floor%20heating")).toHaveLength(0);
    await fireEvent.click(screen.getByRole("button", { name: "Confirm removing Floor heating" }));
    await waitFor(() => expect(screen.queryByRole("link", { name: /Floor heating/ })).toBeNull());
    expect(calls("DELETE api/ui/settings/appliances/Floor%20heating")).toHaveLength(1);
  });

  it("saves the price settings automatically and confirms it", async () => {
    const { calls } = setup();
    await loaded();
    const section = screen.getByRole("region", { name: s.price.title });
    await fireEvent.click(within(section).getByRole("switch", { name: s.price.includeGridRent }));
    await within(section).findByText(s.save.saved);
    expect(calls("PUT api/ui/settings/price")).toEqual([
      { include_grid_rent: false, norgespris_rate: 50, energy_source: "norgespris" },
    ]);
  });

  it("turns staggering on with its explanation and saves it", async () => {
    const { calls } = setup();
    await loaded();
    const section = screen.getByRole("region", { name: s.stagger.title });
    expect(within(section).getByText(s.stagger.note)).toBeTruthy();
    await fireEvent.click(within(section).getByRole("switch", { name: s.stagger.enabled }));
    await within(section).findByText(s.save.saved);
    expect(calls("PUT api/ui/settings/stagger")).toEqual([
      { enabled: true, tolerance: 0.05, baseline_kw: 0 },
    ]);
  });

  it("turns capacity protection on and saves the margin", async () => {
    const { calls } = setup();
    await loaded();
    const section = screen.getByRole("region", { name: s.capacity.title });
    expect(within(section).getByText(s.capacity.note)).toBeTruthy();
    expect(
      within(section).getByText("Steps in force since 1 Jan 2026, new table from 1 Jan 2027."),
    ).toBeTruthy();
    await fireEvent.click(within(section).getByRole("switch", { name: s.capacity.protect }));
    await within(section).findByText(s.save.saved);
    const margin = within(section).getByLabelText(new RegExp(s.capacity.margin));
    expect(margin.getAttribute("max")).toBe("1.9");
    expect(margin.getAttribute("step")).toBe("0.5");
    await fireEvent.input(margin, { target: { value: "1.5" } });
    await waitFor(() => expect(calls("PUT api/ui/settings/capacity")).toHaveLength(2));
    expect(calls("PUT api/ui/settings/capacity")).toEqual([
      { protect: true, margin_kw: 1 },
      { protect: true, margin_kw: 1.5 },
    ]);
  });

  it("does not save a margin at or above the lowest step", async () => {
    const { calls } = setup();
    await loaded();
    const section = screen.getByRole("region", { name: s.capacity.title });
    await fireEvent.input(within(section).getByLabelText(new RegExp(s.capacity.margin)), {
      target: { value: "2" },
    });
    expect(within(section).getByText(/Enter a number from 0 to 1.9/)).toBeTruthy();
    expect(calls("PUT api/ui/settings/capacity")).toHaveLength(0);
  });

  it("disables capacity protection without a tariff", async () => {
    const data = settingsFixture();
    data.capacity = {
      protect: false,
      margin_kw: 1,
      margin_limit_kw: null,
      tariff_valid_from: null,
      next_tariff_from: null,
    };
    const { calls } = setup({}, data);
    await loaded();
    const section = screen.getByRole("region", { name: s.capacity.title });
    expect(within(section).getByText(s.capacity.noTariff)).toBeTruthy();
    const toggle = within(section).getByRole("switch", { name: s.capacity.protect });
    expect((toggle as HTMLButtonElement).disabled).toBe(true);
    await fireEvent.click(toggle);
    expect(calls("PUT api/ui/settings/capacity")).toHaveLength(0);
  });

  it("turns history recording off, saves the retention and links to Usage", async () => {
    const { calls } = setup();
    await loaded();
    const section = screen.getByRole("region", { name: s.history.title });
    expect(within(section).getByText(s.history.note)).toBeTruthy();
    expect(
      within(section).getByRole("link", { name: s.history.usageLink }).getAttribute("href"),
    ).toBe("#/usage");
    await fireEvent.click(within(section).getByRole("switch", { name: s.history.recording }));
    await within(section).findByText(s.save.saved);
    const months = within(section).getByLabelText(new RegExp(s.history.retention));
    expect(months.getAttribute("max")).toBe("36");
    await fireEvent.input(months, { target: { value: "24" } });
    await waitFor(() => expect(calls("PUT api/ui/settings/history")).toHaveLength(2));
    expect(calls("PUT api/ui/settings/history")).toEqual([
      { recording: false, retention_months: 13 },
      { recording: false, retention_months: 24 },
    ]);
  });

  it("shows the server's error when a save fails, with a retry", async () => {
    let fail = true;
    const { calls } = setup({
      "PUT api/ui/settings/power-limit": (b) => (fail ? json({ detail: "budget too low" }, 422) : json(b)),
    });
    await loaded();
    const section = screen.getByRole("region", { name: s.powerLimit.title });
    await fireEvent.input(within(section).getByLabelText(new RegExp(s.powerLimit.budget)), {
      target: { value: "7.5" },
    });
    await within(section).findByText(/budget too low/);
    expect(within(section).getByText(s.save.failed)).toBeTruthy();
    fail = false;
    await fireEvent.click(within(section).getByRole("button", { name: s.save.retry }));
    await within(section).findByText(s.save.saved);
    expect(calls("PUT api/ui/settings/power-limit").at(-1)).toEqual({ enabled: true, budget_kw: 7.5 });
  });

  it("does not save a number out of range", async () => {
    const { calls } = setup();
    await loaded();
    const section = screen.getByRole("region", { name: s.price.title });
    const input = within(section).getByLabelText(new RegExp(s.price.norgespris));
    await fireEvent.input(input, { target: { value: "-3" } });
    expect(input.getAttribute("aria-invalid")).toBe("true");
    await new Promise((r) => setTimeout(r, 10));
    expect(calls("PUT api/ui/settings/price")).toHaveLength(0);
  });

  it("shows the flat base tariff as the earliest period, with rates editable once a later one has started", async () => {
    setup({}, settingsFixture(), "2027-02-01");
    await loaded();
    const base = screen.getByRole("group", { name: new RegExp(s.gridRent.base) });
    expect(within(base).getByText(/Before 2027-01-01/)).toBeTruthy();
    expect(within(base).getByText(s.gridRent.pastNote)).toBeTruthy();
    for (const input of within(base).getAllByRole("spinbutton")) {
      expect((input as HTMLInputElement).disabled).toBe(false);
    }
    const current = screen.getByRole("group", { name: /From 2027-01-01/ });
    expect((within(current).getByLabelText(s.gridRent.validFrom) as HTMLInputElement).disabled).toBe(true);
    expect(within(current).getAllByRole("spinbutton").every((i) => !(i as HTMLInputElement).disabled)).toBe(true);
  });

  it("lets the rates of a past period be edited and saved, but locks its dates and night hours", async () => {
    const data = settingsFixture();
    data.grid_rent.periods.push({ ...structuredClone(data.grid_rent.periods[0]), valid_from: "2027-06-01" });
    const { calls } = setup({}, data, "2027-07-01");
    await loaded();
    const past = screen.getByRole("group", { name: /From 2027-01-01/ });
    expect(within(past).getByText(s.gridRent.pastNote)).toBeTruthy();
    expect((within(past).getByLabelText(s.gridRent.validFrom) as HTMLInputElement).disabled).toBe(true);
    expect((within(past).getByLabelText(s.gridRent.nightStart) as HTMLInputElement).disabled).toBe(true);
    expect((within(past).getByLabelText(s.gridRent.nightEnd) as HTMLInputElement).disabled).toBe(true);
    expect(within(past).queryByRole("button", { name: /Remove/ })).toBeNull();
    const day = within(past).getAllByLabelText(s.gridRent.day)[0] as HTMLInputElement;
    expect(day.disabled).toBe(false);
    await fireEvent.input(day, { target: { value: "61" } });
    await waitFor(() => expect(calls("PUT api/ui/settings/grid-rent")).toHaveLength(1));
    expect(calls("PUT api/ui/settings/grid-rent")[0].periods[0].jan_mar.day).toBe(61);
  });

  it("edits the base tariff when there are no periods", async () => {
    const data = settingsFixture();
    data.grid_rent.periods = [];
    const { calls } = setup({}, data);
    await loaded();
    const base = screen.getByRole("group", { name: new RegExp(s.gridRent.base) });
    const day = within(base).getAllByLabelText(s.gridRent.day)[0];
    await fireEvent.input(day, { target: { value: "52" } });
    await waitFor(() => expect(calls("PUT api/ui/settings/grid-rent")).toHaveLength(1));
    expect(calls("PUT api/ui/settings/grid-rent")[0].base.jan_mar.day).toBe(52);
  });

  it("adds a tariff period and saves it", async () => {
    const { calls } = setup();
    await loaded();
    await fireEvent.click(screen.getByRole("button", { name: s.gridRent.add }));
    await waitFor(() => expect(calls("PUT api/ui/settings/grid-rent")).toHaveLength(1));
    const saved = calls("PUT api/ui/settings/grid-rent")[0];
    expect(saved.periods.map((p: { valid_from: string }) => p.valid_from)).toEqual([
      "2027-01-01",
      "2027-01-02",
    ]);
    expect(screen.getByRole("group", { name: /From 2027-01-02/ })).toBeTruthy();
  });

  it("checks the stored token and never shows a token", async () => {
    const { calls } = setup();
    await loaded();
    const section = screen.getByRole("region", { name: s.tibber.title });
    await within(section).findByText(s.tibber.connected);
    expect(calls("POST api/ui/settings/tibber-token/check")).toEqual([{}]);
    const input = within(section).getByLabelText(s.tibber.newToken) as HTMLInputElement;
    expect(input.type).toBe("password");
    expect(input.value).toBe("");
  });

  it("replaces the token only when Tibber accepts it, then clears the field", async () => {
    const { calls } = setup();
    await loaded();
    const section = screen.getByRole("region", { name: s.tibber.title });
    const input = within(section).getByLabelText(s.tibber.newToken) as HTMLInputElement;
    await fireEvent.input(input, { target: { value: TOKEN } });
    await fireEvent.click(within(section).getByRole("button", { name: s.tibber.replace }));
    await within(section).findByText(s.tibber.replaced);
    expect(calls("PUT api/ui/settings/tibber-token")).toEqual([{ token: TOKEN }]);
    expect(input.value).toBe("");
    expect(document.body.innerHTML).not.toContain(TOKEN);
  });

  it("says so when Tibber rejects a new token", async () => {
    setup({
      "PUT api/ui/settings/tibber-token": () => json({ detail: "Tibber rejected the token" }, 422),
    });
    await loaded();
    const section = screen.getByRole("region", { name: s.tibber.title });
    await fireEvent.input(within(section).getByLabelText(s.tibber.newToken), { target: { value: TOKEN } });
    await fireEvent.click(within(section).getByRole("button", { name: s.tibber.replace }));
    await within(section).findByText(s.tibber.rejectedNew);
  });
});

describe("Settings page styles", () => {
  const dir = dirname(fileURLToPath(import.meta.url));
  const files = [
    `${dir}/Settings.svelte`,
    ...readdirSync(`${dir}/settings`)
      .filter((f) => f.endsWith(".svelte"))
      .map((f) => `${dir}/settings/${f}`),
  ];
  const literal =
    /#[0-9a-f]{3,8}\b(?![-/])|\b(?:rgba?|hsla?|oklch|color-mix)\(|:\s*(?:white|black|red|green|blue|gray|grey|orange)\s*;/i;

  it.each(files)("%s takes colours from the theme tokens", (file) => {
    const source = readFileSync(file, "utf8").replace(/#\//g, "");
    expect(source.match(literal)?.[0] ?? null).toBeNull();
  });
});
