// Pure helpers for the consumption history on #/usage (PDS-097): the
// weekday-by-hour heatmap, the monthly peaks bars and the history state.
//
// The colour bins are anchored to the capacity steps, not to the data: the
// first four step bounds of the tariff in force (GET /api/ui/capacity
// `steps`), 2/5/10/15 kW without a tariff. A value exactly on a bound is in
// the lower bin, the same rule as the backend's step lookup (5.0 is "2-5").

import type { Schemas } from "../api/client";
import { strings } from "../strings";
import { kw1 } from "./capacity";

type Cell = Schemas["ProfileCellOut"];
type Step = Schemas["CapacityStepOut"];
type Status = Schemas["HistoryStatus"];
type Month = Schemas["MonthPeaksOut"];

const h = strings.usage.heatmap;
const hs = strings.usage.history;
const p = strings.usage.peaks;

export const FALLBACK_BOUNDS = [2, 5, 10, 15] as const;
const MAX_BOUNDS = 4; // five bins, --heat-1 .. --heat-5

/** Fewer than this many readings and a cell reads as uncertain. */
export const FEW_SAMPLES = 5;

export type Statistic = "median" | "p90" | "max";
export type Series = "whole" | "baseline";
export type Layout = "wide" | "narrow";

const num = (value: number) => (Number.isInteger(value) ? String(value) : kw1(value));
const pad = (n: number) => String(n).padStart(2, "0");

/** The bin bounds: the tariff's first four closed step bounds, or the fallback. */
export function heatBounds(steps: readonly Step[] | null | undefined): number[] {
  const bounds = (steps ?? [])
    .map((s) => s.upper_kw)
    .filter((b): b is number => b !== null)
    .slice(0, MAX_BOUNDS);
  return bounds.length ? bounds : [...FALLBACK_BOUNDS];
}

/** 1-based bin of `kw`; on a bound it stays in the lower bin. */
export function heatBin(kw: number, bounds: readonly number[]): number {
  return bounds.filter((b) => kw > b).length + 1;
}

export function binLabels(bounds: readonly number[]): string[] {
  const lows = [0, ...bounds];
  return lows.map((low, i) =>
    i < bounds.length ? `${num(low)}-${num(bounds[i])} kW` : `${num(low)}+ kW`,
  );
}

export function isUncertain(samples: number): boolean {
  return samples < FEW_SAMPLES;
}

function statValue(cell: Cell, statistic: Statistic): number {
  return statistic === "median" ? cell.median_kw : statistic === "p90" ? cell.p90_kw : cell.max_kw;
}

const clock = (hour: number) => `${pad(hour)}:00`;

/** The line under the grid for a selected cell; also the cell's aria-label. */
export function detailLine(weekday: number, hour: number, cell: Cell | null): string {
  const day = h.weekdays[weekday];
  if (!cell) return h.noReadings(day, clock(hour));
  return h.detail(
    day,
    clock(hour),
    cell.samples,
    kw1(cell.median_kw),
    kw1(cell.p90_kw),
    kw1(cell.max_kw),
  );
}

export interface GridCell {
  weekday: number;
  hour: number;
  value: number | null;
  text: string;
  bin: number | null;
  uncertain: boolean;
  label: string;
}

export interface GridRow {
  key: number;
  header: string;
  long: string;
  cells: GridCell[];
}

export interface Grid {
  columns: { label: string; long: string }[];
  rows: GridRow[];
}

/**
 * Cells to a grid: wide is 7 weekday rows by 24 hour columns, narrow (phone)
 * is the transpose, 24 hour rows by 7 weekday columns.
 */
export function buildGrid(
  cells: readonly Cell[],
  statistic: Statistic,
  bounds: readonly number[],
  layout: Layout,
): Grid {
  const byKey = new Map(cells.map((c) => [`${c.weekday}:${c.hour}`, c]));
  const at = (weekday: number, hour: number): GridCell => {
    const cell = byKey.get(`${weekday}:${hour}`) ?? null;
    const label = detailLine(weekday, hour, cell);
    if (!cell) {
      return { weekday, hour, value: null, text: h.emptyMark, bin: null, uncertain: false, label };
    }
    const value = statValue(cell, statistic);
    const uncertain = isUncertain(cell.samples);
    return {
      weekday,
      hour,
      value,
      text: uncertain ? `(${kw1(value)})` : kw1(value),
      bin: heatBin(value, bounds),
      uncertain,
      label,
    };
  };
  const hours = Array.from({ length: 24 }, (_, i) => i);
  const days = Array.from({ length: 7 }, (_, i) => i);
  if (layout === "wide") {
    return {
      columns: hours.map((hour) => ({ label: hour % 3 === 0 ? pad(hour) : "", long: clock(hour) })),
      rows: days.map((weekday) => ({
        key: weekday,
        header: h.weekdays[weekday],
        long: h.weekdaysLong[weekday],
        cells: hours.map((hour) => at(weekday, hour)),
      })),
    };
  }
  return {
    columns: days.map((weekday) => ({
      label: h.weekdayInitials[weekday],
      long: h.weekdaysLong[weekday],
    })),
    rows: hours.map((hour) => ({
      key: hour,
      header: pad(hour),
      long: clock(hour),
      cells: days.map((weekday) => at(weekday, hour)),
    })),
  };
}

