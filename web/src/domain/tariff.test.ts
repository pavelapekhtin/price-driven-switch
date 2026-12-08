import { describe, expect, it } from "vitest";
import type { Schemas } from "../api/client";
import {
  BASE,
  addPeriod,
  duplicateDates,
  isoDate,
  periodState,
  removePeriod,
} from "./tariff";

type Grid = Schemas["GridRentSettings"];

const rates = (day: number, night: number) => ({ day, night });

const grid: Grid = {
  base: { jan_mar: rates(50, 38), apr_dec: rates(59, 47) },
  periods: [
    {
      valid_from: "2026-06-01",
      night_start: 22,
      night_end: 6,
      jan_mar: rates(46, 23),
      apr_dec: rates(46, 23),
    },
    {
      valid_from: "2027-01-01",
      night_start: 20,
      night_end: 8,
      jan_mar: rates(60, 30),
      apr_dec: rates(60, 30),
    },
  ],
};

describe("tariff periods", () => {
  it("formats a local date as YYYY-MM-DD", () => {
    expect(isoDate(new Date(2026, 11, 8, 23, 30))).toBe("2026-12-08");
  });

  it("marks ended periods past, the running one current and later ones future", () => {
    const today = "2026-12-08";
    expect(periodState(grid, BASE, today)).toBe("past");
    expect(periodState(grid, 0, today)).toBe("current");
    expect(periodState(grid, 1, today)).toBe("future");
  });

  it("treats a period that starts today as current and the one before as past", () => {
    expect(periodState(grid, 1, "2027-01-01")).toBe("current");
    expect(periodState(grid, 0, "2027-01-01")).toBe("past");
  });

  it("uses dates, not list order, to find where a period ends", () => {
    const shuffled: Grid = { ...grid, periods: [grid.periods[1], grid.periods[0]] };
    expect(periodState(shuffled, 1, "2026-12-08")).toBe("current");
    expect(periodState(shuffled, 0, "2026-12-08")).toBe("future");
  });

  it("shows a flat layout (no periods) as the current base tariff", () => {
    const flat: Grid = { ...grid, periods: [] };
    expect(periodState(flat, BASE, "2026-12-08")).toBe("current");
  });

  it("adds a period after the latest one, copying its rates and night window", () => {
    const next = addPeriod(grid, "2026-12-08");
    expect(next.periods).toHaveLength(3);
    expect(next.periods[2]).toEqual({ ...grid.periods[1], valid_from: "2027-01-02" });
    expect(grid.periods).toHaveLength(2);
  });

  it("adds the first period from tomorrow with the base rates and 22-06 night", () => {
    const flat: Grid = { ...grid, periods: [] };
    const next = addPeriod(flat, "2026-12-31");
    expect(next.periods).toEqual([
      {
        valid_from: "2027-01-01",
        night_start: 22,
        night_end: 6,
        jan_mar: rates(50, 38),
        apr_dec: rates(59, 47),
      },
    ]);
    expect(next.periods[0].jan_mar).not.toBe(flat.base.jan_mar);
  });

  it("removes a period by index", () => {
    expect(removePeriod(grid, 1).periods).toEqual([grid.periods[0]]);
  });

  it("finds valid-from dates used twice", () => {
    expect(duplicateDates(grid)).toEqual([]);
    const twice: Grid = { ...grid, periods: [grid.periods[0], { ...grid.periods[1], valid_from: "2026-06-01" }] };
    expect(duplicateDates(twice)).toEqual(["2026-06-01"]);
  });
});
