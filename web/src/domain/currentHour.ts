// Which position in a day's hourly price list is the current hour.
//
// The list is indexed by position (HourPrice.hour), not by clock hour: a day
// has 23 positions when clocks spring forward and 25 when they fall back
// (PDS-075). HourPrice.start is each position's local start time, so the
// current hour is the row whose start <= now < next start (PDS-080).

const HOUR_MS = 60 * 60 * 1000;

/**
 * Start instant of each row. The API sends naive local times, so the repeated
 * hour on a fall-back day parses to the same instant twice; a start that does
 * not move forward is taken as one hour after the previous row.
 */
function startInstants(hours: readonly { start: string }[]): number[] {
  const instants: number[] = [];
  for (const { start } of hours) {
    const parsed = new Date(start).getTime();
    const prev = instants.at(-1);
    instants.push(prev !== undefined && !(parsed > prev) ? prev + HOUR_MS : parsed);
  }
  return instants;
}

/** Position of the row whose hour contains `now`, or null when none does. */
export function currentHourIndex(hours: readonly { start: string }[], now: Date): number | null {
  const instants = startInstants(hours);
  const t = now.getTime();
  for (let i = 0; i < instants.length; i++) {
    const end = instants[i + 1] ?? instants[i] + HOUR_MS;
    if (instants[i] <= t && t < end) return i;
  }
  return null;
}
