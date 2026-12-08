// Run joining for the hour-column chart: consecutive hours with the same state
// become one run, so on-hours draw as one bar rounded only at its ends and
// off-hours as one thin line. Runs never wrap across midnight.

export interface Run {
  on: boolean;
  /** First hour of the run. */
  start: number;
  /** Hour after the last one (exclusive). */
  end: number;
}

export function joinRuns(hours: readonly boolean[]): Run[] {
  const runs: Run[] = [];
  hours.forEach((on, hour) => {
    const last = runs.at(-1);
    if (last && last.on === on) last.end = hour + 1;
    else runs.push({ on, start: hour, end: hour + 1 });
  });
  return runs;
}
