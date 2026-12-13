// Pure helpers for the Settings "Capacity step" card (PDS-103).

import { fill } from "../pages/settings/fill";
import { strings } from "../strings";

/** Highest margin the API accepts: below the lowest step bound, at most 5 kW. */
export function marginMax(limitKw: number | null): number {
  if (limitKw === null) return 5;
  return Math.min(5, Math.round((limitKw - 0.1) * 10) / 10);
}

const DAY = new Intl.DateTimeFormat("en-GB", {
  day: "numeric",
  month: "short",
  year: "numeric",
});

/** `2027-01-01` as "1 Jan 2027", read as a local calendar date. */
export function formatDay(iso: string): string {
  const [year, month, day] = iso.split("-").map(Number);
  return DAY.format(new Date(year, month - 1, day));
}

/** The read-only tariff line; null when no tariff is in force. */
export function tariffLine(capacity: {
  tariff_valid_from: string | null;
  next_tariff_from: string | null;
}): string | null {
  const t = strings.settings.capacity;
  if (!capacity.tariff_valid_from) return null;
  const from = formatDay(capacity.tariff_valid_from);
  return capacity.next_tariff_from
    ? fill(t.tariffSinceNext, { from, next: formatDay(capacity.next_tariff_from) })
    : fill(t.tariffSince, { from });
}
