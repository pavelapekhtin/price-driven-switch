import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/svelte";
import { createClient, type Schemas } from "../../api/client";
import { axeViolations } from "../../axe";
import { detailLine } from "../../domain/heatmap";
import { strings } from "../../strings";
import HistorySection from "./HistorySection.svelte";

const hs = strings.usage.history;
const h = strings.usage.heatmap;
const p = strings.usage.peaks;

type Status = Schemas["HistoryStatus"];
type Cell = Schemas["ProfileCellOut"];
type Step = Schemas["CapacityStepOut"];

function status(over: Partial<Status> = {}): Status {
  return {
    recording: true,
    retention_months: 13,
    consumption_hours: 24 * 90,
    appliance_hours: 0,
    realtime_hours: 0,
    first_hour: "2026-09-14T00:00:00+02:00",
    last_hour: "2026-12-13T19:00:00+01:00",
    last_sync_at: "2026-12-13T14:05:00+01:00",
    ...over,
  };
}

function cell(over: Partial<Cell> = {}): Cell {
  return {
    weekday: 1,
    hour: 18,
    samples: 13,
    mean_kw: 3.3,
    median_kw: 3.1,
    p90_kw: 5.2,
    p95_kw: 6.0,
    max_kw: 7.4,
    ...over,
  };
}

const cells: Cell[] = [
  cell(),
  cell({ weekday: 0, hour: 0, median_kw: 0.8, p90_kw: 1.2, max_kw: 2.0 }),
  cell({ weekday: 6, hour: 20, samples: 3, median_kw: 9.0, p90_kw: 11.0, max_kw: 16.0 }),
];

const steps = (bounds: (number | null)[]): Step[] =>
  bounds.map((upper, i) => ({
    index: i + 1,
    lower_kw: i === 0 ? 0 : (bounds[i - 1] as number),
    upper_kw: upper,
    price_per_month: 100 * (i + 1),
  }));

const months: Schemas["MonthPeaksOut"][] = [
  {
    month: "2026-12",
    mean_top_kw: 9.2,
    realtime_max_kw: 11,
    peaks: [{ start: "2026-12-03T17:00:00+01:00", kw: 9.5 }],
  },
  {
    month: "2026-11",
    mean_top_kw: 4.5,
    realtime_max_kw: null,
    peaks: [{ start: "2026-11-30T18:00:00+01:00", kw: 5.4 }],
  },
];

interface Api {
  status?: () => Status | Response;
  profile?: (url: URL) => Schemas["HistoryProfile"] | Response;
  peaks?: () => Schemas["HistoryPeaks"] | Response;
  bounds?: (number | null)[] | "fail";
}

function fakeApi(api: Api = {}) {
  const fetch = vi.fn(async (input: RequestInfo | URL) => {
    const url = new URL(String(input), "http://x/");
    const json = (body: unknown) =>
      body instanceof Response ? body : new Response(JSON.stringify(body));
    switch (url.pathname) {
      case "/api/ui/history/status":
        return json(api.status ? api.status() : status());
      case "/api/ui/history/profile":
        return json(
          api.profile
            ? api.profile(url)
            : {
                series: url.searchParams.get("series"),
                days: Number(url.searchParams.get("days")),
                since: "2026-09-14T20:00:00+02:00",
                cells,
              },
        );
      case "/api/ui/history/peaks":
        return json(api.peaks ? api.peaks() : { months });
      case "/api/ui/capacity":
        if (api.bounds === "fail") return new Response("{}", { status: 500 });
        return json({ steps: steps(api.bounds ?? [2, 5, 10, 15, 20, null]) });
      default:
        return new Response("{}", { status: 404 });
    }
  });
  const calls = (path: string) =>
    fetch.mock.calls
      .map(([input]) => new URL(String(input), "http://x/"))
      .filter((u) => u.pathname === path);
  return { fetch, calls, client: createClient({ fetch: fetch as typeof globalThis.fetch }) };
}

async function grid() {
  return screen.findByRole("grid", { name: h.gridLabel(h.busy, h.whole) });
}

