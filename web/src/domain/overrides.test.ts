import { describe, expect, it } from "vitest";
import { strings } from "../strings";
import { canOverride, choiceOf, forcedRow, overrideText } from "./overrides";

const s = strings.appliance.manual;
const list = [
  { hour: 3, state: "off" as const },
  { hour: 16, state: "on" as const },
];

describe("forcedRow", () => {
  it("marks forced positions and leaves the rest to the schedule", () => {
    const row = forcedRow(list, 24);
    expect(row).toHaveLength(24);
    expect(row[3]).toBe("off");
    expect(row[16]).toBe("on");
    expect(row.filter((f) => f === null)).toHaveLength(22);
  });

  it("ignores positions past the day", () => {
    expect(forcedRow([{ hour: 24, state: "on" }], 23)).toEqual(Array(23).fill(null));
  });
});

describe("choiceOf", () => {
  it("is the forced state, or auto", () => {
    expect(choiceOf(list, 16)).toBe("on");
    expect(choiceOf(list, 3)).toBe("off");
    expect(choiceOf(list, 4)).toBe("auto");
  });
});

describe("canOverride", () => {
  it("allows only hours after the current one today", () => {
    expect(canOverride("today", 15, 14)).toBe(true);
    expect(canOverride("today", 14, 14)).toBe(false);
    expect(canOverride("today", 2, 14)).toBe(false);
  });

  it("allows every hour tomorrow", () => {
    expect(canOverride("tomorrow", 0, 14)).toBe(true);
  });
});

describe("overrideText", () => {
  it("names the hour and the forced state in words", () => {
    expect(overrideText({ hour: 16, state: "on" })).toBe(s.item("16:00", s.forceOn));
    expect(overrideText({ hour: 3, state: "off" })).toBe(s.item("03:00", s.forceOff));
  });
});
