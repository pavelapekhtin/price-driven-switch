import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/svelte";
import { createClient, type Schemas } from "../api/client";
import { axeViolations } from "../axe";
import { strings } from "../strings";
import Usage from "./Usage.svelte";

const u = strings.usage.capacity;
type Capacity = Schemas["CapacityResponse"];

function capacity(over: Partial<Capacity> = {}): Capacity {
  return {
    month: "2026-12",
    protect: true,
    margin_kw: 0.5,
    tariff_valid_from: "2026-01-01",
    peak_count: 3,
    one_per_day: true,
    peaks: [
      { day: "2026-12-03", start: "2026-12-03T17:00:00+01:00", kw: 9.4, live: false },
      { day: "2026-12-08", start: "2026-12-08T07:00:00+01:00", kw: 9.0, live: false },
      { day: "2026-12-01", start: "2026-12-01T18:00:00+01:00", kw: 8.6, live: false },
    ],
    average_kw: 9.0,
    complete: true,
    step: { index: 3, lower_kw: 5, upper_kw: 10, price_per_month: 415 },
    headroom_up_kw: 1.0,
    headroom_down_kw: 4.0,
    next_step_extra_per_month: 450,
    lower_step_saving_per_month: 225,
    soft_cap_kw: 9.5,
    steps: [],
    ...over,
  };
}

function fakeApi(body: () => Capacity | Response) {
  const fetch = vi.fn(async (input: RequestInfo | URL) => {
    const url = new URL(String(input), "http://x/");
    if (url.pathname !== "/api/ui/capacity") return new Response("{}", { status: 404 });
    const result = body();
    return result instanceof Response ? result : new Response(JSON.stringify(result));
  });
  return { fetch, client: createClient({ fetch: fetch as typeof globalThis.fetch }) };
}

async function card() {
  return screen.findByRole("region", { name: u.title });
}

