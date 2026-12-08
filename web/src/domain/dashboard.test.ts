import { describe, expect, it } from "vitest";
import {
  clockOf,
  gridWindows,
  limitText,
  nextCheapHour,
  powerState,
  pricesDue,
  untilText,
} from "./dashboard";

describe("clockOf", () => {
  it("reads the wall-clock time from an ISO string, with or without offset", () => {
    expect(clockOf("2026-12-08T17:00:00")).toBe("17:00");
    expect(clockOf("2026-12-08T07:05:31.123+01:00")).toBe("07:05");
    expect(clockOf(null)).toBeNull();
    expect(clockOf("garbage")).toBeNull();
  });
});

describe("nextCheapHour", () => {
  const totals = [10, 10, 50, 50, 90, 90, 10, 50, 90];
  it("finds the first cheap hour after now", () => {
    expect(nextCheapHour(totals, 2)).toBe(6);
  });
  it("is null when no cheap hour is left in the day", () => {
    expect(nextCheapHour(totals, 6)).toBeNull();
  });
});

describe("untilText", () => {
  it("says on or off until the next change", () => {
    expect(untilText(true, "2026-12-08T17:00:00", "2026-12-08")).toBe("On until 17:00");
    expect(untilText(false, "2026-12-08T20:00:00", "2026-12-08")).toBe("Off until 20:00");
  });
  it("names tomorrow when the change is on the next day", () => {
    expect(untilText(false, "2026-12-09T02:00:00", "2026-12-08")).toBe(
      "Off until tomorrow 02:00",
    );
  });
  it("covers a state that does not change", () => {
    expect(untilText(true, null, "2026-12-08")).toBe("On for the rest of the day");
  });
});

describe("limitText", () => {
  it("shows the øre cutoff in price-limit mode", () => {
    expect(
      limitText({ mode: "price_limit", cutoff: 94.6, setpoint: 0.4, hours_per_day: null }),
    ).toBe("Limit 95 øre");
  });
  it("falls back to the share of the range without a cutoff", () => {
    expect(
      limitText({ mode: "price_limit", cutoff: null, setpoint: 0.4, hours_per_day: null }),
    ).toBe("Limit 40% of range");
  });
  it("shows the hour count in cheapest-hours mode", () => {
    expect(
      limitText({ mode: "cheapest_hours", cutoff: null, setpoint: 0.5, hours_per_day: 6 }),
    ).toBe("6 cheapest hours");
  });
});

describe("gridWindows", () => {
  it("labels day and night with their grid rate", () => {
    const hours = [
      { night: true, grid_rent: 30.2 },
      { night: false, grid_rent: 45 },
    ];
    expect(gridWindows(hours)).toEqual({ day: "Day · 45 øre", night: "Night · 30 øre" });
  });
});

describe("pricesDue", () => {
  const at = (s: string) => new Date(s);
  it("refetches when the hour changes", () => {
    expect(pricesDue(at("2026-12-08T10:59:00"), at("2026-12-08T11:00:05"), true)).toBe(true);
    expect(pricesDue(at("2026-12-08T10:01:00"), at("2026-12-08T10:59:00"), true)).toBe(false);
  });
  it("re-checks after 13:30 until tomorrow is published", () => {
    expect(pricesDue(at("2026-12-08T13:20:00"), at("2026-12-08T13:31:00"), false)).toBe(true);
    expect(pricesDue(at("2026-12-08T13:31:00"), at("2026-12-08T13:33:00"), false)).toBe(false);
    expect(pricesDue(at("2026-12-08T13:31:00"), at("2026-12-08T13:36:30"), false)).toBe(true);
    expect(pricesDue(at("2026-12-08T13:31:00"), at("2026-12-08T13:36:30"), true)).toBe(false);
  });
  it("does not re-check before 13:30", () => {
    expect(pricesDue(at("2026-12-08T12:01:00"), at("2026-12-08T12:30:00"), false)).toBe(false);
  });
  it("refetches when 02:00 comes round a second time as clocks fall back", () => {
    // 02:59 CEST -> 02:00 CET on 2026-10-25 (Vitest runs under Europe/Oslo).
    expect(pricesDue(at("2026-10-25T00:59:00Z"), at("2026-10-25T01:00:05Z"), true)).toBe(true);
  });
});

describe("powerState", () => {
  const power = {
    budget_kw: 10,
    headroom_w: 4000,
    power_w: 6000,
    limiting_enabled: true,
    last_limiting_event: null,
  };
  it("is off when limiting is disabled", () => {
    expect(powerState({ ...power, limiting_enabled: false }, true, 0)).toBe("disabled");
  });
  it("is paused without a live reading", () => {
    expect(powerState({ ...power, power_w: null }, true, 0)).toBe("paused");
    expect(powerState(power, false, 0)).toBe("paused");
  });
  it("is limiting while appliances are held off", () => {
    expect(powerState(power, true, 2)).toBe("limiting");
  });
  it("is within budget otherwise", () => {
    expect(powerState(power, true, 0)).toBe("ok");
  });
});
