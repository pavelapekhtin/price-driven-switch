// Price tiers for one shown day (docs/design/README.md, "Price tiers").
//
// Sorted by total price, the lowest third of the hours is cheap, the highest
// third expensive, the rest normal. Tied prices always share a tier:
// - an hour is cheap when fewer than a third of the day's hours are strictly
//   cheaper, and expensive when fewer than a third are strictly pricier;
// - a tie large enough to be both (it reaches into both outer thirds, as on a
//   flat day such as a fixed Norgespris energy price without a grid step) is
//   normal.
// So a tie takes the tier of its cheapest rank on the cheap side and of its
// priciest rank on the expensive side, and a two-level day splits into cheap
// and expensive. Prices are compared at 0.01 øre so float noise is no tie-breaker.

export type Tier = "cheap" | "normal" | "expensive";

const key = (price: number) => Math.round(price * 100);

/** Hours of the day strictly cheaper than hour `index`. */
export function cheaperCount(totals: readonly number[], index: number): number {
  const own = key(totals[index]);
  return totals.filter((t) => key(t) < own).length;
}

export function tiersFor(totals: readonly number[]): Tier[] {
  const third = totals.length / 3;
  const keys = totals.map(key);
  return keys.map((own) => {
    const cheaper = keys.filter((k) => k < own).length;
    const pricier = keys.filter((k) => k > own).length;
    const cheap = cheaper < third;
    const expensive = pricier < third;
    if (cheap && expensive) return "normal";
    if (cheap) return "cheap";
    if (expensive) return "expensive";
    return "normal";
  });
}
