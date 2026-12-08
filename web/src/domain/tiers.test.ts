import { describe, expect, it } from "vitest";
import { cheaperCount, tiersFor } from "./tiers";

const range = (n: number, from: number) =>
  Array.from({ length: n }, (_, i) => from + i);

describe("tiersFor", () => {
  it("splits 24 distinct prices into thirds of eight", () => {
    const tiers = tiersFor(range(24, 100));
    expect(tiers.slice(0, 8)).toEqual(Array(8).fill("cheap"));
    expect(tiers.slice(8, 16)).toEqual(Array(8).fill("normal"));
    expect(tiers.slice(16)).toEqual(Array(8).fill("expensive"));
  });

  it("follows the price, not the hour order", () => {
    expect(tiersFor([50, 10, 30])).toEqual(["expensive", "cheap", "normal"]);
  });

  it("gives tied prices the same tier", () => {
    // Ten hours tied at 10 straddle the edge of the cheap third (eight hours).
    const tiers = tiersFor([...Array(10).fill(10), ...range(14, 20)]);
    expect(tiers.slice(0, 10)).toEqual(Array(10).fill("cheap"));
    expect(tiers.slice(10, 16)).toEqual(Array(6).fill("normal"));
    expect(tiers.slice(16)).toEqual(Array(8).fill("expensive"));
  });

  it("puts a tie that starts inside the cheap third in cheap", () => {
    // 5 distinct, then 10 tied at 50 (ranks 5-14), then 9 distinct.
    const tiers = tiersFor([...range(5, 0), ...Array(10).fill(50), ...range(9, 100)]);
    expect(tiers.slice(0, 15)).toEqual(Array(15).fill("cheap"));
    expect(tiers[15]).toBe("normal");
    expect(tiers.slice(16)).toEqual(Array(8).fill("expensive"));
  });

  it("puts a tie that ends inside the expensive third in expensive", () => {
    const tiers = tiersFor([...range(9, 0), ...Array(10).fill(50), ...range(5, 100)]);
    expect(tiers.slice(0, 8)).toEqual(Array(8).fill("cheap"));
    expect(tiers[8]).toBe("normal");
    expect(tiers.slice(9)).toEqual(Array(15).fill("expensive"));
  });

  it("marks a tie that reaches into both outer thirds normal", () => {
    expect(tiersFor([1, 5, 5, 5, 9])).toEqual([
      "cheap",
      "normal",
      "normal",
      "normal",
      "expensive",
    ]);
  });

  it("splits a two-level day (fixed energy price, grid step) into cheap and expensive", () => {
    const totals = range(24, 0).map((h) => (h < 6 || h >= 22 ? 70 : 90));
    expect(tiersFor(totals)).toEqual(
      totals.map((t) => (t === 70 ? "cheap" : "expensive")),
    );
  });

  it("marks a flat day normal throughout", () => {
    expect(tiersFor(Array(24).fill(50))).toEqual(Array(24).fill("normal"));
  });

  it("treats prices equal to 0.01 øre as ties", () => {
    expect(tiersFor([50, 50.0000001, 50])).toEqual(["normal", "normal", "normal"]);
  });

  it("returns an empty list for no prices", () => {
    expect(tiersFor([])).toEqual([]);
  });
});

describe("cheaperCount", () => {
  it("counts hours strictly cheaper than the given hour", () => {
    expect(cheaperCount([30, 10, 20, 10], 0)).toBe(3);
    expect(cheaperCount([30, 10, 20, 10], 2)).toBe(2);
    expect(cheaperCount([30, 10, 20, 10], 1)).toBe(0);
  });
});
