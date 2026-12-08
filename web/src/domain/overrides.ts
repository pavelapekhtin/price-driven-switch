// Pure helpers for manual hour overrides on the appliance page (PDS-052).
// An hour is its position in the day's price list, as the API counts it.
// The server stores overrides (PUT/DELETE /api/ui/overrides/...); these only
// shape them for the chart, the choice and the list.

import type { Schemas } from "../api/client";
import { strings } from "../strings";
import type { Forced } from "./hourLabel";
import { hourName } from "./hourLabel";

export type HourOverride = Schemas["HourOverride"];
export type Choice = Schemas["OverrideRequest"]["state"];

const s = strings.appliance.manual;

/** Per position of the day: "on", "off" or null where the schedule decides. */
export function forcedRow(list: readonly HourOverride[], length: number): Forced[] {
  const row: Forced[] = Array(length).fill(null);
  for (const o of list) if (o.hour < length) row[o.hour] = o.state;
  return row;
}

export function choiceOf(list: readonly HourOverride[], hour: number): Choice {
  return list.find((o) => o.hour === hour)?.state ?? "auto";
}

/** Today's current and past hours cannot be changed; tomorrow's all can. */
export function canOverride(day: "today" | "tomorrow", hour: number, nowHour: number | null): boolean {
  return day === "tomorrow" || nowHour === null || hour > nowHour;
}

export function overrideText(o: HourOverride): string {
  return s.item(hourName(o.hour), o.state === "on" ? s.forceOn : s.forceOff);
}
