import { describe, expect, it } from "vitest";
import { joinRuns } from "./runs";

describe("joinRuns", () => {
  it("joins consecutive on-hours into one run", () => {
    expect(joinRuns([false, true, true, true, false, false])).toEqual([
      { on: false, start: 0, end: 1 },
      { on: true, start: 1, end: 4 },
      { on: false, start: 4, end: 6 },
    ]);
  });

  it("returns a single run when every hour has the same state", () => {
    expect(joinRuns(Array(24).fill(true))).toEqual([{ on: true, start: 0, end: 24 }]);
    expect(joinRuns(Array(24).fill(false))).toEqual([{ on: false, start: 0, end: 24 }]);
  });

  it("keeps lone on-hours as their own runs", () => {
    expect(joinRuns([true, false, true])).toEqual([
      { on: true, start: 0, end: 1 },
      { on: false, start: 1, end: 2 },
      { on: true, start: 2, end: 3 },
    ]);
  });

  it("does not wrap a run across midnight", () => {
    const runs = joinRuns([true, false, false, true]);
    expect(runs[0]).toEqual({ on: true, start: 0, end: 1 });
    expect(runs.at(-1)).toEqual({ on: true, start: 3, end: 4 });
  });

  it("returns no runs for no hours", () => {
    expect(joinRuns([])).toEqual([]);
  });
});
