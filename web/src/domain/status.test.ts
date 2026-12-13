import { describe, expect, it } from "vitest";
import type { Schemas } from "../api/client";
import { strings } from "../strings";
import {
  applianceState,
  connectionRows,
  formatAge,
  formatClock,
  levelTone,
  powerView,
} from "./status";

const s = strings.status;
const at = (h: number, m = 0, sec = 0) =>
  new Date(2026, 11, 8, h, m, sec).toISOString();
const now = new Date(2026, 11, 8, 14, 0, 0);

function status(over: Partial<Schemas["StatusResponse"]> = {}): Schemas["StatusResponse"] {
  return {
    version: "9.9.9",
    tibber_api: {
      state: "ok",
      token_configured: true,
      prices_fetched_at: at(13, 21),
      today_prices: true,
      tomorrow_prices: true,
    },
    subscription: {
      connected: true,
      power_w: 2400,
      last_reading_at: at(13, 59, 48),
      reading_age_s: 12,
    },
    power: {
      limiting_enabled: true,
      budget_kw: 5,
      power_w: 2400,
      headroom_w: 2600,
      last_limiting_event: null,
    },
    tomorrow: { published: true, published_at: at(13, 21), expected_at: at(13, 20) },
    last_decision_at: at(13, 58),
    ...over,
  };
}

describe("formatClock", () => {
  it("shows local 24-hour time", () => {
    expect(formatClock(at(9, 5))).toBe("09:05");
    expect(formatClock(at(21, 30))).toBe("21:30");
  });
});

describe("formatAge", () => {
  it("names seconds, minutes and hours", () => {
    expect(formatAge(2)).toBe(s.age.justNow);
    expect(formatAge(12)).toBe(s.age.seconds(12));
    expect(formatAge(125)).toBe(s.age.minutes(2));
    expect(formatAge(3 * 3600 + 10)).toBe(s.age.hours(3));
  });
});

describe("connectionRows", () => {
  it("lists the five connections in order, all fine", () => {
    const rows = connectionRows(status(), now);
    expect(rows.map((r) => r.label)).toEqual([
      s.connections.tibber,
      s.connections.live,
      s.connections.today,
      s.connections.tomorrow,
      s.connections.decision,
    ]);
    expect(rows.every((r) => r.ok)).toBe(true);
    expect(rows[1].value).toBe(s.connections.liveValue(2.4));
    expect(rows[1].detail).toBe(s.age.seconds(12));
    expect(rows[3].detail).toBe(s.connections.publishedAt("13:21"));
    expect(rows[4].value).toBe("13:58");
    expect(rows[4].detail).toBe(s.age.minutes(2));
  });

  it("flags a missing token, a lost subscription and missing prices", () => {
    const rows = connectionRows(
      status({
        tibber_api: {
          state: "no_token",
          token_configured: false,
          prices_fetched_at: null,
          today_prices: false,
          tomorrow_prices: false,
        },
        subscription: {
          connected: false,
          power_w: null,
          last_reading_at: null,
          reading_age_s: null,
        },
        tomorrow: { published: false, published_at: null, expected_at: at(13, 20) },
        last_decision_at: null,
      }),
      now,
    );
    expect(rows.map((r) => r.ok)).toEqual([false, false, false, true, false]);
    expect(rows[0].value).toBe(s.tibberState.no_token);
    expect(rows[1].value).toBe(s.connections.notConnected);
    expect(rows[2].value).toBe(s.connections.missing);
    expect(rows[3].value).toBe(s.connections.notYet);
    expect(rows[3].detail).toBe(s.connections.expectedAt("13:20"));
    expect(rows[4].value).toBe(s.connections.never);
  });
});

describe("powerView", () => {
  it("shows draw against budget and headroom in kW", () => {
    const view = powerView(status().power);
    expect(view.enabled).toBe(true);
    expect(view.draw).toBe(s.power.kw(2.4));
    expect(view.budget).toBe(s.power.kw(5));
    expect(view.headroom).toBe(s.power.kw(2.6));
    expect(view.event).toBe(s.power.noEvent);
  });

  it("describes the last limiting event", () => {
    const view = powerView({
      ...status().power,
      headroom_w: -300,
      last_limiting_event: {
        at: at(7, 15),
        power_w: 6100,
        budget_kw: 5,
        held_off: ["Heater", "Boiler"],
      },
    });
    expect(view.headroom).toBe(s.power.kw(-0.3));
    expect(view.event).toBe(s.power.event("07:15", 6.1, "Heater, Boiler"));
  });

  it("says when there is no reading", () => {
    const view = powerView({ ...status().power, power_w: null, headroom_w: null });
    expect(view.draw).toBe(s.power.noReading);
    expect(view.headroom).toBe(s.power.noReading);
  });
});

describe("applianceState", () => {
  const base = { on: true, price_on: true, next_change: null } as const;

  it("is on or off with the price reason", () => {
    expect(applianceState({ ...base, reason: "within_limit" })).toEqual({
      state: "on",
      reason: s.reasons.within_limit,
    });
    expect(
      applianceState({ ...base, on: false, price_on: false, reason: "above_limit" }),
    ).toEqual({ state: "off", reason: s.reasons.above_limit });
  });

  it("is held off when the price rule says on but limiting keeps it off", () => {
    expect(
      applianceState({ ...base, on: false, price_on: true, reason: "held_off" }),
    ).toEqual({ state: "held", reason: s.reasons.held_off });
  });

  it("says when a manual override decides", () => {
    expect(applianceState({ ...base, reason: "forced_on" })).toEqual({
      state: "on",
      reason: s.reasons.forced_on,
    });
    expect(
      applianceState({ ...base, on: false, price_on: false, reason: "forced_off" }),
    ).toEqual({ state: "off", reason: s.reasons.forced_off });
  });

  it("has no state without a current decision", () => {
    expect(applianceState(null)).toBeNull();
  });
});

describe("levelTone", () => {
  it("marks warnings and errors", () => {
    expect(levelTone("DEBUG")).toBe("normal");
    expect(levelTone("INFO")).toBe("normal");
    expect(levelTone("SUCCESS")).toBe("normal");
    expect(levelTone("WARNING")).toBe("warn");
    expect(levelTone("ERROR")).toBe("error");
    expect(levelTone("CRITICAL")).toBe("error");
  });
});
