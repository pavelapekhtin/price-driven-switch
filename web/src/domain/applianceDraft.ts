// Pure helpers for the appliance settings page: the draft the page edits, the
// preview request it sends, and the text it shows. No scheduling happens here;
// the preview comes from the server (POST /api/ui/schedule/preview).

import type { Schemas } from "../api/client";
import { strings } from "../strings";
import { hourName } from "./hourLabel";

export type Appliance = Schemas["ApplianceSettings"];
export type Mode = Appliance["mode"];
export type Day = "today" | "tomorrow";
export type Window = "day" | "night";

const s = strings.appliance;

/** Stepper value that stands for "no cap" on a window's maximum. */
export const NO_CAP = 12;
/** Hours per day a switch to cheapest hours starts with. */
export const DEFAULT_HOURS = 6;

export function previewRequest(
  a: Appliance,
  day: Day,
  overrides: Schemas["HourOverride"][] = [],
): Schemas["PreviewRequest"] {
  return {
    // Name, power and priority place the draft in the joint schedule when
    // staggering is on (PDS-092); the server ignores them otherwise.
    name: a.name,
    power_kw: a.power_kw,
    priority: a.priority,
    mode: a.mode,
    setpoint: a.setpoint,
    hours_per_day: a.hours_per_day,
    spread: a.spread,
    day_min_hours: a.day_min_hours,
    day_max_hours: a.day_max_hours,
    night_min_hours: a.night_min_hours,
    night_max_hours: a.night_max_hours,
    day,
    overrides,
  };
}

export function withMode(a: Appliance, mode: Mode): Appliance {
  return {
    ...a,
    mode,
    hours_per_day: mode === "cheapest_hours" ? (a.hours_per_day ?? DEFAULT_HOURS) : a.hours_per_day,
  };
}

export const capToStepper = (cap: number | null | undefined): number => cap ?? NO_CAP;
export const capFromStepper = (value: number): number | null => (value >= NO_CAP ? null : value);

/** Set a window's minimum or cap, moving the other so minimum <= cap holds. */
export function setWindowLimit(
  a: Appliance,
  window: Window,
  which: "min" | "max",
  value: number,
): Appliance {
  const minKey = `${window}_min_hours` as const;
  const maxKey = `${window}_max_hours` as const;
  let min = a[minKey] ?? 0;
  let max = a[maxKey] ?? null;
  if (which === "min") {
    min = value;
    if (max !== null && min > max) max = capFromStepper(min);
  } else {
    max = capFromStepper(value);
    if (max !== null && min > max) min = max;
  }
  return { ...a, [minKey]: min, [maxKey]: max };
}

export function summaryText(summary: Schemas["PreviewSummary"]): string {
  const { hours_on, average_on_price, day_average_price, longest_break } = summary;
  const average =
    hours_on > 0 && average_on_price != null && day_average_price != null
      ? s.preview.average(Math.round(average_on_price), Math.round(day_average_price))
      : null;
  return s.preview.summary(hours_on, average, longest_break);
}

export function stateLine(current: Schemas["CurrentState"]): {
  pill: "on" | "off" | "held";
  text: string;
} {
  if (!current.on && current.price_on) return { pill: "held", text: s.state.heldOff };
  const time = current.next_change ? hourName(Number(current.next_change.slice(11, 13))) : null;
  if (current.on) return { pill: "on", text: time ? s.state.onUntil(time) : s.state.onRestOfDay };
  return { pill: "off", text: time ? s.state.offUntil(time) : s.state.offRestOfDay };
}

/** Day / Night strip labels with each window's grid rate. */
export function windowLabels(
  hours: readonly { night: boolean; grid_rent: number }[],
): { day: string; night: string } {
  const rate = (night: boolean) => hours.find((h) => h.night === night)?.grid_rent;
  const label = (name: string, ore: number | undefined) =>
    ore === undefined ? name : s.windowLabel(name, Math.round(ore));
  return {
    day: label(s.windows.day, rate(false)),
    night: label(s.windows.night, rate(true)),
  };
}

/** Preview lines for hours moved to avoid overlap (Stagger on, PDS-092),
 * one per set of appliances avoided, in hour order. */
export function movedLines(moved: readonly Schemas["MovedHour"][]): string[] {
  const groups = new Map<string, number[]>();
  for (const m of moved) {
    const key = m.avoided.join(", ");
    groups.set(key, [...(groups.get(key) ?? []), m.hour]);
  }
  return [...groups].map(([names, hours]) => s.moved(hours.map(hourName).join(", "), names));
}
