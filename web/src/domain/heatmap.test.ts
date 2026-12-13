import { describe, expect, it } from "vitest";
import type { Schemas } from "../api/client";
import { strings } from "../strings";
import {
  FALLBACK_BOUNDS,
  binLabels,
  buildGrid,
  coverageText,
  coveredDays,
  detailLine,
  gridMove,
  heatBin,
  heatBounds,
  historyView,
  isUncertain,
  localDate,
  localTime,
  monthBars,
  stepOf,
} from "./heatmap";

type Cell = Schemas["ProfileCellOut"];
type Step = Schemas["CapacityStepOut"];
type Status = Schemas["HistoryStatus"];

const h = strings.usage.heatmap;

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

// BKK's bounds 2/5/10/15/20/25/50/75/100, open top.
const bkk: Step[] = [2, 5, 10, 15, 20, 25, 50, 75, 100, null].map((upper, i, all) => ({
  index: i + 1,
  lower_kw: i === 0 ? 0 : (all[i - 1] as number),
  upper_kw: upper,
  price_per_month: 100 * (i + 1),
}));

describe("heat bins", () => {
  it("take the first four step bounds of the tariff", () => {
    expect(heatBounds(bkk)).toEqual([2, 5, 10, 15]);
    const other = bkk.map((s) => ({
      ...s,
      upper_kw: s.upper_kw === null ? null : s.upper_kw + 1,
      lower_kw: s.lower_kw === 0 ? 0 : s.lower_kw + 1,
    }));
    expect(heatBounds(other)).toEqual([3, 6, 11, 16]);
  });

  it("fall back to 2/5/10/15 without a tariff", () => {
    expect(FALLBACK_BOUNDS).toEqual([2, 5, 10, 15]);
    expect(heatBounds([])).toEqual([2, 5, 10, 15]);
    expect(heatBounds(null)).toEqual([2, 5, 10, 15]);
  });

  it("use fewer bins when the tariff has fewer bounds", () => {
    const two: Step[] = [
      { index: 1, lower_kw: 0, upper_kw: 4, price_per_month: 1 },
      { index: 2, lower_kw: 4, upper_kw: 8, price_per_month: 2 },
      { index: 3, lower_kw: 8, upper_kw: null, price_per_month: 3 },
    ];
    expect(heatBounds(two)).toEqual([4, 8]);
    expect(binLabels([4, 8])).toEqual(["0-4 kW", "4-8 kW", "8+ kW"]);
  });

  it("put a value exactly on a bound in the lower bin", () => {
    const b = [2, 5, 10, 15];
    expect(heatBin(0, b)).toBe(1);
    expect(heatBin(2.0, b)).toBe(1);
    expect(heatBin(2.01, b)).toBe(2);
    expect(heatBin(5.0, b)).toBe(2);
    expect(heatBin(5.1, b)).toBe(3);
    expect(heatBin(10.0, b)).toBe(3);
    expect(heatBin(15.0, b)).toBe(4);
    expect(heatBin(15.1, b)).toBe(5);
    expect(heatBin(40, b)).toBe(5);
  });

  it("are named with their kW range", () => {
    expect(binLabels([2, 5, 10, 15])).toEqual([
      "0-2 kW",
      "2-5 kW",
      "5-10 kW",
      "10-15 kW",
      "15+ kW",
    ]);
  });
});

describe("uncertain cells", () => {
  it("have fewer than 5 readings", () => {
    expect(isUncertain(0)).toBe(true);
    expect(isUncertain(4)).toBe(true);
    expect(isUncertain(5)).toBe(false);
    expect(isUncertain(13)).toBe(false);
  });
});

describe("detail line", () => {
  it("names the hour, the readings and all three values", () => {
    expect(detailLine(1, 18, cell())).toBe(
      "Tue 18:00, 13 readings: typical 3.1 kW, busy 5.2, highest 7.4",
    );
    expect(detailLine(6, 7, cell({ samples: 1 }))).toBe(
      "Sun 07:00, 1 reading: typical 3.1 kW, busy 5.2, highest 7.4",
    );
  });

  it("says when an hour has no readings", () => {
    expect(detailLine(0, 3, null)).toBe("Mon 03:00, no readings");
  });
});

