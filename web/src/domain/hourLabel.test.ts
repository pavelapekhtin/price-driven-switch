import { describe, expect, it } from "vitest";
import { applianceState, hourLabel } from "./hourLabel";

describe("applianceState", () => {
  it("reads plain on and off", () => {
    expect(applianceState({ name: "A", hours: [true, false] }, 0)).toBe("on");
    expect(applianceState({ name: "A", hours: [true, false] }, 1)).toBe("off");
  });

  it("reports forced hours", () => {
    const row = { name: "A", hours: [true, false], forced: ["on", "off"] as const };
    expect(applianceState(row, 0)).toBe("forcedOn");
    expect(applianceState(row, 1)).toBe("forcedOff");
  });
});

describe("hourLabel", () => {
  it("names the hour, price, tier and the single appliance's state", () => {
    expect(
      hourLabel({
        hour: 14,
        total: 113.6,
        tier: "normal",
        appliances: [{ name: "Heater", hours: Array(24).fill(true) }],
      }),
    ).toBe("14:00, 114 øre per kWh, normal, on");
  });

  it("names each appliance when there are several", () => {
    expect(
      hourLabel({
        hour: 3,
        total: 40,
        tier: "cheap",
        appliances: [
          { name: "Heater", hours: Array(24).fill(true) },
          { name: "Boiler", hours: Array(24).fill(false), forced: Array(24).fill("off") },
        ],
      }),
    ).toBe("03:00, 40 øre per kWh, cheap, Heater on, Boiler forced off");
  });

  it("marks the current hour and appends a hint", () => {
    expect(
      hourLabel({
        hour: 9,
        total: 200,
        tier: "expensive",
        appliances: [],
        now: true,
        hint: "Tap to change.",
      }),
    ).toBe("09:00, 200 øre per kWh, expensive, now. Tap to change.");
  });
});