describe("Usage history", () => {
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ["setInterval", "clearInterval", "Date"] });
    vi.setSystemTime(new Date("2026-12-13T20:00:00+01:00"));
  });

  afterEach(() => {
    cleanup();
    vi.useRealTimers();
  });

  it("shows skeleton rows while loading", () => {
    const { client } = fakeApi();
    render(HistorySection, { props: { client, layout: "wide" } });
    expect(screen.getByText(h.loading)).toBeTruthy();
  });

  it("says history is off and links to Settings, with no grid", async () => {
    const { client } = fakeApi({ status: () => status({ recording: false }) });
    render(HistorySection, { props: { client, layout: "wide" } });
    expect(await screen.findByText(hs.off)).toBeTruthy();
    expect(screen.getByRole("link", { name: hs.settingsLink }).getAttribute("href")).toBe(
      "#/settings",
    );
    expect(screen.queryByRole("grid")).toBeNull();
  });

  it("polls the status every 10 s during the first load, then shows the grid", async () => {
    let synced = false;
    const { client, calls } = fakeApi({
      status: () =>
        synced ? status() : status({ consumption_hours: 12, last_sync_at: null, first_hour: null }),
    });
    render(HistorySection, { props: { client, layout: "wide" } });
    expect(await screen.findByText(hs.backfill)).toBeTruthy();
    expect(screen.queryByRole("grid")).toBeNull();
    const before = calls("/api/ui/history/status").length;
    vi.advanceTimersByTime(10_000);
    expect(calls("/api/ui/history/status").length).toBe(before + 1);

    synced = true;
    vi.advanceTimersByTime(10_000);
    await grid();
    const after = calls("/api/ui/history/status").length;
    vi.advanceTimersByTime(30_000);
    expect(calls("/api/ui/history/status").length).toBe(after);
  });

  it("draws the grid with Busy, 90 days and whole home by default", async () => {
    const { client, calls } = fakeApi();
    render(HistorySection, { props: { client, layout: "wide" } });
    const g = await grid();
    expect(within(g).getAllByRole("row")).toHaveLength(8); // header + 7 weekdays
    const query = calls("/api/ui/history/profile")[0].searchParams;
    expect(query.get("series")).toBe("whole");
    expect(query.get("days")).toBe("90");
    expect(screen.getByRole("radio", { name: h.busy }).getAttribute("aria-checked")).toBe("true");
    expect(screen.getByRole("radio", { name: h.days90 }).getAttribute("aria-checked")).toBe("true");
    expect(screen.getByRole("radio", { name: h.whole }).getAttribute("aria-checked")).toBe("true");

    const tue18 = within(g).getByRole("button", { name: detailLine(1, 18, cells[0]) });
    expect(tue18.textContent?.trim()).toBe("5.2");
    expect(tue18.dataset.bin).toBe("3");

    const empty = within(g).getByRole("button", { name: "Wed 05:00, no readings" });
    expect(empty.textContent?.trim()).toBe("–");
    expect(empty.dataset.bin).toBeUndefined();
  });

  it("marks cells with few readings with parentheses and a dashed border, not a lighter fill", async () => {
    const { client } = fakeApi();
    render(HistorySection, { props: { client, layout: "wide" } });
    const g = await grid();
    const sun20 = within(g).getByRole("button", { name: detailLine(6, 20, cells[2]) });
    expect(sun20.textContent?.trim()).toBe("(11.0)");
    expect(sun20.classList.contains("uncertain")).toBe(true);
    expect(sun20.dataset.bin).toBe("4");
    const legend = screen.getByRole("list", { name: h.legendTitle });
    expect(within(legend).getByText(h.fewReadings)).toBeTruthy();
  });

  it("names the five bins from the tariff in the legend", async () => {
    const { client } = fakeApi({ bounds: [3, 6, 11, 16, null] });
    render(HistorySection, { props: { client, layout: "wide" } });
    await grid();
    const legend = screen.getByRole("list", { name: h.legendTitle });
    const items = within(legend).getAllByRole("listitem").map((li) => li.textContent?.trim());
    expect(items.slice(0, 5)).toEqual(["0-3 kW", "3-6 kW", "6-11 kW", "11-16 kW", "16+ kW"]);
  });

  it("falls back to 2/5/10/15 when the capacity call fails", async () => {
    const { client } = fakeApi({ bounds: "fail" });
    render(HistorySection, { props: { client, layout: "wide" } });
    await grid();
    const legend = screen.getByRole("list", { name: h.legendTitle });
    expect(within(legend).getAllByRole("listitem")[4].textContent?.trim()).toBe("15+ kW");
  });

  it("switches the statistic without refetching, and refetches for window and series", async () => {
    const { client, calls } = fakeApi();
    render(HistorySection, { props: { client, layout: "wide" } });
    let g = await grid();
    await fireEvent.click(screen.getByRole("radio", { name: h.typical }));
    g = await screen.findByRole("grid", { name: h.gridLabel(h.typical, h.whole) });
    expect(within(g).getByRole("button", { name: detailLine(1, 18, cells[0]) }).textContent?.trim()).toBe(
      "3.1",
    );
    expect(calls("/api/ui/history/profile")).toHaveLength(1);

    await fireEvent.click(screen.getByRole("radio", { name: h.days30 }));
    await vi.waitFor(() => expect(calls("/api/ui/history/profile")).toHaveLength(2));
    expect(calls("/api/ui/history/profile")[1].searchParams.get("days")).toBe("30");

    await fireEvent.click(screen.getByRole("radio", { name: h.months12 }));
    await vi.waitFor(() => expect(calls("/api/ui/history/profile")).toHaveLength(3));
    expect(calls("/api/ui/history/profile")[2].searchParams.get("days")).toBe("365");

    await fireEvent.click(screen.getByRole("radio", { name: h.baseline }));
    await vi.waitFor(() => expect(calls("/api/ui/history/profile")).toHaveLength(4));
    expect(calls("/api/ui/history/profile")[3].searchParams.get("series")).toBe("baseline");
  });

  it("selects a cell to show its detail line, and moves with the arrow keys", async () => {
    const { client } = fakeApi();
    render(HistorySection, { props: { client, layout: "wide" } });
    const g = await grid();
    const buttons = within(g).getAllByRole("button");
    expect(buttons.filter((b) => b.tabIndex === 0)).toHaveLength(1);
    expect(screen.getByText(h.pick)).toBeTruthy();

    const tue18 = within(g).getByRole("button", { name: detailLine(1, 18, cells[0]) });
    await fireEvent.click(tue18);
    expect(screen.getByText(detailLine(1, 18, cells[0]), { selector: "p" })).toBeTruthy();
    expect(tue18.tabIndex).toBe(0);
    expect(tue18.getAttribute("aria-pressed")).toBe("true");

    await fireEvent.keyDown(tue18, { key: "ArrowRight" });
    const tue19 = within(g).getByRole("button", { name: "Tue 19:00, no readings" });
    expect(document.activeElement).toBe(tue19);
    expect(tue19.tabIndex).toBe(0);
    expect(tue18.tabIndex).toBe(-1);

    await fireEvent.keyDown(tue19, { key: "ArrowDown" });
    expect(document.activeElement).toBe(
      within(g).getByRole("button", { name: "Wed 19:00, no readings" }),
    );
    expect(buttons.filter((b) => b.tabIndex === 0)).toHaveLength(1);
  });

  it("transposes the grid on phones: 24 hour rows by 7 weekdays", async () => {
    const { client } = fakeApi();
    render(HistorySection, { props: { client, layout: "narrow" } });
    const g = await grid();
    const rows = within(g).getAllByRole("row");
    expect(rows).toHaveLength(25);
    expect(within(rows[0]).getAllByRole("columnheader")).toHaveLength(8);
    expect(within(rows[19]).getByRole("rowheader").textContent).toContain("18");
    expect(
      within(rows[19]).getByRole("button", { name: detailLine(1, 18, cells[0]) }),
    ).toBeTruthy();
  });

  it("warns when there are fewer than 7 days of data", async () => {
    const { client } = fakeApi({ status: () => status({ consumption_hours: 24 * 3 }) });
    render(HistorySection, { props: { client, layout: "wide" } });
    expect(await screen.findByText(hs.fewDays(3), { exact: false })).toBeTruthy();
    await grid();
  });

  it("shows a banner with Retry when the status fails, and recovers", async () => {
    let fail = true;
    const { client } = fakeApi({
      status: () => (fail ? new Response("boom", { status: 500 }) : status()),
    });
    render(HistorySection, { props: { client, layout: "wide" } });
    const retry = await screen.findByRole("button", { name: hs.retry });
    fail = false;
    await fireEvent.click(retry);
    await grid();
    expect(screen.queryByRole("button", { name: hs.retry })).toBeNull();
  });

  it("shows a banner with Retry when the profile fails", async () => {
    const { client, calls } = fakeApi({ profile: () => new Response("boom", { status: 500 }) });
    render(HistorySection, { props: { client, layout: "wide" } });
    const retry = await screen.findByRole("button", { name: h.retry });
    expect(screen.getByText(h.loadFailed, { exact: false })).toBeTruthy();
    expect(screen.queryByRole("grid")).toBeNull();
    await fireEvent.click(retry);
    await vi.waitFor(() => expect(calls("/api/ui/history/profile")).toHaveLength(2));
  });

  it("shows monthly peaks as bars and a table, with the current month so far", async () => {
    const { client } = fakeApi();
    render(HistorySection, { props: { client, layout: "wide" } });
    const card = await screen.findByRole("region", { name: p.title });
    const chart = await within(card).findByRole("img", { name: p.chartLabel(2) });
    const bars = chart.querySelectorAll<HTMLElement>(".bar");
    expect([...bars].map((b) => b.dataset.bin)).toEqual(["2", "3"]);
    expect(chart.textContent).toContain(p.soFar);
    expect(chart.querySelectorAll(".line")).toHaveLength(2); // 2 and 5 kW under 9.2

    const table = within(card).getByRole("table");
    const rows = within(table).getAllByRole("row").slice(1);
    expect(rows[0].textContent).toContain("November 2026");
    expect(rows[0].textContent).toContain(p.kw("4.5"));
    expect(rows[0].textContent).toContain(p.stepChip(2, "2-5 kW"));
    expect(rows[1].textContent).toContain(p.soFar);
    expect(rows[1].textContent).toContain("Thu 3 Dec 17:00, 9.5 kW");
  });

  it("shows the history status line", async () => {
    const { client } = fakeApi();
    render(HistorySection, { props: { client, layout: "wide" } });
    const line = await screen.findByText(new RegExp(hs.recordingOn));
    expect(line.textContent).toContain("2 months of hours");
    expect(line.textContent).toContain(hs.synced("14:05"));
    expect(line.textContent).toContain(hs.firstHour("14 Sep 2026"));
  });

  it("has no axe violations, wide and narrow", async () => {
    for (const layout of ["wide", "narrow"] as const) {
      const { client } = fakeApi();
      const { container } = render(HistorySection, { props: { client, layout } });
      await grid();
      await screen.findByRole("table");
      expect(await axeViolations(container)).toEqual([]);
      cleanup();
    }
  });
});
