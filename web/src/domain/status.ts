// View helpers for the Status page: connection rows, power numbers, appliance
// states with their reasons, and log level tones. Pure, so they are tested
// without rendering.

import type { Schemas } from "../api/client";
import { strings } from "../strings";

const s = strings.status;

export type StatusResponse = Schemas["StatusResponse"];
type Current = NonNullable<Schemas["ApplianceSchedule"]["current"]>;

/** Local 24-hour "HH:MM" for an ISO timestamp. */
export function formatClock(iso: string): string {
  const d = new Date(iso);
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

/** "12 s ago", "3 min ago", "2 h ago". */
export function formatAge(seconds: number): string {
  const secs = Math.max(0, Math.round(seconds));
  if (secs < 5) return s.age.justNow;
  if (secs < 60) return s.age.seconds(secs);
  if (secs < 3600) return s.age.minutes(Math.floor(secs / 60));
  return s.age.hours(Math.floor(secs / 3600));
}

function ageSince(iso: string, now: Date): string {
  return formatAge((now.getTime() - new Date(iso).getTime()) / 1000);
}

export interface ConnectionRow {
  label: string;
  value: string;
  detail?: string;
  ok: boolean;
}

export function connectionRows(status: StatusResponse, now: Date): ConnectionRow[] {
  const { tibber_api: api, subscription: sub, tomorrow } = status;
  const c = s.connections;
  const reading = sub.connected && sub.power_w !== null;
  return [
    {
      label: c.tibber,
      value: s.tibberState[api.state],
      detail: api.prices_fetched_at
        ? c.fetchedAt(formatClock(api.prices_fetched_at))
        : undefined,
      ok: api.state === "ok",
    },
    {
      label: c.live,
      value: reading
        ? c.liveValue((sub.power_w as number) / 1000)
        : sub.connected
          ? c.noReading
          : c.notConnected,
      detail: sub.reading_age_s !== null ? formatAge(sub.reading_age_s) : undefined,
      ok: reading,
    },
    {
      label: c.today,
      value: api.today_prices ? c.available : c.missing,
      ok: api.today_prices,
    },
    {
      // Tomorrow missing before the afternoon publication is normal.
      label: c.tomorrow,
      value: tomorrow.published ? c.published : c.notYet,
      detail:
        tomorrow.published && tomorrow.published_at
          ? c.publishedAt(formatClock(tomorrow.published_at))
          : tomorrow.published
            ? undefined
            : c.expectedAt(formatClock(tomorrow.expected_at)),
      ok: true,
    },
    {
      label: c.decision,
      value: status.last_decision_at ? formatClock(status.last_decision_at) : c.never,
      detail: status.last_decision_at ? ageSince(status.last_decision_at, now) : undefined,
      ok: status.last_decision_at !== null,
    },
  ];
}

export interface PowerView {
  enabled: boolean;
  draw: string;
  budget: string;
  headroom: string;
  overBudget: boolean;
  event: string;
}

export function powerView(power: StatusResponse["power"]): PowerView {
  const p = s.power;
  const kw = (w: number | null) => (w === null ? p.noReading : p.kw(w / 1000));
  const e = power.last_limiting_event;
  return {
    enabled: power.limiting_enabled,
    draw: kw(power.power_w),
    budget: p.kw(power.budget_kw),
    headroom: kw(power.headroom_w),
    overBudget: power.headroom_w !== null && power.headroom_w < 0,
    event: e
      ? p.event(formatClock(e.at), e.power_w / 1000, e.held_off.join(", "))
      : p.noEvent,
  };
}

export interface ApplianceStateView {
  state: "on" | "off" | "held";
  reason: string;
}

/** The pill state and reason text for an appliance's current decision. */
export function applianceState(current: Current | null | undefined): ApplianceStateView | null {
  if (!current) return null;
  const held = current.reason === "held_off" || (current.price_on && !current.on);
  return {
    state: held ? "held" : current.on ? "on" : "off",
    reason: s.reasons[held ? "held_off" : current.reason],
  };
}

export type LevelTone = "normal" | "warn" | "error";

export function levelTone(level: string): LevelTone {
  if (level === "WARNING") return "warn";
  if (level === "ERROR" || level === "CRITICAL") return "error";
  return "normal";
}
