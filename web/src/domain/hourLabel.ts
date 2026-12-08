// The spoken label of one hour column in the hour-column chart, for example
// "14:00, 114 øre per kWh, normal, on. Tap to change." Tier and state are
// words here, so the chart never relies on colour alone.

import { strings } from "../strings";
import type { Tier } from "./tiers";

export type Forced = "on" | "off" | null;

/** One appliance row of the chart. */
export interface ApplianceRow {
  name: string;
  /** Scheduled on/off per hour. */
  hours: readonly boolean[];
  /** Manual override per hour, null where the schedule decides. */
  forced?: readonly Forced[];
  /** Desktop name column: the appliance's limit, shown under the name. */
  limit?: string;
  /** Desktop name column: link to the appliance page. */
  href?: string;
}

export type HourState = keyof typeof strings.ui.hourState;

export function applianceState(row: ApplianceRow, hour: number): HourState {
  const forced = row.forced?.[hour];
  if (forced === "on") return "forcedOn";
  if (forced === "off") return "forcedOff";
  return row.hours[hour] ? "on" : "off";
}

export const hourName = (hour: number) => `${String(hour).padStart(2, "0")}:00`;

export function hourLabel(args: {
  hour: number;
  total: number;
  tier: Tier;
  appliances: readonly ApplianceRow[];
  now?: boolean;
  hint?: string;
}): string {
  const { hour, total, tier, appliances, now, hint } = args;
  const parts = [
    hourName(hour),
    `${Math.round(total)} ${strings.ui.perKwh}`,
    strings.ui.tier[tier],
  ];
  if (appliances.length === 1) {
    parts.push(strings.ui.hourState[applianceState(appliances[0], hour)]);
  } else {
    for (const row of appliances) {
      parts.push(`${row.name} ${strings.ui.hourState[applianceState(row, hour)]}`);
    }
  }
  if (now) parts.push(strings.ui.nowSpoken);
  const label = parts.join(", ");
  return hint ? `${label}. ${hint}` : label;
}