describe("buildGrid", () => {
  const cells = [
    cell({ weekday: 0, hour: 0, p90_kw: 1.5, median_kw: 1.0, max_kw: 2.5 }),
    cell({ weekday: 1, hour: 18, p90_kw: 5.0 }),
    cell({ weekday: 6, hour: 23, p90_kw: 16.25, samples: 3 }),
  ];

  it("lays out 7 weekday rows by 24 hour columns on wide screens", () => {
    const grid = buildGrid(cells, "p90", [2, 5, 10, 15], "wide");
    expect(grid.rows).toHaveLength(7);
    expect(grid.rows.every((r) => r.cells.length === 24)).toBe(true);
    expect(grid.rows.map((r) => r.header)).toEqual(h.weekdays);
    expect(grid.columns).toHaveLength(24);
    // Hour labels every 3 h; the rest are spoken only.
    expect(grid.columns.map((c) => c.label).slice(0, 4)).toEqual(["00", "", "", "03"]);
    expect(grid.columns[1].long).toBe("01:00");

    const tue18 = grid.rows[1].cells[18];
    expect(tue18).toMatchObject({ weekday: 1, hour: 18, value: 5.0, text: "5.0", bin: 2 });
    expect(tue18.uncertain).toBe(false);
    expect(tue18.label).toBe(detailLine(1, 18, cells[1]));

    const sun23 = grid.rows[6].cells[23];
    expect(sun23).toMatchObject({ text: "(16.3)", bin: 5, uncertain: true });
  });

  it("prints an en dash and no bin for an hour with no data", () => {
    const grid = buildGrid(cells, "p90", [2, 5, 10, 15], "wide");
    const empty = grid.rows[2].cells[5];
    expect(empty).toMatchObject({ value: null, text: "–", bin: null, uncertain: false });
    expect(empty.label).toBe("Wed 05:00, no readings");
  });

  it("follows the chosen statistic", () => {
    const typical = buildGrid(cells, "median", [2, 5, 10, 15], "wide");
    expect(typical.rows[0].cells[0]).toMatchObject({ text: "1.0", bin: 1 });
    const highest = buildGrid(cells, "max", [2, 5, 10, 15], "wide");
    expect(highest.rows[0].cells[0]).toMatchObject({ text: "2.5", bin: 2 });
  });

  it("transposes to 24 hour rows by 7 weekday columns on phones", () => {
    const grid = buildGrid(cells, "p90", [2, 5, 10, 15], "narrow");
    expect(grid.rows).toHaveLength(24);
    expect(grid.rows.every((r) => r.cells.length === 7)).toBe(true);
    expect(grid.rows[18].header).toBe("18");
    expect(grid.rows[18].long).toBe("18:00");
    expect(grid.columns.map((c) => c.label)).toEqual(h.weekdayInitials);
    expect(grid.columns.map((c) => c.long)).toEqual(h.weekdaysLong);
    expect(grid.rows[18].cells[1]).toMatchObject({ weekday: 1, hour: 18, text: "5.0" });
    expect(grid.rows[23].cells[6]).toMatchObject({ weekday: 6, hour: 23, uncertain: true });
  });
});

describe("gridMove", () => {
  it("moves with arrows inside the grid and stops at its edges", () => {
    expect(gridMove("ArrowRight", 0, 0, 7, 24)).toEqual([0, 1]);
    expect(gridMove("ArrowLeft", 0, 0, 7, 24)).toEqual([0, 0]);
    expect(gridMove("ArrowDown", 6, 3, 7, 24)).toEqual([6, 3]);
    expect(gridMove("ArrowDown", 2, 3, 7, 24)).toEqual([3, 3]);
    expect(gridMove("ArrowUp", 2, 3, 7, 24)).toEqual([1, 3]);
    expect(gridMove("ArrowRight", 1, 23, 7, 24)).toEqual([1, 23]);
  });

  it("jumps to the row's ends with Home and End", () => {
    expect(gridMove("Home", 4, 10, 7, 24)).toEqual([4, 0]);
    expect(gridMove("End", 4, 10, 7, 24)).toEqual([4, 23]);
  });

  it("ignores other keys", () => {
    expect(gridMove("a", 0, 0, 7, 24)).toBeNull();
  });
});

