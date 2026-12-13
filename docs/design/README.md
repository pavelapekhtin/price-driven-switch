# Frontend design handoff

The design for the Svelte 5 rewrite of the UI (PDS-034). It came out of the PDS-037 design session, which produced an interactive mockup. This document is what the rewrite builds from, so nothing here depends on that mockup. All numbers in examples are placeholders.

Colours, type and spacing are in [`tokens.css`](tokens.css). Copy it into the frontend as the single source of theme values.

## Decisions

- **Phone first.** Tablet and desktop are responsive layouts of the same screens.
- **Appliances:** the schedule grid is comfortable with up to 12 appliances.
- **Prices only.** No NOK cost estimates; those would need consumption history (see the power-history card).
- **Language:** English. Keep every string in one module so translation stays possible.
- **Energy price source switch** (Spot, Norgespris, Strømstøtte) sits at the top of the dashboard.
- **Power budget** is a small strip directly under the price on the dashboard; detail lives on Status.
- **"Appliances now"** sits below the price chart, not above it.
- Total price (energy plus grid rent) is the most prominent number on the dashboard. The split into energy and grid rent is available on demand, with a note on what is not included (fixed monthly fees, capacity charges).

## Price tiers

Per shown day, sort the 24 total prices. The lowest third is **cheap**, the highest third is **expensive**, the rest **normal**. Define behaviour for ties and flat days (for example a fixed Norgespris energy price: only the grid-rent step differs, so ties are common). Tiers always show next to a label or a bar height, and the three colours differ in lightness, so colour is never the only cue.

## The hour-column chart

The central component. It shows one day as 24 columns that run through every row, so a price and the appliance states for one hour line up vertically.

Top to bottom inside each column:
1. A "Now" marker, only on the current hour of today. The now column also gets a 2px outline in `--ink`.
2. (Desktop only) the total price as a number above the bar; the now value is bold.
3. The price bar, height proportional to the day's maximum, coloured by tier.
4. The hour axis label every 6 hours on phone, every 3 on desktop.
5. One row per appliance.

Rules:
- **Column background alternates** between `--z1` and `--z2` for day hours and `--n1` and `--n2` for night hours (20:00-08:00 under the 2027 tariff; take the window from the grid-rent tariff, never hard-code it).
- A **Day / Night strip** above the chart spans the columns and names each window with its grid rate, for example "Night · 30 øre".
- **On-hours** are drawn in `--on`. Consecutive on-hours join into one bar, rounded only at the run ends. **Off-hours** are a thin 2px line in `--offl`.
- **Forced on** (manual) is an on bar with a 2px `--ink` ring. **Forced off** is a dashed `--ink` outline box. Both read without colour.
- Appliance names: on phone a small label over each row; on desktop a left column with the name and its limit, each linking to that appliance's page.
- Each hour column is a real button on screens where hours are selectable, with a label such as "14:00, 114 øre per kWh, on. Tap to change." The hour buttons are one tab stop (roving tabindex): Left / Right move between hours, Home / End jump to the first and last, Enter or Space selects.

## Screens

### Dashboard
1. Energy price source switch with a one-line note on what energy means for the chosen source.
2. Hero card: total price now, tier chip, grid-rate label, "N of 24 hours are cheaper", next cheap hour, and "What is in the price" (energy and grid bar with numbers).
3. Power budget strip: draw against budget, headroom, limiting state.
4. Chart card: Today / Tomorrow tabs, low and high for the day, the hour-column chart, a legend.
5. Appliances now: name, state pill, "on until 17:00" or "off until 20:00", limit; each row opens the appliance page.

Desktop: the hero card sits beside a column holding the price source and the power budget; the chart gets the left name column and price numbers; appliances become a card grid.

### Appliance settings
- Header: name, state pill, "on now until ...".
- **How should it decide?** Two modes:
  - *Price limit:* a slider for a share of the day's price range (matching the existing `Setpoint`, which is a 0-1 position in the range), shown with the øre cutoff it means for the shown day.
  - *Cheapest hours:* hours per day (1-24) and a **spread** slider from "cheapest hours" to "evenly spread", applied inside each window.
- **Limit hours by day and night:** At least and At most steppers for the day window (08-20) and night window (20-08). 12 means no cap. Minimums are taken first, then the cheapest remaining hours fill the total without breaking maximums. Warn when minimums exceed the total or caps cannot reach it.
- **Preview** "Today with these settings", with a Today / Tomorrow switch, a summary ("On 12 h · average 84 øre/kWh (whole day 108) · longest break 7 h"), and tap-an-hour: select an hour, then choose Auto, Force on or Force off. A phone hour column is narrower than the 44px target, so the chosen hour sits between 44px Previous hour / Next hour buttons that reach every other hour of the day. Manual hours are listed under the chart with a Clear action.
- Power draw and priority steppers.
- Changes save automatically, with visible confirmation.

The preview should come from the server's scheduler, not a second copy in the browser.

### Settings
Appliance list (opens the appliance page, plus Add appliance); power limit (on or off, budget in kW); price (include grid rent, Norgespris rate); grid-rent tariff as dated periods (valid-from, night start and end, day and night rates for Jan-Mar and Apr-Dec, weekends and holidays count as night); Tibber connection (status chip, replace token with a check before saving, token never shown). One column on phone, two on desktop.

### Status
Connections (Tibber API, live power reading with its age, today's and tomorrow's prices, last switch decision); power (draw, headroom, last limiting event); appliance states each with a reason, including **Held off** for an appliance whose price rule says on but power limiting keeps off (dashed amber outline); logs with lines, level and category filters, auto-refresh every 10 seconds, level shown as a text label, and a guide to the message categories.

### Usage
Capacity step card, then "When do we use power?" (weekday-by-hour heatmap: Whole home / Without appliances, Typical / Busy / Highest, 30 d / 90 d / 12 mo; Busy and 90 d by default), "Peaks by month" (bars plus a table) and a history status line. Phone transposes the heatmap to 24 hour rows by 7 weekday columns, rows 44px. The heatmap colours use `--heat-1` ... `--heat-5` with `--heat-on-1` ... `--heat-on-5` for the printed value: a single violet ramp, never the price-tier colours, binned by the tariff's capacity steps (first four bounds, 2/5/10/15 kW without a tariff; a value on a bound is in the lower bin). Every cell prints its number; cells with fewer than 5 readings get a dashed inner border and the value in parentheses, never a lighter fill.

## States

1. **First run, no token:** connect screen. A rejected token shows a clear message.
2. **Loading:** skeletons for the price card and chart.
3. **Tomorrow not published:** the Tomorrow tab says it usually arrives around 13:30, appliances follow today's schedule, it re-checks by itself, with a Check now button.
4. **Stale prices, cannot reach Tibber:** a warning banner with the time of the prices shown, a dimmed price marked stale, a Retry button; appliances keep the last known prices.
5. **No live power reading:** the power strip says limiting is paused since a given time and appliances follow price only.
6. **No appliances yet:** a prompt to add one.

## Accessibility

- Text contrast of at least 4.5:1 in both themes, including 11-12px labels.
- State is never carried by colour alone (fill versus outline, dash, text).
- Touch targets of at least 44px: buttons, steppers, tabs, toggles, sliders.
- Real buttons, links and labelled inputs; visible focus; respect reduced motion.

## What the screens need from the backend

Existing: the on/off GET endpoints (unchanged), prices, the current switch states. New work, tracked as cards: a UI HTTP API for prices with the energy and grid split, schedule, settings, status and logs; automatic on-hour scheduling; day and night hour limits; manual hour overrides; Strømstøtte as a third price source.
