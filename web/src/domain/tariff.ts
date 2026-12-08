// Dated grid-rent tariff periods (PDS-036) as the Settings page edits them.
// The base tariff (the flat settings.toml layout, night 22-06) applies before
// the first period; each period runs from its valid-from date until the next
// one starts. Dates are ISO strings, so they compare as text.

import type { Schemas } from "../api/client";

type Grid = Schemas["GridRentSettings"];
type Period = Schemas["TariffPeriod"];

/** Index that stands for the base tariff. */
export const BASE = -1;

/** The base tariff's fixed night window. */
export const BASE_NIGHT = { start: 22, end: 6 } as const;

export type PeriodState = "past" | "current" | "future";

const pad = (n: number) => String(n).padStart(2, "0");

/** A date in local time as YYYY-MM-DD. */
export function isoDate(date: Date): string {
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
}

function nextDay(iso: string): string {
  const [y, m, d] = iso.split("-").map(Number);
  return isoDate(new Date(y, m - 1, d + 1));
}

/**
 * Past: a later period has already started, so the rates only price old dates.
 * Current: in force today. Future: starts after today.
 */
export function periodState(grid: Grid, index: number, today: string): PeriodState {
  const start = index === BASE ? null : grid.periods[index].valid_from;
  if (start !== null && start > today) return "future";
  const later = grid.periods
    .map((p) => p.valid_from)
    .filter((from) => start === null || from > start);
  const end = later.length ? later.reduce((a, b) => (a < b ? a : b)) : null;
  return end !== null && end <= today ? "past" : "current";
}

/** A new period starting tomorrow, or the day after the latest one. */
export function addPeriod(grid: Grid, today: string): Grid {
  const latest = [...grid.periods].sort((a, b) =>
    a.valid_from < b.valid_from ? -1 : 1,
  ).at(-1);
  const tomorrow = nextDay(today);
  const after = latest ? nextDay(latest.valid_from) : tomorrow;
  const period: Period = latest
    ? structuredClone({ ...latest, valid_from: after > tomorrow ? after : tomorrow })
    : {
        valid_from: tomorrow,
        night_start: BASE_NIGHT.start,
        night_end: BASE_NIGHT.end,
        jan_mar: { ...grid.base.jan_mar },
        apr_dec: { ...grid.base.apr_dec },
      };
  return { ...grid, periods: [...grid.periods, period] };
}

export function removePeriod(grid: Grid, index: number): Grid {
  return { ...grid, periods: grid.periods.filter((_, i) => i !== index) };
}

/** Valid-from dates used by more than one period. */
export function duplicateDates(grid: Grid): string[] {
  const seen = new Set<string>();
  const twice = new Set<string>();
  for (const { valid_from } of grid.periods) {
    (seen.has(valid_from) ? twice : seen).add(valid_from);
  }
  return [...twice];
}