describe("Usage page, capacity card", () => {
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ["setInterval", "clearInterval"] });
  });

  afterEach(() => {
    cleanup();
    vi.useRealTimers();
  });

  it("shows a skeleton while loading", () => {
    const { client } = fakeApi(() => capacity());
    render(Usage, { props: { client } });
    expect(screen.getByText(u.loading)).toBeTruthy();
  });

  it("shows the step chip, the average, both headrooms and the gauge", async () => {
    const { client } = fakeApi(() => capacity());
    render(Usage, { props: { client } });
    const region = await card();
    await within(region).findByText(u.chip(3, "5-10 kW", 415));
    expect(region.textContent).toContain(u.average("9.0"));
    expect(region.textContent).toContain(u.headroomUp("1.0", 4, 450));
    expect(region.textContent).toContain(u.headroomDown("4.0", 2, 225));
    const gauge = within(region).getByRole("img", { name: u.gaugeLabel("9.0", "5-10 kW") });
    expect(gauge.querySelector<HTMLElement>(".marker")?.style.left).toBe("80%");
    expect(region.textContent).toContain(u.note);
  });

  it("lists the peaks highest first with day, hour range and kW", async () => {
    const { client } = fakeApi(() => capacity());
    render(Usage, { props: { client } });
    const region = await card();
    const list = await within(region).findByRole("list", { name: u.peaksTitle });
    const items = within(list).getAllByRole("listitem").map((li) => li.textContent ?? "");
    expect(items[0]).toContain("Thu 3 Dec, 17:00-18:00");
    expect(items[0]).toContain(u.peakKw("9.4"));
    expect(items[2]).toContain("Tue 1 Dec, 18:00-19:00");
  });

  it("marks the running hour as a projection", async () => {
    const { client } = fakeApi(() =>
      capacity({
        peaks: [
          { day: "2026-12-13", start: "2026-12-13T20:00:00+01:00", kw: 9.8, live: true },
          ...capacity().peaks.slice(0, 2),
        ],
      }),
    );
    render(Usage, { props: { client } });
    const live = await screen.findByText(u.live);
    const item = live.closest("li")!;
    expect(item.classList.contains("live")).toBe(true);
    expect(item.textContent).toContain(u.peakKw("9.8"));
  });

  it("says when the month has fewer peaks than the rule counts", async () => {
    const { client } = fakeApi(() =>
      capacity({ complete: false, peaks: capacity().peaks.slice(0, 2) }),
    );
    render(Usage, { props: { client } });
    expect(await screen.findByText(u.incomplete(2, 3))).toBeTruthy();
  });

  it("describes protection on with its cap, and off with a link to Settings", async () => {
    const on = fakeApi(() => capacity());
    render(Usage, { props: { client: on.client } });
    expect(await screen.findByText(u.protectOn("9.5"))).toBeTruthy();
    cleanup();

    const off = fakeApi(() => capacity({ protect: false }));
    render(Usage, { props: { client: off.client } });
    expect(await screen.findByText(u.protectOff)).toBeTruthy();
    expect(screen.getByRole("link", { name: u.protectLink }).getAttribute("href")).toBe(
      "#/settings",
    );
  });

  it("follows the next tariff table from the response", async () => {
    const { client } = fakeApi(() =>
      capacity({
        tariff_valid_from: "2027-01-01",
        step: { index: 3, lower_kw: 5, upper_kw: 10, price_per_month: 500 },
        next_step_extra_per_month: 520,
      }),
    );
    render(Usage, { props: { client } });
    expect(await screen.findByText(u.chip(3, "5-10 kW", 500))).toBeTruthy();
    expect(screen.getByText(u.headroomUp("1.0", 4, 520))).toBeTruthy();
  });

  it("shows the no-tariff and no-peaks states", async () => {
    const none = fakeApi(() => capacity({ tariff_valid_from: null, step: null, peaks: [] }));
    render(Usage, { props: { client: none.client } });
    expect(await screen.findByText(u.noTariff)).toBeTruthy();
    cleanup();

    const empty = fakeApi(() =>
      capacity({ peaks: [], average_kw: null, step: null, complete: false }),
    );
    render(Usage, { props: { client: empty.client } });
    expect(await screen.findByText(u.noPeaks)).toBeTruthy();
  });

  it("shows a banner with Retry when the fetch fails, and recovers", async () => {
    let fail = true;
    const { client } = fakeApi(() =>
      fail ? new Response("boom", { status: 500 }) : capacity(),
    );
    render(Usage, { props: { client } });
    const retry = await screen.findByRole("button", { name: u.retry });
    expect(screen.getByText(new RegExp(u.loadFailed))).toBeTruthy();
    fail = false;
    await fireEvent.click(retry);
    expect(await screen.findByText(u.chip(3, "5-10 kW", 415))).toBeTruthy();
    expect(screen.queryByRole("button", { name: u.retry })).toBeNull();
  });

  it("refetches every 60 s", async () => {
    const { client, fetch } = fakeApi(() => capacity());
    render(Usage, { props: { client } });
    await card();
    await screen.findByText(u.chip(3, "5-10 kW", 415));
    const before = fetch.mock.calls.length;
    vi.advanceTimersByTime(60_000);
    expect(fetch.mock.calls.length).toBe(before + 1);
  });

  it("has no axe violations", async () => {
    const { client } = fakeApi(() =>
      capacity({
        peaks: [
          { day: "2026-12-13", start: "2026-12-13T20:00:00+01:00", kw: 9.8, live: true },
          ...capacity().peaks.slice(0, 2),
        ],
      }),
    );
    const { container } = render(Usage, { props: { client } });
    await screen.findByText(u.live);
    expect(await axeViolations(container)).toEqual([]);
  });
});

describe("Usage page, history slot", () => {
  afterEach(() => cleanup());

  it("puts the heatmap card after the capacity card", async () => {
    const { client } = fakeApi(() => capacity());
    render(Usage, { props: { client } });
    const regions = await screen.findAllByRole("region");
    const names = regions.map((r) => r.querySelector("h2")?.textContent);
    expect(names.slice(0, 2)).toEqual([u.title, strings.usage.heatmap.title]);
    // The fake serves no history: the history card says so and offers Retry.
    expect(
      await screen.findByRole("button", { name: strings.usage.history.retry }),
    ).toBeTruthy();
  });
});
