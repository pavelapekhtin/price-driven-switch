import { describe, expect, it } from "vitest";
import { formatDay, marginMax, tariffLine } from "./capacitySettings";

describe("marginMax", () => {
  it("is 5 kW without a tariff", () => {
    expect(marginMax(null)).toBe(5);
  });

  it("stays below the lowest step bound", () => {
    expect(marginMax(2)).toBe(1.9);
    expect(marginMax(3.25)).toBe(3.2);
  });

  it("never exceeds 5 kW", () => {
    expect(marginMax(10)).toBe(5);
  });
});

describe("formatDay", () => {
  it("writes an ISO date as day, short month and year", () => {
    expect(formatDay("2027-01-01")).toBe("1 Jan 2027");
    expect(formatDay("2026-12-31")).toBe("31 Dec 2026");
  });
});

describe("tariffLine", () => {
  it("names the tariff in force and the next one", () => {
    expect(
      tariffLine({ tariff_valid_from: "2026-01-01", next_tariff_from: "2027-01-01" }),
    ).toBe("Steps in force since 1 Jan 2026, new table from 1 Jan 2027.");
  });

  it("leaves out the next table when there is none", () => {
    expect(tariffLine({ tariff_valid_from: "2026-01-01", next_tariff_from: null })).toBe(
      "Steps in force since 1 Jan 2026.",
    );
  });

  it("is null without a tariff in force", () => {
    expect(tariffLine({ tariff_valid_from: null, next_tariff_from: "2027-01-01" })).toBeNull();
  });
});
