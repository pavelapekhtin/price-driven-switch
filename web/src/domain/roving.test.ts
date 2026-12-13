import { describe, expect, it } from "vitest";
import { rovingTarget, stepHour } from "./roving";

describe("rovingTarget", () => {
  it("moves one hour with the arrow keys and stops at the ends", () => {
    expect(rovingTarget("ArrowRight", 5, 24)).toBe(6);
    expect(rovingTarget("ArrowLeft", 5, 24)).toBe(4);
    expect(rovingTarget("ArrowRight", 23, 24)).toBe(23);
    expect(rovingTarget("ArrowLeft", 0, 24)).toBe(0);
  });

  it("jumps to the first and last position with Home and End", () => {
    expect(rovingTarget("Home", 9, 24)).toBe(0);
    expect(rovingTarget("End", 9, 24)).toBe(23);
  });

  it("uses the list length on 23- and 25-hour days", () => {
    expect(rovingTarget("End", 0, 23)).toBe(22);
    expect(rovingTarget("End", 0, 25)).toBe(24);
    expect(rovingTarget("ArrowRight", 23, 25)).toBe(24);
  });

  it("ignores other keys", () => {
    expect(rovingTarget("Enter", 3, 24)).toBeNull();
    expect(rovingTarget("ArrowUp", 3, 24)).toBeNull();
  });
});

describe("stepHour", () => {
  it("returns the neighbouring position or null past the ends", () => {
    expect(stepHour(5, 1, 24)).toBe(6);
    expect(stepHour(5, -1, 24)).toBe(4);
    expect(stepHour(0, -1, 24)).toBeNull();
    expect(stepHour(23, 1, 24)).toBeNull();
    expect(stepHour(23, 1, 25)).toBe(24);
    expect(stepHour(22, 1, 23)).toBeNull();
  });
});
