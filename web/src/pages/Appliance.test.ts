import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/svelte";
import { createClient } from "../api/client";
import { strings } from "../strings";
import Appliance from "./Appliance.svelte";
import { axeViolations } from "../axe";

beforeEach(() => {
  // 10:30 on the fixture day: hours up to 10 are past or current.
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date(2026, 11, 8, 10, 30));
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

const s = strings.appliance;

const boiler = {
  name: "Boiler",
  mode: "price_limit",
  setpoint: 0.5,
  hours_per_day: null,
  spread: 0.5,
  day_min_hours: 0,
  day_max_hours: null,
  night_min_hours: 0,
  night_max_hours: null,
  power_kw: 2,
  priority: 1,
};

const hours = (on: (h: number) => boolean) => Array.from({ length: 24 }, (_, h) => on(h));

function prices(day: string, published = true) {
  return {
    day,
    date: "2026-12-08",
    published,
    tomorrow_published: false,
    stale: false,
    fetched_at: null,
    price_source: "spot",
    norgespris_rate: 50,
    include_grid_rent: true,
    night_window: { start: 20, end: 8 },
    hours: published
      ? Array.from({ length: 24 }, (_, h) => ({
          hour: h,
          start: `2026-12-08T${String(h).padStart(2, "0")}:00:00`,
          energy: 50 + h,
          grid_rent: h < 8 || h >= 20 ? 30 : 45,
          total: 80 + h,
          night: h < 8 || h >= 20,
          grid_rate: h < 8 || h >= 20 ? "night" : "day",
        }))
      : [],
  };
}

type Override = { hour: number; state: "on" | "off" };

function preview(body: {
  mode: string;
  day?: string;
  hours_per_day?: number | null;
  overrides?: Override[];
}) {
  if (body.day === "tomorrow") {
    return {
      day: "tomorrow",
      date: "2026-12-09",
      published: false,
      hours: [],
      summary: { hours_on: 0, average_on_price: null, day_average_price: null, longest_break: 0 },
      warnings: [],
      cutoff: null,
      forced: [],
      moved: [],
    };
  }
  const n = body.mode === "cheapest_hours" ? (body.hours_per_day ?? 0) : 12;
  return {
    day: "today",
    date: "2026-12-08",
    published: true,
    hours: hours((h) => {
      const forced = body.overrides?.find((o) => o.hour === h);
      return forced ? forced.state === "on" : h < n;
    }),
    forced: Array.from({ length: 24 }, (_, h) => body.overrides?.find((o) => o.hour === h)?.state ?? null),
    summary: { hours_on: n, average_on_price: 84, day_average_price: 108, longest_break: 24 - n },
    warnings: body.mode === "cheapest_hours" ? ["caps_below_total"] : [],
    cutoff: body.mode === "price_limit" ? 118 : null,
    moved: body.mode === "cheapest_hours" ? [{ hour: 0, avoided: ["Tank"] }] : [],
  };
}

type Call = { method: string; url: string; body: unknown };

function server(appliances = [boiler]) {
  const calls: Call[] = [];
  const forced: Record<string, Override[]> = { today: [], tomorrow: [] };
  const overrides = () => ({
    name: "Boiler",
    today: { day: "today", date: "2026-12-08", hours: forced.today },
    tomorrow: { day: "tomorrow", date: "2026-12-09", hours: forced.tomorrow },
  });
  const json = (data: unknown, status = 200) =>
    new Response(JSON.stringify(data), { status, headers: { "Content-Type": "application/json" } });
  const fetch = vi.fn(async (url: string, init: RequestInit) => {
    const body = init.body ? JSON.parse(String(init.body)) : undefined;
    calls.push({ method: init.method ?? "GET", url, body });
    if (url === "api/ui/settings/appliances") return json(appliances);
    if (url.startsWith("api/ui/settings/appliances/")) return json(body);
    if (url === "api/ui/schedule?day=today")
      return json({
        day: "today",
        date: "2026-12-08",
        published: true,
        appliances: [
          {
            ...boiler,
            cutoff: 118,
            hours: hours((h) => h < 12),
            forced: Array(24).fill(null),
            warnings: [],
            current: { on: true, price_on: true, reason: "within_limit", next_change: "2026-12-08T17:00:00" },
          },
        ],
      });
    if (url.startsWith("api/ui/prices?day=")) {
      const day = url.split("=")[1];
      return json(prices(day, day === "today"));
    }
    if (url === "api/ui/schedule/preview") return json(preview(body));
    if (url === "api/ui/overrides/Boiler") return json(overrides());
    const put = url.match(/^api\/ui\/overrides\/Boiler\/(today|tomorrow)\/(\d+)$/);
    if (put) {
      const [, day, hour] = put;
      const rest = forced[day].filter((o) => o.hour !== Number(hour));
      forced[day] =
        body.state === "auto"
          ? rest
          : [...rest, { hour: Number(hour), state: body.state }].sort((a, b) => a.hour - b.hour);
      return json(overrides());
    }
    if (/^api\/ui\/overrides\/Boiler\/(today|tomorrow)$/.test(url)) {
      forced[url.split("/").at(-1)!] = [];
      return json(overrides());
    }
    return json({ detail: "not found" }, 404);
  });
  const client = createClient({ fetch: fetch as unknown as typeof globalThis.fetch });
  return { client, calls };
}

const props = (client: ReturnType<typeof server>["client"], name = "Boiler") => ({
  name,
  client,
  delay: 0,
});

describe("Appliance page", () => {
  it("has no axe violations once loaded", async () => {
    const { client } = server();
    const { container } = render(Appliance, { props: props(client) });
    await screen.findByText(s.state.onUntil("17:00"));
    expect(await axeViolations(container)).toEqual([]);
  });

  it("shows the state, the mode and the server's cutoff and summary", async () => {
    const { client } = server();
    render(Appliance, { props: props(client) });
    expect(await screen.findByText(s.state.onUntil("17:00"))).toBeTruthy();
    expect(screen.getByText("On")).toBeTruthy();
    expect(screen.getByRole("radio", { name: s.decide.priceLimit }).getAttribute("aria-checked")).toBe("true");
    expect(screen.getByLabelText(s.setpoint.label)).toBeTruthy();
    expect(await screen.findByText(s.setpoint.cutoff(118))).toBeTruthy();
    expect(
      await screen.findByText("On 12 h · average 84 øre/kWh (whole day 108) · longest break 12 h"),
    ).toBeTruthy();
    // The preview chart: 24 hour columns, each a button to pick the hour.
    const columns = screen.getAllByRole("button", { name: /^\d\d:00/ });
    expect(columns).toHaveLength(24);
    expect(columns[0].getAttribute("aria-label")).toMatch(/, on(, now)?\. /);
    expect(columns[13].getAttribute("aria-label")).toMatch(/, off(, now)?\. /);
    // Night runs 00-08 and 20-24: two strip segments.
    expect(screen.getAllByText("Night · 30 øre")).toHaveLength(2);
    expect(screen.getByText("Day · 45 øre")).toBeTruthy();
    // No hour picked yet: no override choice.
    expect(screen.queryByRole("radiogroup", { name: s.manual.label })).toBeNull();
  });

  it("previews and saves a switch to cheapest hours", async () => {
    const { client, calls } = server();
    render(Appliance, { props: props(client) });
    await screen.findByText(s.setpoint.cutoff(118));

    await fireEvent.click(screen.getByRole("radio", { name: s.decide.cheapestHours }));

    expect(await screen.findByLabelText(s.hoursPerDay)).toBeTruthy();
    expect(screen.getByLabelText(s.spread.label)).toBeTruthy();
    expect(await screen.findByText(s.warnings.caps_below_total, { exact: false })).toBeTruthy();
    await waitFor(() => {
      const put = calls.find((c) => c.method === "PUT");
      expect(put?.url).toBe("api/ui/settings/appliances/Boiler");
      expect(put?.body).toMatchObject({ name: "Boiler", mode: "cheapest_hours", hours_per_day: 6 });
    });
    const posts = calls.filter((c) => c.url === "api/ui/schedule/preview");
    expect(posts.at(-1)?.body).toMatchObject({ mode: "cheapest_hours", hours_per_day: 6, day: "today" });
    expect(posts.at(-1)?.body).toMatchObject({ name: "Boiler", power_kw: 2, priority: 1 });
    expect(await screen.findByText(s.save.saved)).toBeTruthy();
    // Staggered (PDS-092): hours moved away are explained under the chart.
    expect(await screen.findByText("00:00 moved to avoid overlap with Tank")).toBeTruthy();
  });

  it("saves the power draw and day and night limits", async () => {
    const { client, calls } = server();
    render(Appliance, { props: props(client) });
    await screen.findByText(s.setpoint.cutoff(118));

    const increase = (label: string) =>
      fireEvent.click(screen.getByRole("button", { name: `${strings.ui.stepper.increase} ${label}` }));
    await increase(s.windows.atLeast(s.windows.night));
    await waitFor(() => {
      const put = calls.filter((c) => c.method === "PUT").at(-1);
      expect(put?.body).toMatchObject({ night_min_hours: 1, day_max_hours: null });
    });

    await increase(s.power.draw);
    await waitFor(() => {
      const put = calls.filter((c) => c.method === "PUT").at(-1);
      expect(put?.body).toMatchObject({ night_min_hours: 1, power_kw: 2.1 });
    });
  });

  it("shows tomorrow as not published yet", async () => {
    const { client } = server();
    render(Appliance, { props: props(client) });
    await screen.findByText(s.setpoint.cutoff(118));
    await fireEvent.click(screen.getByRole("tab", { name: s.preview.tomorrow }));
    expect(await screen.findByText(s.preview.notPublished, { exact: false })).toBeTruthy();
  });

  it("says so when the appliance does not exist", async () => {
    const { client } = server();
    render(Appliance, { props: props(client, "Sauna") });
    expect(await screen.findByText(s.notFound("Sauna"))).toBeTruthy();
    expect(screen.getByRole("link", { name: s.toSettings }).getAttribute("href")).toBe("#/settings");
  });

  it("forces a future hour on, lists it and clears it", async () => {
    const { client, calls } = server();
    render(Appliance, { props: props(client) });
    await screen.findByText(s.setpoint.cutoff(118));

    await fireEvent.click(screen.getByRole("button", { name: /^16:00/ }));
    expect(await screen.findByRole("radiogroup", { name: s.manual.label })).toBeTruthy();
    expect(screen.getByRole("radio", { name: s.manual.auto }).getAttribute("aria-checked")).toBe("true");
    await fireEvent.click(screen.getByRole("radio", { name: s.manual.forceOn }));

    await waitFor(() => {
      const put = calls.find((c) => c.method === "PUT" && c.url.startsWith("api/ui/overrides/"));
      expect(put?.url).toBe("api/ui/overrides/Boiler/today/16");
      expect(put?.body).toEqual({ state: "on" });
    });
    // Listed under the chart, marked in the chart, and included in the preview.
    expect(await screen.findByText(s.manual.item("16:00", s.manual.forceOn))).toBeTruthy();
    await waitFor(() => {
      const label = screen.getByRole("button", { name: /^16:00/ }).getAttribute("aria-label");
      expect(label).toContain(strings.ui.hourState.forcedOn);
    });
    await waitFor(() => {
      const post = calls.filter((c) => c.url === "api/ui/schedule/preview").at(-1);
      expect(post?.body).toMatchObject({ overrides: [{ hour: 16, state: "on" }] });
    });

    await fireEvent.click(screen.getByRole("button", { name: s.manual.clearHour("16:00") }));
    await waitFor(() => {
      const put = calls.filter((c) => c.method === "PUT" && c.url.startsWith("api/ui/overrides/")).at(-1);
      expect(put?.body).toEqual({ state: "auto" });
    });
    await waitFor(() => expect(screen.queryByText(s.manual.item("16:00", s.manual.forceOn))).toBeNull());
  });

  it("clears all of the day's forced hours", async () => {
    const { client, calls } = server();
    render(Appliance, { props: props(client) });
    await screen.findByText(s.setpoint.cutoff(118));
    await fireEvent.click(screen.getByRole("button", { name: /^20:00/ }));
    await fireEvent.click(await screen.findByRole("radio", { name: s.manual.forceOff }));
    expect(await screen.findByText(s.manual.item("20:00", s.manual.forceOff))).toBeTruthy();

    await fireEvent.click(screen.getByRole("button", { name: s.manual.clearAll }));
    await waitFor(() => {
      expect(calls.some((c) => c.method === "DELETE" && c.url === "api/ui/overrides/Boiler/today")).toBe(true);
    });
    await waitFor(() => expect(screen.queryByText(s.manual.item("20:00", s.manual.forceOff))).toBeNull());
  });

  // PDS-088: a phone hour column is ~14px wide, so once an hour is picked the
  // panel's previous / next buttons (44px) reach every other hour.
  it("steps the picked hour with the previous and next hour buttons", async () => {
    const { client, calls } = server();
    render(Appliance, { props: props(client) });
    await screen.findByText(s.setpoint.cutoff(118));
    // No hour picked: no stepper.
    expect(screen.queryByRole("button", { name: s.manual.next })).toBeNull();

    await fireEvent.click(screen.getByRole("button", { name: /^22:00/ }));
    expect(await screen.findByRole("heading", { name: s.manual.heading("22:00") })).toBeTruthy();
    const next = screen.getByRole("button", { name: s.manual.next });
    const previous = screen.getByRole("button", { name: s.manual.previous });

    await fireEvent.click(next);
    expect(await screen.findByRole("heading", { name: s.manual.heading("23:00") })).toBeTruthy();
    expect(screen.getByRole("button", { name: /^23:00/ }).getAttribute("aria-pressed")).toBe("true");
    expect((next as HTMLButtonElement).disabled).toBe(true);

    await fireEvent.click(previous);
    await fireEvent.click(previous);
    expect(await screen.findByRole("heading", { name: s.manual.heading("21:00") })).toBeTruthy();
    await fireEvent.click(screen.getByRole("radio", { name: s.manual.forceOn }));
    await waitFor(() => {
      const put = calls.find((c) => c.method === "PUT" && c.url.startsWith("api/ui/overrides/"));
      expect(put?.url).toBe("api/ui/overrides/Boiler/today/21");
    });
  });

  it("does not step before the first hour", async () => {
    const { client } = server();
    render(Appliance, { props: props(client) });
    await screen.findByText(s.setpoint.cutoff(118));
    await fireEvent.click(screen.getByRole("button", { name: /^00:00/ }));
    const previous = await screen.findByRole("button", { name: s.manual.previous });
    expect((previous as HTMLButtonElement).disabled).toBe(true);
  });

  it("does not offer a choice for the current or a past hour", async () => {
    const { client } = server();
    render(Appliance, { props: props(client) });
    await screen.findByText(s.setpoint.cutoff(118));
    await fireEvent.click(screen.getByRole("button", { name: /^10:00/ }));
    expect(await screen.findByText(s.manual.past)).toBeTruthy();
    expect(screen.queryByRole("radiogroup", { name: s.manual.label })).toBeNull();
  });
});
