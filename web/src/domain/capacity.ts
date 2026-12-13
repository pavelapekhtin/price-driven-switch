// Pure helpers for the capacity step (GET /api/ui/capacity): the gauge, the
// headroom text both ways, the dashboard strip and the peak labels. Prices
// always come from the response (the tariff in force), never from here. The
// step itself is the backend's: an average exactly on a bound (5.0, 10.0) is
// in the lower step, so it sits at the top of that step's gauge.

import type { Schemas } from "../api/client";
import { strings } from "../strings";

type Capacity = Schemas["CapacityResponse"];
type Step = Schemas["CapacityStepOut"];
type Peak = Schemas["CapacityPeakOut"];

const u = strings.usage.capacity;
const d = strings.dashboard.capacity;

/** One decimal, as every kW on the page is written. */
export const kw1 = (value: number) => value.toFixed(1);

const num = (value: number) => (Number.isInteger(value) ? String(value) : kw1(value));
const kr = (value: number) => Math.round(value);

/** "5-10 kW", or "15+ kW" for the open top step. */
export function stepRange(step: Step): string {
  return step.upper_kw === null
    ? `${num(step.lower_kw)}+ kW`
    : `${num(step.lower_kw)}-${num(step.upper_kw)} kW`;
}

export function stepChip(step: Step): string {
  return u.chip(step.index, stepRange(step), kr(step.price_per_month));
}

/** Where `value` sits on the step's bar, 0-100; the open top step is full. */
export function gaugePercent(value: number, step: Step): number {
  if (step.upper_kw === null) return 100;
  const span = step.upper_kw - step.lower_kw;
  if (span <= 0) return 100;
  const pct = ((value - step.lower_kw) / span) * 100;
  return Math.min(100, Math.max(0, pct));
}

export function headroomUpText(c: Capacity): string {
  if (!c.step || c.headroom_up_kw === null || c.next_step_extra_per_month === null) {
    return u.topStep;
  }
  return u.headroomUp(kw1(c.headroom_up_kw), c.step.index + 1, kr(c.next_step_extra_per_month));
}

export function headroomDownText(c: Capacity): string | null {
  if (!c.step || c.headroom_down_kw === null || c.lower_step_saving_per_month === null) {
    return null;
  }
  return u.headroomDown(
    kw1(c.headroom_down_kw),
    c.step.index - 1,
    kr(c.lower_step_saving_per_month),
  );
}

export function stripText(c: Capacity): string {
  if (!c.step || c.average_kw === null) return d.noPeaks;
  if (c.headroom_up_kw === null) return d.lineTop(c.step.index, kw1(c.average_kw));
  return d.line(c.step.index, kw1(c.average_kw), kw1(c.headroom_up_kw), c.step.index + 1);
}

/** Headroom up is under the protection margin: close to the next step. */
export function nearNextStep(c: Capacity): boolean {
  return c.headroom_up_kw !== null && c.headroom_up_kw < c.margin_kw;
}

export type CapacityView = "no-tariff" | "no-peaks" | "ok";

export function capacityView(c: Capacity): CapacityView {
  if (c.tariff_valid_from === null) return "no-tariff";
  if (!c.step || c.average_kw === null || c.peaks.length === 0) return "no-peaks";
  return "ok";
}

export function missingPeaks(c: Capacity): { have: number; of: number } | null {
  return c.complete ? null : { have: c.peaks.length, of: c.peak_count };
}

const WEEKDAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const pad = (n: number) => String(n).padStart(2, "0");

/** "Tue 3 Dec, 17:00-18:00", from the service's local date and hour. */
export function peakLabel(peak: Pick<Peak, "day" | "start">): string {
  const [y, m, day] = peak.day.split("-").map(Number);
  const weekday = WEEKDAYS[new Date(Date.UTC(y, m - 1, day)).getUTCDay()];
  const hour = Number(/T(\d{2}):/.exec(peak.start)?.[1] ?? 0);
  return `${weekday} ${day} ${MONTHS[m - 1]}, ${pad(hour)}:00-${pad((hour + 1) % 24)}:00`;
}
