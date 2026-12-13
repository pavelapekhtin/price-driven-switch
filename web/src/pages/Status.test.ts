import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/svelte";
import { createClient, type Schemas } from "../api/client";
import { strings } from "../strings";
import Status from "./Status.svelte";
import { axeViolations } from "../axe";

const s = strings.status;
const iso = (h: number, m = 0) => new Date(2026, 11, 8, h, m).toISOString();

const statusBody: Schemas["StatusResponse"] = {
  version: "9.9.9",
  tibber_api: {
    state: "ok",
    token_configured: true,
    prices_fetched_at: iso(13, 21),
    today_prices: true,
    tomorrow_prices: true,
  },
  subscription: { connected: true, power_w: 6100, last_reading_at: iso(13, 59), reading_age_s: 8 },
  power: {
    limiting_enabled: true,
    budget_kw: 5,
    power_w: 6100,
    headroom_w: -1100,
    last_limiting_event: { at: iso(13, 59), power_w: 6100, budget_kw: 5, held_off: ["Heater"] },
  },
  tomorrow: { published: true, published_at: iso(13, 21), expected_at: iso(13, 20) },
  last_decision_at: iso(13, 59),
};

function appliance(
  name: string,
  current: Schemas["ApplianceSchedule"]["current"],
): Schemas["ApplianceSchedule"] {
  return {
    name,
    moved: [],
    mode: "price_limit",
    setpoint: 0.5,
    hours_per_day: null,
    spread: 0.5,
    day_min_hours: 0,
    day_max_hours: null,
    night_min_hours: 0,
    night_max_hours: null,
    cutoff: 100,
    hours: Array(24).fill(true),
    forced: Array(24).fill(null),
    warnings: [],
    current,
  };
}

const scheduleBody: Schemas["ScheduleResponse"] = {
  day: "today",
  date: "2026-12-08",
  published: true,
  appliances: [
    appliance("Heater", { on: false, price_on: true, reason: "held_off", next_change: null }),
    appliance("Boiler", { on: true, price_on: true, reason: "within_limit", next_change: null }),
  ],
};

const logsBody: Schemas["LogsResponse"] = {
  file_found: true,
  lines: [
    { time: iso(13, 58), level: "INFO", category: "SWITCH", message: "[SWITCH] Boiler → ON" },
    { time: iso(13, 59), level: "WARNING", category: "SYSTEM", message: "[POWER] over budget" },
  ],
};

function fakeClient(fail = false) {
  const fetchFn = vi.fn(async (url: string) => {
    if (fail) return new Response("boom", { status: 500 });
    const body = url.startsWith("api/ui/status")
      ? statusBody
      : url.startsWith("api/ui/schedule")
        ? scheduleBody
        : logsBody;
    return new Response(JSON.stringify(body), { status: 200 });
  });
  return { fetchFn, client: createClient({ fetch: fetchFn as unknown as typeof fetch }) };
}

describe("Status page", () => {
  afterEach(() => cleanup());

  // jsdom has no layout, so the 44px target is checked in the component's CSS:
  // the appliance link is the row's tap target, not just its text.
  it("gives the appliance links a 44px tap target", () => {
    const source = readFileSync(join(dirname(fileURLToPath(import.meta.url)), "Status.svelte"), "utf8");
    const rule = /\.appliances a \{([^}]*)\}/.exec(source)?.[1] ?? "";
    expect(rule).toContain("min-height: var(--hit)");
  });

  it("has no axe violations once loaded", async () => {
    const { client } = fakeClient();
    const { container } = render(Status, { client });
    const states = screen.getByRole("region", { name: s.appliances.title });
    await within(states).findByText(strings.ui.pill.held);
    expect(await axeViolations(container)).toEqual([]);
  });

  it("shows the running version", async () => {
    const { client } = fakeClient();
    render(Status, { client });
    expect(await screen.findByText(`${s.runningVersion} 9.9.9`)).toBeTruthy();
  });

  it("shows connections, power, appliance states and logs", async () => {
    const { client } = fakeClient();
    render(Status, { client });

    const connections = screen.getByRole("region", { name: s.connections.title });
    expect(await within(connections).findByText(s.connections.tibber)).toBeTruthy();
    expect(within(connections).getByText(s.tibberState.ok)).toBeTruthy();

    const power = screen.getByRole("region", { name: s.power.title });
    expect(within(power).getByText(s.power.kw(-1.1))).toBeTruthy();
    expect(within(power).getByText(s.power.event("13:59", 6.1, "Heater"))).toBeTruthy();

    const states = screen.getByRole("region", { name: s.appliances.title });
    expect(await within(states).findByText(strings.ui.pill.held)).toBeTruthy();
    expect(within(states).getByText(s.reasons.held_off)).toBeTruthy();
    expect(within(states).getByText(s.reasons.within_limit)).toBeTruthy();

    const logs = screen.getByRole("region", { name: s.logs.title });
    expect(await within(logs).findByText("[POWER] over budget")).toBeTruthy();
    // The level is text, so it reads without colour.
    const list = within(logs).getByRole("list", { name: s.logs.title });
    expect(within(list).getByText("WARNING")).toBeTruthy();
  });

  it("refetches logs with the chosen filters", async () => {
    const { client, fetchFn } = fakeClient();
    render(Status, { client });
    await screen.findByRole("region", { name: s.logs.title });

    await fireEvent.change(screen.getByLabelText(s.logs.level), {
      target: { value: "WARNING" },
    });
    await fireEvent.change(screen.getByLabelText(s.logs.category), {
      target: { value: "TIBBER" },
    });

    await vi.waitFor(() => {
      const urls = fetchFn.mock.calls.map((c) => c[0] as string);
      expect(urls).toContain("api/ui/logs?lines=50&level=WARNING&category=TIBBER");
    });
  });

  it("offers the message guide", async () => {
    const { client } = fakeClient();
    render(Status, { client });
    expect(await screen.findByText(s.guide.title)).toBeTruthy();
    expect(screen.getByText(s.guide.categories.SWITCH)).toBeTruthy();
  });

  it("shows a warning when the service cannot be reached", async () => {
    const { client } = fakeClient(true);
    render(Status, { client });
    expect(await screen.findByText(s.loadFailed)).toBeTruthy();
  });
});
