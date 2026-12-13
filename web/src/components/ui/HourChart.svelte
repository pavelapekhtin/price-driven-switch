<!--
  The hour-column chart (docs/design/README.md, "The hour-column chart"):
  one day as 24 columns running through the price bars and every appliance
  row, so an hour's price and states line up vertically.

  Each column is a real button when `onselect` is given (otherwise a labelled
  image), with a spoken label such as "14:00, 114 øre per kWh, normal, on".
  Bars, runs and marks sit above the column backgrounds and ignore the pointer,
  so a click anywhere in a column (its full height) selects its hour. The
  buttons are one tab stop with a roving tabindex: arrows, Home and End move
  between hours (PDS-088). A phone column is narrower than 44px, so the page
  that selects hours offers 44px previous / next hour buttons next to the
  chosen hour (Appliance.svelte).
-->
<script lang="ts">
  import { applianceState, hourLabel, hourName, type ApplianceRow } from "../../domain/hourLabel";
  import { rovingTarget } from "../../domain/roving";
  import { joinRuns } from "../../domain/runs";
  import { tiersFor } from "../../domain/tiers";
  import { strings } from "../../strings";

  let {
    totals,
    night,
    appliances = [],
    now = null,
    selected = null,
    onselect,
    layout = "phone",
    windows,
    hint,
  }: {
    /** Total price per hour, øre/kWh. */
    totals: readonly number[];
    /** Hour falls in the tariff's night window. */
    night: readonly boolean[];
    appliances?: readonly ApplianceRow[];
    /** The current hour, only on today. */
    now?: number | null;
    selected?: number | null;
    /** Makes the columns buttons. */
    onselect?: (hour: number) => void;
    /** Desktop: price numbers above bars, names in a left column. Phone: names over rows. */
    layout?: "phone" | "desktop";
    /** Labels for the Day / Night strip, e.g. "Night · 30 øre"; no strip when omitted. */
    windows?: { day: string; night: string };
    /** Appended to each column label, e.g. "Tap to change." */
    hint?: string;
  } = $props();

  const desktop = $derived(layout === "desktop");
  const tiers = $derived(tiersFor(totals));
  const max = $derived(Math.max(0, ...totals));
  const hours = $derived(totals.map((_, h) => h));
  const strip = $derived(joinRuns(night.slice(0, totals.length)));
  const axisEvery = $derived(desktop ? 3 : 6);

  // Grid: an optional name column, then one column per hour. Rows: strip,
  // now marker, (desktop) price numbers, bars, axis, then the appliances
  // (phone: a name row over each track).
  const c0 = $derived(desktop ? 2 : 1);
  const rowNow = 2;
  const rowPrice = 3;
  const rowBars = $derived(desktop ? 4 : 3);
  const rowAxis = $derived(rowBars + 1);
  const trackRow = (i: number) => (desktop ? rowAxis + 1 + i : rowAxis + 2 + 2 * i);
  const lastRow = $derived(trackRow(appliances.length - 1));

  const template = $derived(
    [
      "auto",
      "auto",
      ...(desktop ? ["auto"] : []),
      desktop ? "120px" : "88px",
      "auto",
      ...appliances.flatMap(() => (desktop ? ["36px"] : ["auto", "22px"])),
    ].join(" "),
  );
  const columns = $derived(
    `${desktop ? "minmax(96px, max-content) " : ""}repeat(${totals.length}, minmax(0, 1fr))`,
  );

  const col = (start: number, end = start + 1) => `grid-column: ${c0 + start} / ${c0 + end}`;
  const shade = (h: number) => (night[h] ? (h % 2 ? "n2" : "n1") : h % 2 ? "z2" : "z1");
  const label = (h: number) =>
    hourLabel({ hour: h, total: totals[h], tier: tiers[h], appliances, now: h === now, hint });

  // One tab stop (PDS-088): the hour buttons share a roving tabindex. The stop
  // sits on the hour last reached with the keys, else the selected hour, the
  // current hour or the first; arrows, Home and End move focus without
  // selecting, Enter and Space select.
  let focused: number | null = $state(null);
  const inRange = (h: number | null) => (h !== null && h >= 0 && h < totals.length ? h : null);
  const stop = $derived(inRange(focused) ?? inRange(selected) ?? inRange(now) ?? 0);
  let chart: HTMLDivElement;

  function onkeydown(event: KeyboardEvent, h: number) {
    const next = rovingTarget(event.key, h, totals.length);
    if (next === null) return;
    event.preventDefault();
    focused = next;
    chart.querySelectorAll<HTMLButtonElement>("button.col")[next]?.focus();
  }
</script>

<div
  class="chart"
  class:desktop
  role="group"
  aria-label={strings.ui.chartLabel}
  bind:this={chart}
  style="grid-template-columns: {columns}; grid-template-rows: {template}"
