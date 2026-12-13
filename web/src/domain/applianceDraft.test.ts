import { describe, expect, it } from "vitest";
import {
  NO_CAP,
  capFromStepper,
  capToStepper,
  movedLines,
  previewRequest,
  setWindowLimit,
  stateLine,
  summaryText,
  windowLabels,
  withMode,
  type Appliance,
} from "./applianceDraft";

const boiler: Appliance = {
  name: "Boiler",
  mode: "price_limit",
  setpoint: 0.5,
  hours_per_day: null,
  spread: 0.5,
  day_min_hours: 0,
  day_max_hours: null,
  night_min_hours: 0,
  night_max_hours: null,
  power_kw: 2,
  priority: 1,
};

describe("previewRequest", () => {
  it("sends the mode fields, the day, and name, power and priority for the joint schedule", () => {
    expect(previewRequest(boiler, "tomorrow")).toEqual({
      name: "Boiler",
      power_kw: 2,
      priority: 1,
      mode: "price_limit",
      setpoint: 0.5,
      hours_per_day: null,
      spread: 0.5,
      day_min_hours: 0,
      day_max_hours: null,
      night_min_hours: 0,
      night_max_hours: null,
      day: "tomorrow",
      overrides: [],
    });
  });

  it("sends the day's manual overrides", () => {
    const overrides = [{ hour: 5, state: "on" as const }];
    expect(previewRequest(boiler, "today", overrides).overrides).toEqual(overrides);
  });
});

describe("withMode", () => {
  it("gives cheapest hours a default hours per day", () => {
    const next = withMode(boiler, "cheapest_hours");
    expect(next.mode).toBe("cheapest_hours");
    expect(next.hours_per_day).toBe(6);
  });

  it("keeps an existing hours per day", () => {
    const next = withMode({ ...boiler, hours_per_day: 3 }, "cheapest_hours");
    expect(next.hours_per_day).toBe(3);
  });
});

describe("window caps", () => {
  it("shows no cap as 12 and stores 12 as no cap", () => {
    expect(NO_CAP).toBe(12);
    expect(capToStepper(null)).toBe(12);
    expect(capToStepper(5)).toBe(5);
    expect(capFromStepper(12)).toBeNull();
    expect(capFromStepper(4)).toBe(4);
  });

  it("raises the cap when the minimum passes it", () => {
    const capped = { ...boiler, day_max_hours: 3 };
    const next = setWindowLimit(capped, "day", "min", 5);
    expect(next.day_min_hours).toBe(5);
    expect(next.day_max_hours).toBe(5);
  });

  it("lowers the minimum when the cap drops below it", () => {
    const floored = { ...boiler, night_min_hours: 6 };
    const next = setWindowLimit(floored, "night", "max", 4);
    expect(next.night_max_hours).toBe(4);
    expect(next.night_min_hours).toBe(4);
  });

  it("clears the cap at 12", () => {
    const next = setWindowLimit({ ...boiler, day_max_hours: 8 }, "day", "max", 12);
    expect(next.day_max_hours).toBeNull();
  });
});

describe("summaryText", () => {
  it("reads hours, averages and the longest break", () => {
    expect(
      summaryText({
        hours_on: 12,
        average_on_price: 84.4,
        day_average_price: 108.2,
        longest_break: 7,
      }),
    ).toBe("On 12 h · average 84 øre/kWh (whole day 108) · longest break 7 h");
  });

  it("leaves out the average when nothing is on", () => {
    expect(
      summaryText({
        hours_on: 0,
        average_on_price: null,
        day_average_price: 100,
        longest_break: 24,
      }),
    ).toBe("On 0 h · longest break 24 h");
  });
});

describe("stateLine", () => {
  it("says on until the next change", () => {
    expect(
      stateLine({ on: true, price_on: true, reason: "within_limit", next_change: "2026-12-08T17:00:00" }),
    ).toEqual({ pill: "on", text: "On until 17:00" });
  });

  it("says held off when power limiting keeps it off", () => {
    expect(
      stateLine({ on: false, price_on: true, reason: "held_off", next_change: null }),
    ).toEqual({ pill: "held", text: "Held off by the power limit" });
  });

  it("says off for the rest of the day without a next change", () => {
    expect(
      stateLine({ on: false, price_on: false, reason: "above_limit", next_change: null }),
    ).toEqual({ pill: "off", text: "Off for the rest of the day" });
  });
});

describe("windowLabels", () => {
  it("names each window with its grid rate", () => {
    const hours = Array.from({ length: 24 }, (_, h) => ({
      night: h < 8 || h >= 20,
      grid_rent: h < 8 || h >= 20 ? 30.2 : 45.6,
    }));
    expect(windowLabels(hours)).toEqual({ day: "Day · 46 øre", night: "Night · 30 øre" });
  });
});

describe("movedLines", () => {
  it("is empty when nothing moved", () => {
    expect(movedLines([])).toEqual([]);
  });

  it("groups hours by the appliances they avoided", () => {
    expect(
      movedLines([
        { hour: 0, avoided: ["Boiler 1"] },
        { hour: 1, avoided: ["Boiler 1"] },
        { hour: 5, avoided: ["Boiler 1", "Floor"] },
        { hour: 7, avoided: [] },
      ]),
    ).toEqual([
      "00:00, 01:00 moved to avoid overlap with Boiler 1",
      "05:00 moved to avoid overlap with Boiler 1, Floor",
      "07:00 moved to avoid overlap",
    ]);
  });
});
