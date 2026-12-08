import { describe, expect, it } from "vitest";
import { currentHourIndex } from "./currentHour";

// vite.config.ts pins TZ=Europe/Oslo for Vitest, so the naive local start
// times the API sends parse the way they do in a Norwegian browser.

const pad = (n: number) => String(n).padStart(2, "0");
const rows = (day: string, clock: number[]) =>
  clock.map((h, i) => ({ hour: i, start: `${day}T${pad(h)}:00:00` }));
const range = (from: number, to: number) => Array.from({ length: to - from }, (_, i) => from + i);

// 2026-10-25: clocks fall back 03:00 CEST -> 02:00 CET, so 02:00 comes twice.
const fallBack = rows("2026-10-25", [0, 1, 2, 2, ...range(3, 24)]);
// 2026-03-29: clocks spring forward 02:00 CET -> 03:00 CEST, so there is no 02:00.
const springForward = rows("2026-03-29", [0, 1, ...range(3, 24)]);
const ordinary = rows("2026-12-08", range(0, 24));

describe("currentHourIndex", () => {
  it("runs under Europe/Oslo", () => {
    expect(new Date("2026-12-08T12:00:00").getTimezoneOffset()).toBe(-60);
    expect(new Date("2026-07-08T12:00:00").getTimezoneOffset()).toBe(-120);
  });

  it("matches the clock hour on an ordinary day", () => {
    expect(ordinary).toHaveLength(24);
    expect(currentHourIndex(ordinary, new Date("2026-12-08T00:00:00"))).toBe(0);
    expect(currentHourIndex(ordinary, new Date("2026-12-08T17:42:00"))).toBe(17);
    expect(currentHourIndex(ordinary, new Date("2026-12-08T23:59:59"))).toBe(23);
  });

  it("is null outside the day and for an empty list", () => {
    expect(currentHourIndex(ordinary, new Date("2026-12-07T23:59:00"))).toBeNull();
    expect(currentHourIndex(ordinary, new Date("2026-12-09T00:00:00"))).toBeNull();
    expect(currentHourIndex([], new Date("2026-12-08T12:00:00"))).toBeNull();
  });

  it("walks all 25 positions of the fall-back day", () => {
    expect(fallBack).toHaveLength(25);
    // 00:00 CEST is 22:00 UTC the day before; each position is one real hour.
    for (let i = 0; i < 25; i++) {
      const now = new Date(Date.UTC(2026, 9, 24, 22 + i, 30));
      expect(currentHourIndex(fallBack, now)).toBe(i);
    }
  });

  it("tells the two 02:00 hours apart", () => {
    expect(currentHourIndex(fallBack, new Date("2026-10-25T00:15:00Z"))).toBe(2); // 02:15 CEST
    expect(currentHourIndex(fallBack, new Date("2026-10-25T01:15:00Z"))).toBe(3); // 02:15 CET
    expect(currentHourIndex(fallBack, new Date("2026-10-25T02:15:00Z"))).toBe(4); // 03:15 CET
    expect(currentHourIndex(fallBack, new Date("2026-10-25T22:59:00Z"))).toBe(24); // 23:59 CET
  });

  it("walks all 23 positions of the spring-forward day", () => {
    expect(springForward).toHaveLength(23);
    // 00:00 CET is 23:00 UTC the day before.
    for (let i = 0; i < 23; i++) {
      const now = new Date(Date.UTC(2026, 2, 28, 23 + i, 30));
      expect(currentHourIndex(springForward, now)).toBe(i);
    }
    expect(currentHourIndex(springForward, new Date("2026-03-29T03:10:00"))).toBe(2);
    expect(currentHourIndex(springForward, new Date("2026-03-29T23:10:00"))).toBe(22);
  });

  it("accepts start times that carry an offset", () => {
    const withOffset = [
      { start: "2026-10-25T02:00:00+02:00" },
      { start: "2026-10-25T02:00:00+01:00" },
    ];
    expect(currentHourIndex(withOffset, new Date("2026-10-25T01:30:00Z"))).toBe(1);
  });
});