describe("stepOf", () => {
  it("finds the tariff step, a value on a bound in the lower step", () => {
    expect(stepOf(bkk, 5.0)).toEqual({ index: 2, range: "2-5 kW" });
    expect(stepOf(bkk, 9.1)).toEqual({ index: 3, range: "5-10 kW" });
    expect(stepOf(bkk, 120)).toEqual({ index: 10, range: "100+ kW" });
    expect(stepOf([], 3)).toBeNull();
  });
});

describe("monthBars", () => {
  const months: Schemas["MonthPeaksOut"][] = [
    {
      month: "2026-12",
      mean_top_kw: 9.2,
      realtime_max_kw: 11,
      peaks: [{ start: "2026-12-03T17:00:00+01:00", kw: 9.5 }],
    },
    {
      month: "2026-11",
      mean_top_kw: 5.0,
      realtime_max_kw: null,
      peaks: [{ start: "2026-11-30T18:00:00+01:00", kw: 5.4 }],
    },
    { month: "2025-12", mean_top_kw: 12.4, realtime_max_kw: null, peaks: [] },
  ];

  it("orders months oldest first with bin, label and the current month marked", () => {
    const { bars } = monthBars(months, [2, 5, 10, 15], "2026-12");
    expect(bars.map((b) => b.month)).toEqual(["2025-12", "2026-11", "2026-12"]);
    expect(bars.map((b) => b.bin)).toEqual([4, 2, 3]);
    expect(bars.map((b) => b.short)).toEqual(["Dec", "Nov", "Dec"]);
    expect(bars.map((b) => b.long)).toEqual(["December 2025", "November 2026", "December 2026"]);
    expect(bars.map((b) => b.soFar)).toEqual([false, false, true]);
    expect(bars.map((b) => b.text)).toEqual(["12.4", "5.0", "9.2"]);
    expect(bars[2].top).toBe("Thu 3 Dec 17:00, 9.5 kW");
    expect(bars[0].top).toBeNull();
  });

  it("scales bars to the highest month and draws the bounds inside the scale", () => {
    const { bars, lines, max } = monthBars(months, [2, 5, 10, 15], "2026-12");
    expect(max).toBe(12.4);
    expect(bars[0].pct).toBe(100);
    expect(bars[1].pct).toBeCloseTo((5 / 12.4) * 100);
    expect(lines.map((l) => l.kw)).toEqual([2, 5, 10]);
    expect(lines[1].pct).toBeCloseTo((5 / 12.4) * 100);
  });

  it("handles no months", () => {
    expect(monthBars([], [2, 5, 10, 15], "2026-12")).toEqual({ bars: [], lines: [], max: 0 });
  });
});

describe("history view", () => {
  function status(over: Partial<Status> = {}): Status {
    return {
      recording: true,
      retention_months: 13,
      consumption_hours: 2000,
      appliance_hours: 0,
      realtime_hours: 0,
      first_hour: "2026-10-01T00:00:00+02:00",
      last_hour: "2026-12-13T19:00:00+01:00",
      last_sync_at: "2026-12-13T14:05:00+01:00",
      ...over,
    };
  }

  it("is off when recording is off", () => {
    expect(historyView(status({ recording: false }))).toBe("off");
  });

  it("is loading while the first sync has not finished", () => {
    expect(historyView(status({ consumption_hours: 12, last_sync_at: null }))).toBe("backfill");
  });

  it("is empty when a sync finished with no hours", () => {
    expect(historyView(status({ consumption_hours: 0, first_hour: null, last_hour: null }))).toBe(
      "empty",
    );
  });

  it("is ok otherwise", () => {
    expect(historyView(status())).toBe("ok");
  });

  it("counts the covered days, rounding up", () => {
    expect(coveredDays(status({ consumption_hours: 24 * 3 + 1 }))).toBe(4);
    expect(coveredDays(status({ consumption_hours: 24 }))).toBe(1);
  });

  it("writes the coverage in days, then months", () => {
    expect(coverageText(status({ consumption_hours: 24 * 6 }))).toBe("6 days of hours");
    expect(coverageText(status({ consumption_hours: 24 * 400 }))).toBe("13 months of hours");
    expect(coverageText(status({ consumption_hours: 24 * 45 }))).toBe("1 month of hours");
  });
});

describe("local times from the service", () => {
  it("read the wall clock as the service wrote it", () => {
    expect(localTime("2026-12-13T14:05:31.2+01:00")).toBe("14:05");
    expect(localDate("2026-10-01T00:00:00+02:00")).toBe("1 Oct 2026");
  });
});