>
  {#if windows}
    {#each strip as seg (seg.start)}
      <div class="window" class:night={seg.on} style="grid-row: 1; {col(seg.start, seg.end)}">
        {seg.on ? windows.night : windows.day}
      </div>
    {/each}
  {/if}

  {#each hours as h (h)}
    {#if onselect}
      <button
        type="button"
        class="col {shade(h)}"
        class:now={h === now}
        class:selected={h === selected}
        style="grid-row: {rowNow} / {lastRow + 1}; {col(h)}"
        aria-label={label(h)}
        aria-pressed={h === selected}
        tabindex={h === stop ? 0 : -1}
        onclick={() => onselect(h)}
        onfocus={() => (focused = h)}
        onkeydown={(event) => onkeydown(event, h)}
      ></button>
    {:else}
      <div
        class="col {shade(h)}"
        class:now={h === now}
        style="grid-row: {rowNow} / {lastRow + 1}; {col(h)}"
        role="img"
        aria-label={label(h)}
      ></div>
    {/if}
  {/each}

  {#if now !== null && now >= 0 && now < totals.length}
    <span class="now-mark" aria-hidden="true" style="grid-row: {rowNow}; {col(now)}">{strings.ui.now}</span>
  {/if}

  {#each hours as h (h)}
    {#if desktop}
      <span class="price" class:bold={h === now} aria-hidden="true" style="grid-row: {rowPrice}; {col(h)}"
        >{Math.round(totals[h])}</span
      >
    {/if}
    <div class="bar-cell" aria-hidden="true" style="grid-row: {rowBars}; {col(h)}">
      <div class="bar {tiers[h]}" style="height: {max > 0 ? (Math.max(0, totals[h]) / max) * 100 : 0}%"></div>
    </div>
  {/each}

  <div class="axis" aria-hidden="true" style="grid-row: {rowAxis}; grid-column: {c0} / {c0 + totals.length}">
    {#each hours.filter((h) => h % axisEvery === 0) as h (h)}
      <span style="left: {(h / totals.length) * 100}%">{hourName(h).slice(0, 2)}</span>
    {/each}
  </div>

  {#each appliances as row, i (row.name)}
    {#if desktop}
      <div class="name-col" style="grid-row: {trackRow(i)}; grid-column: 1">
        {#if row.href}
          <a href={row.href}>{row.name}</a>
        {:else}
          <span class="name">{row.name}</span>
        {/if}
        {#if row.limit}<span class="limit">{row.limit}</span>{/if}
      </div>
    {:else}
      <div class="name-row" style="grid-row: {trackRow(i) - 1}; grid-column: {c0} / {c0 + totals.length}">
        {row.name}
      </div>
    {/if}
    {#each joinRuns(row.hours.slice(0, totals.length)) as run (run.start)}
      <div class="run" class:on={run.on} class:off={!run.on} aria-hidden="true"
        style="grid-row: {trackRow(i)}; {col(run.start, run.end)}"></div>
    {/each}
    {#each hours as h (h)}
      {@const state = applianceState(row, h)}
      {#if state === "forcedOn" || state === "forcedOff"}
        <div class="mark" class:forced-on={state === "forcedOn"} class:forced-off={state === "forcedOff"}
          aria-hidden="true" style="grid-row: {trackRow(i)}; {col(h)}"></div>
      {/if}
    {/each}
  {/each}
</div>

<style>
  .chart {
    display: grid;
    column-gap: 0;
    font-size: 11px;
    color: var(--ink);
  }

  .window {
    margin: 0 1px 6px;
    padding: 2px 6px;
    border-radius: 6px;
    background: var(--z2);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
    font-weight: 600;
  }

  .window.night {
    background: var(--n2);
  }

  .col {
    z-index: 0;
    border: 0;
    padding: 0;
    margin: 0;
    font: inherit;
    color: inherit;
  }

  button.col {
    cursor: pointer;
  }

  .z1 { background: var(--z1); }
  .z2 { background: var(--z2); }
  .n1 { background: var(--n1); }
  .n2 { background: var(--n2); }

  .col.now {
    outline: 2px solid var(--ink);
    outline-offset: -2px;
  }

  .col.selected {
    box-shadow: inset 0 0 0 3px var(--mut);
  }

  .col:focus-visible {
    outline: 2px solid var(--ink);
    outline-offset: -2px;
    box-shadow: inset 0 0 0 4px var(--card);
  }

  /* Everything drawn over the columns lets clicks through to them. */
  .now-mark,
  .price,
  .bar-cell,
  .axis,
  .name-row,
  .run,
  .mark {
    position: relative;
    z-index: 1;
    pointer-events: none;
  }

  .now-mark {
    justify-self: center;
    font-weight: 700;
    white-space: nowrap;
    padding-top: 4px;
  }

  .price {
    justify-self: center;
    align-self: end;
    padding-bottom: 2px;
  }

  .price.bold {
    font-weight: 700;
  }

  .bar-cell {
    display: flex;
    align-items: flex-end;
    padding: 4px 2px 0;
  }

  .bar {
    width: 100%;
    min-height: 2px;
    border-radius: 3px 3px 0 0;
  }

  .bar.cheap { background: var(--cheap); }
  .bar.normal { background: var(--norm); }
  .bar.expensive { background: var(--exp); }

  .axis {
    height: 16px;
    margin-top: 2px;
  }

  .axis span {
    position: absolute;
    top: 0;
    padding-left: 2px;
    color: var(--ink);
  }

  .name-row {
    font-size: 12px;
    font-weight: 600;
    padding: 6px 4px 2px;
  }

  .name-col {
    display: flex;
    flex-direction: column;
    justify-content: center;
    padding-right: 10px;
    font-size: 12px;
  }

  .name-col a,
  .name-col .name {
    font-weight: 600;
  }

  .limit {
    color: var(--mut);
  }

  .run {
    align-self: center;
  }

  .run.on {
    height: 14px;
    margin: 0 1px;
    border-radius: var(--radius-pill);
    background: var(--on);
  }

  .run.off {
    height: 2px;
    background: var(--offl);
  }

  .mark {
    align-self: center;
    height: 14px;
    margin: 0 1px;
  }

  .mark.forced-on {
    border: 2px solid var(--ink);
    border-radius: 4px;
  }

  .mark.forced-off {
    border: 2px dashed var(--ink);
    border-radius: 2px;
  }

  .desktop .name-row {
    display: none;
  }
</style>
