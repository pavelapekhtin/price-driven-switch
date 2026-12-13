// Keyboard and stepping helpers for the hour-column chart (PDS-088).
// Hours are positions in the day's price list, so the bounds come from the
// list length (23 or 25 on DST days), never from the clock.

/** Position the focus moves to for a key inside the chart, or null for other keys. */
export function rovingTarget(key: string, index: number, length: number): number | null {
  const last = length - 1;
  switch (key) {
    case "ArrowRight":
      return Math.min(index + 1, last);
    case "ArrowLeft":
      return Math.max(index - 1, 0);
    case "Home":
      return 0;
    case "End":
      return last;
    default:
      return null;
  }
}

/** The neighbouring position, or null when it would fall outside the day. */
export function stepHour(hour: number, step: 1 | -1, length: number): number | null {
  const next = hour + step;
  return next >= 0 && next < length ? next : null;
}
