import { describe, expect, it } from "vitest";
import type { Schemas } from "../api/client";
import { strings } from "../strings";
import {
  capacityView,
  gaugePercent,
  headroomDownText,
  headroomUpText,
  missingPeaks,
  nearNextStep,
  peakLabel,
  stepChip,
  stepRange,
  stripText,
} from "./capacity";

const u = strings.usage.capacity;

type Capacity = Schemas["CapacityResponse"];
type Step = Schemas["CapacityStepOut"];

const step3: Step = { index: 3, lower_kw: 5, upper_kw: 10, price_per_month: 415 };

function capacity(over: Partial<Capacity> = {}): Capacity {
  return {
    month: "2026-12",
    protect: true,
    margin_kw: 0.5,
    tariff_valid_from: "2026-01-01",
    peak_count: 3,
    one_per_day: true,
    peaks: [
      { day: "2026-12-03", start: "2026-12-03T17:00:00+01:00", kw: 9.4, live: false },
      { day: "2026-12-08", start: "2026-12-08T07:00:00+01:00", kw: 9.0, live: false },
      { day: "2026-12-01", start: "2026-12-01T18:00:00+01:00", kw: 8.6, live: false },
    ],
    average_kw: 9.0,
    complete: true,
    step: step3,
    headroom_up_kw: 1.0,
    headroom_down_kw: 4.0,
    next_step_extra_per_month: 450,
    lower_step_saving_per_month: 225,
    soft_cap_kw: 9.5,
    steps: [],
    ...over,
  };
}

describe("gaugePercent", () => {
  it("places a value inside the step's range", () => {
    expect(gaugePercent(7.5, step3)).toBe(50);
    expect(gaugePercent(9, step3)).toBe(80);
  });

  it("puts exactly-on-boundary values at the top of the lower step", () => {
    // The backend puts 10.0 in the 5-10 step and 5.0 in the 2-5 step.
    expect(gaugePercent(10, step3)).toBe(100);
    expect(gaugePercent(5, { index: 2, lower_kw: 2, upper_kw: 5, price_per_month: 190 })).toBe(100);
  });

  it("clamps and fills an open top step", () => {
    expect(gaugePercent(3, step3)).toBe(0);
    expect(gaugePercent(18, { index: 5, lower_kw: 15, upper_kw: null, price_per_month: 900 })).toBe(
      100,
    );
  });
});

describe("step text", () => {
  it("writes the range and the chip from the tariff in force", () => {
    expect(stepRange(step3)).toBe("5-10 kW");
    expect(stepRange({ index: 5, lower_kw: 15, upper_kw: null, price_per_month: 900 })).toBe(
      "15+ kW",
    );
    expect(stepChip(step3)).toBe(u.chip(3, "5-10 kW", 415));
  });

  it("states the headroom both ways with the prices from the response", () => {
    expect(headroomUpText(capacity())).toBe(u.headroomUp("1.0", 4, 450));
    expect(headroomDownText(capacity())).toBe(u.headroomDown("4.0", 2, 225));
  });

  it("follows the next tariff table when the response carries its prices", () => {
    const next = capacity({
      tariff_valid_from: "2027-01-01",
      step: { ...step3, price_per_month: 500 },
      next_step_extra_per_month: 520,
      lower_step_saving_per_month: 260,
    });
    expect(headroomUpText(next)).toBe(u.headroomUp("1.0", 4, 520));
    expect(headroomDownText(next)).toBe(u.headroomDown("4.0", 2, 260));
    expect(stepChip(next.step!)).toContain("500");
  });

  it("is quiet when there is no step above or below", () => {
    expect(headroomUpText(capacity({ headroom_up_kw: null, next_step_extra_per_month: null }))).toBe(
      u.topStep,
    );
    expect(
      headroomDownText(capacity({ headroom_down_kw: null, lower_step_saving_per_month: null })),
    ).toBeNull();
  });

  it("puts 0.0 kW of headroom on the boundary", () => {
    expect(headroomUpText(capacity({ average_kw: 10, headroom_up_kw: 0 }))).toBe(
      u.headroomUp("0.0", 4, 450),
    );
  });
});

describe("dashboard strip", () => {
  it("summarises the step, the average and the headroom", () => {
    expect(stripText(capacity())).toBe(strings.dashboard.capacity.line(3, "9.0", "1.0", 4));
    expect(stripText(capacity({ headroom_up_kw: null }))).toBe(
      strings.dashboard.capacity.lineTop(3, "9.0"),
    );
  });

  it("warns when the headroom is under the margin", () => {
    expect(nearNextStep(capacity())).toBe(false);
    expect(nearNextStep(capacity({ headroom_up_kw: 0.4 }))).toBe(true);
    expect(nearNextStep(capacity({ headroom_up_kw: 0 }))).toBe(true);
    expect(nearNextStep(capacity({ headroom_up_kw: null }))).toBe(false);
  });
});

describe("capacityView", () => {
  it("tells the no-tariff, no-peaks and normal states apart", () => {
    expect(capacityView(capacity({ tariff_valid_from: null, step: null }))).toBe("no-tariff");
    expect(capacityView(capacity({ peaks: [], average_kw: null, step: null, complete: false }))).toBe(
      "no-peaks",
    );
    expect(capacityView(capacity())).toBe("ok");
  });

  it("counts the missing peaks of an incomplete month", () => {
    expect(missingPeaks(capacity())).toBeNull();
    expect(
      missingPeaks(capacity({ complete: false, peaks: capacity().peaks.slice(0, 2) })),
    ).toEqual({ have: 2, of: 3 });
  });
});

describe("peakLabel", () => {
  it("writes the weekday, date and hour range in local time", () => {
    expect(peakLabel(capacity().peaks[0])).toBe("Thu 3 Dec, 17:00-18:00");
    expect(
      peakLabel({ day: "2026-12-08", start: "2026-12-08T23:00:00+01:00" }),
    ).toBe("Tue 8 Dec, 23:00-00:00");
  });
});