/** Where focus moves in the grid for a key, or null for other keys. */
export function gridMove(
  key: string,
  row: number,
  col: number,
  rows: number,
  cols: number,
): [number, number] | null {
  switch (key) {
    case "ArrowRight":
      return [row, Math.min(col + 1, cols - 1)];
    case "ArrowLeft":
      return [row, Math.max(col - 1, 0)];
    case "ArrowDown":
      return [Math.min(row + 1, rows - 1), col];
    case "ArrowUp":
      return [Math.max(row - 1, 0), col];
    case "Home":
      return [row, 0];
    case "End":
      return [row, cols - 1];
    default:
      return null;
  }
}

/** The tariff step `kw` falls in (on a bound: the lower step), or null without a tariff. */
export function stepOf(
  steps: readonly Step[],
  kw: number,
): { index: number; range: string } | null {
  if (!steps.length) return null;
  const step = steps.find((s) => s.upper_kw === null || kw <= s.upper_kw) ?? steps[steps.length - 1];
  const range =
    step.upper_kw === null
      ? `${num(step.lower_kw)}+ kW`
      : `${num(step.lower_kw)}-${num(step.upper_kw)} kW`;
  return { index: step.index, range };
}

const WEEKDAYS_SUN = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];

/** "Thu 3 Dec 17:00" from the service's local start time. */
function peakWhen(start: string): string {
  const [y, m, d] = start.slice(0, 10).split("-").map(Number);
  const weekday = WEEKDAYS_SUN[new Date(Date.UTC(y, m - 1, d)).getUTCDay()];
  const hour = Number(/T(\d{2}):/.exec(start)?.[1] ?? 0);
  return `${weekday} ${d} ${p.monthsShort[m - 1]} ${clock(hour)}`;
}

export interface MonthBar {
  month: string;
  short: string;
  long: string;
  year: string;
  kw: number;
  text: string;
  bin: number;
  pct: number;
  soFar: boolean;
  top: string | null;
}

/** Bars oldest first, scaled to the highest month, with the bounds inside the scale. */
export function monthBars(
  months: readonly Month[],
  bounds: readonly number[],
  currentMonth: string,
): { bars: MonthBar[]; lines: { kw: number; pct: number }[]; max: number } {
  if (!months.length) return { bars: [], lines: [], max: 0 };
  const sorted = [...months].sort((a, b) => a.month.localeCompare(b.month));
  const max = Math.max(...sorted.map((m) => m.mean_top_kw));
  const pct = (kw: number) => (max > 0 ? (kw / max) * 100 : 0);
  const bars = sorted.map((m): MonthBar => {
    const [year, mon] = m.month.split("-");
    const top = m.peaks[0];
    return {
      month: m.month,
      short: p.monthsShort[Number(mon) - 1],
      long: `${p.monthsLong[Number(mon) - 1]} ${year}`,
      year,
      kw: m.mean_top_kw,
      text: kw1(m.mean_top_kw),
      bin: heatBin(m.mean_top_kw, bounds),
      pct: pct(m.mean_top_kw),
      soFar: m.month === currentMonth,
      top: top ? p.topPeak(peakWhen(top.start), kw1(top.kw)) : null,
    };
  });
  const lines = bounds.filter((b) => b < max).map((kw) => ({ kw, pct: pct(kw) }));
  return { bars, lines, max };
}

export type HistoryView = "off" | "backfill" | "empty" | "ok";

export function historyView(status: Status): HistoryView {
  if (!status.recording) return "off";
  if (status.last_sync_at === null) return "backfill";
  if (status.consumption_hours === 0) return "empty";
  return "ok";
}

export function coveredDays(status: Status): number {
  return Math.ceil(status.consumption_hours / 24);
}

export function coverageText(status: Status): string {
  const days = coveredDays(status);
  if (days < 31) return hs.coverage(days, "days");
  return hs.coverage(Math.floor(days / 30.44), "months");
}

/** "YYYY-MM" of the local date. */
export function localMonth(date: Date = new Date()): string {
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}`;
}

/** "14:05" from a service-local ISO time (its own offset, not the browser's). */
export function localTime(iso: string): string {
  return /T(\d{2}:\d{2})/.exec(iso)?.[1] ?? "";
}

/** "1 Oct 2026" from a service-local ISO time. */
export function localDate(iso: string): string {
  const [y, m, d] = iso.slice(0, 10).split("-").map(Number);
  return `${d} ${p.monthsShort[m - 1]} ${y}`;
}
