// Pure helpers for the dashboard page: text for appliance rows, the grid-rate
// strip, the power-budget state and when to refetch prices.

import type { Schemas } from "../api/client";
import { strings } from "../strings";
import { tiersFor } from "./tiers";

const t = strings.dashboard;

/** "HH:MM" as written in an ISO date-time (the service's local time). */
export function clockOf(iso: string | null | undefined): string | null {
  const match = iso ? /T(\d{2}:\d{2})/.exec(iso) : null;
  return match ? match[1] : null;
}

export const hhmm = (hour: number) => `${String(hour).padStart(2, "0")}:00`;

/** First cheap hour after `now`, or null when none is left in the day. */
export function nextCheapHour(totals: readonly number[], now: number): number | null {
  const tiers = tiersFor(totals);
  for (let h = now + 1; h < totals.length; h++) if (tiers[h] === "cheap") return h;
  return null;
}

/** "On until 17:00", "Off until tomorrow 02:00", "On for the rest of the day". */
export function untilText(on: boolean, nextChange: string | null, today: string): string {
  const time = clockOf(nextChange);
  if (!nextChange || !time) return on ? t.appliances.onRest : t.appliances.offRest;
  const when = nextChange.startsWith(today) ? time : t.appliances.tomorrow(time);
  return on ? t.appliances.onUntil(when) : t.appliances.offUntil(when);
}

export function limitText(
  a: Pick<Schemas["ApplianceSchedule"], "mode" | "cutoff" | "setpoint" | "hours_per_day">,
): string {
  if (a.mode === "cheapest_hours") return t.appliances.cheapest(a.hours_per_day ?? 0);
  if (a.cutoff !== null) return t.appliances.limitOre(Math.round(a.cutoff));
  return t.appliances.limitShare(Math.round(a.setpoint * 100));
}

/** Labels for the chart's Day / Night strip, taken from the day's grid rates. */
export function gridWindows(
  hours: readonly Pick<Schemas["HourPrice"], "night" | "grid_rent">[],
): { day: string; night: string } {
  const rate = (night: boolean) =>
    Math.round(hours.find((h) => h.night === night)?.grid_rent ?? 0);
  return { day: t.chart.day(rate(false)), night: t.chart.night(rate(true)) };
}

const RECHECK_MS = 5 * 60 * 1000;
const PUBLISH_MINUTE = 13 * 60 + 30;

/**
 * Whether prices should be fetched again: when the hour has changed since the
 * last fetch, and after ~13:30 every five minutes until tomorrow is published.
 */
export function pricesDue(last: Date, now: Date, tomorrowPublished: boolean): boolean {
  // The offset tells apart the two 02:00 hours of a fall-back day.
  const hourKey = (d: Date) => `${d.toDateString()} ${d.getHours()} ${d.getTimezoneOffset()}`;
  if (hourKey(last) !== hourKey(now)) return true;
  if (tomorrowPublished) return false;
  const minute = now.getHours() * 60 + now.getMinutes();
  if (minute < PUBLISH_MINUTE) return false;
  const lastMinute = last.getHours() * 60 + last.getMinutes();
  return lastMinute < PUBLISH_MINUTE || now.getTime() - last.getTime() >= RECHECK_MS;
}

export type PowerState = "disabled" | "paused" | "limiting" | "ok";

export function powerState(
  power: Schemas["PowerStatus"],
  connected: boolean,
  heldOff: number,
): PowerState {
  if (!power.limiting_enabled) return "disabled";
  if (!connected || power.power_w === null) return "paused";
  return heldOff > 0 ? "limiting" : "ok";
}

/** Watts as kW with one decimal. */
export const kw = (w: number) => (w / 1000).toFixed(1);
