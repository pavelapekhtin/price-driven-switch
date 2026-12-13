<!-- Heatmap card "When do we use power?" (PDS-097) on #/usage: a weekday by
     clock-hour grid of hourly kW from GET /api/ui/history/profile. Colours are
     anchored to the capacity steps (bins from the tariff, see
     domain/heatmap.ts), every cell prints its number, and cells with few
     readings get a dashed inner border and parentheses, never a lighter fill.
     Wide: 7 weekday rows by 24 hours; narrow (phone): the transpose. The grid
     is one tab stop (roving tabindex); arrows move, Enter or a tap selects. -->
<script lang="ts">
  import { tick, untrack } from "svelte";
  import type { ApiClient, Schemas } from "../../api/client";
  import Banner from "../../components/ui/Banner.svelte";
  import SegmentedControl from "../../components/ui/SegmentedControl.svelte";
  import Skeleton from "../../components/ui/Skeleton.svelte";
  import {
    binLabels,
    buildGrid,
    gridMove,
    type GridCell,
    type Layout,
    type Series,
    type Statistic,
  } from "../../domain/heatmap";
  import { strings } from "../../strings";

  let {
    client,
    bounds,
    layout,
    fewDays = null,
  }: { client: ApiClient; bounds: number[]; layout: Layout; fewDays?: number | null } = $props();

  const h = strings.usage.heatmap;
  const hs = strings.usage.history;

  const seriesOptions = [
    { value: "whole", label: h.whole },
    { value: "baseline", label: h.baseline },
  ] as const;
  const statOptions = [
    { value: "median", label: h.typical },
    { value: "p90", label: h.busy },
    { value: "max", label: h.highest },
  ] as const;
  const windowOptions = [
    { value: "30", label: h.days30 },
    { value: "90", label: h.days90 },
    { value: "365", label: h.months12 },
  ] as const;

  let series = $state<Series>("whole");
  let statistic = $state<Statistic>("p90");
  let days = $state<"30" | "90" | "365">("90");

  let profile = $state<Schemas["HistoryProfile"] | null>(null);
  let failed = $state(false);
  let request = 0;

  async function load() {
    const mine = ++request;
    const query = { series, days: Number(days) };
    try {
      const result = await client.get("/api/ui/history/profile", { query });
      if (mine !== request) return;
      profile = result;
      failed = false;
    } catch {
      if (mine === request) failed = true;
    }
  }

  $effect(() => {
    void series;
    void days;
    untrack(() => void load());
  });

  const grid = $derived(profile ? buildGrid(profile.cells, statistic, bounds, layout) : null);
  const legend = $derived(binLabels(bounds));
  const labelOf = (value: string, options: readonly { value: string; label: string }[]) =>
    options.find((o) => o.value === value)?.label ?? "";
  const gridLabel = $derived(h.gridLabel(labelOf(statistic, statOptions), labelOf(series, seriesOptions)));

  // Focus and selection are kept as weekday/hour, so they survive the transpose.
  let focus = $state({ weekday: 0, hour: 0 });
  let selected = $state<{ weekday: number; hour: number } | null>(null);
  let table = $state<HTMLTableElement>();

  const same = (a: { weekday: number; hour: number } | null, c: GridCell) =>
    a !== null && a.weekday === c.weekday && a.hour === c.hour;

  const selectedCell = $derived(
    grid && selected
      ? grid.rows.flatMap((r) => r.cells).find((c) => same(selected, c)) ?? null
      : null,
  );

  function select(cell: GridCell) {
    selected = { weekday: cell.weekday, hour: cell.hour };
    focus = { weekday: cell.weekday, hour: cell.hour };
  }

  async function onkeydown(event: KeyboardEvent, row: number, col: number) {
    if (!grid) return;
    const target = gridMove(event.key, row, col, grid.rows.length, grid.columns.length);
    if (!target) return;
    event.preventDefault();
    const cell = grid.rows[target[0]].cells[target[1]];
    focus = { weekday: cell.weekday, hour: cell.hour };
    await tick();
    table?.querySelector<HTMLButtonElement>(`button[data-key="${cell.weekday}:${cell.hour}"]`)?.focus();
  }
</script>

<div class="controls">
  <SegmentedControl
    label={h.series}
    options={seriesOptions}
    value={series}
    onchange={(v) => (series = v)}
  />
  <SegmentedControl
    label={h.statistic}
    options={statOptions}
    value={statistic}
    onchange={(v) => (statistic = v)}
  />
  <SegmentedControl
    label={h.window}
    options={windowOptions}
    value={days}
    onchange={(v) => (days = v)}
  />
</div>

{#if fewDays !== null}
  <Banner title={hs.fewDays(fewDays)} />
{/if}

{#if failed}
  <Banner title={h.loadFailed} actionLabel={h.retry} onaction={load} />
{/if}

{#if grid}
  <div class="scroll">
    <table role="grid" aria-label={gridLabel} class={layout} bind:this={table}>
      <thead>
        <tr>
          <th scope="col" class="corner">
            <span class="sr-only">{layout === "wide" ? h.weekday : h.hour}</span>
          </th>
          {#each grid.columns as column, i (i)}
            <th scope="col">
              <span aria-hidden="true">{column.label}</span>
              <span class="sr-only">{column.long}</span>
            </th>
          {/each}
        </tr>
      </thead>
      <tbody>
        {#each grid.rows as row, r (row.key)}
          <tr>
            <th scope="row">
              <span aria-hidden="true">{row.header}</span>
              <span class="sr-only">{row.long}</span>
            </th>
            {#each row.cells as cell, c (`${cell.weekday}:${cell.hour}`)}
              <td>
                <button
                  type="button"
                  data-key="{cell.weekday}:{cell.hour}"
                  data-bin={cell.bin ?? undefined}
                  class:uncertain={cell.uncertain}
                  aria-label={cell.label}
                  aria-pressed={same(selected, cell)}
                  tabindex={same(focus, cell) ? 0 : -1}
                  onclick={() => select(cell)}
                  onkeydown={(e) => onkeydown(e, r, c)}>{cell.text}</button
                >
              </td>
            {/each}
          </tr>
        {/each}
      </tbody>
    </table>
  </div>

  <p class="detail" aria-live="polite">{selectedCell ? selectedCell.label : h.pick}</p>

  <p class="legend-title" id="heat-legend">{h.legendTitle}</p>
  <ul class="legend" aria-labelledby="heat-legend">
    {#each legend as label, i (label)}
      <li><span class="swatch" data-bin={i + 1}></span>{label}</li>
    {/each}
    <li class="extra">
      <span class="swatch sample uncertain" aria-hidden="true">{h.fewExample}</span>{h.fewReadings}
    </li>
    <li class="extra">
      <span class="swatch sample" aria-hidden="true">{h.emptyMark}</span>{h.empty}
    </li>
  </ul>
{:else if !failed}
  <div class="skeletons">
    <Skeleton height="44px" label={h.loading} />
    {#each Array.from({ length: layout === "wide" ? 6 : 8 }) as _, i (i)}
      <Skeleton height="44px" />
    {/each}
  </div>
{/if}

<style>
  .controls {
    display: grid;
    gap: 8px;
  }

  @media (min-width: 900px) {
    .controls {
      grid-template-columns: repeat(3, minmax(0, 1fr));
    }
  }

  .skeletons {
    display: grid;
    gap: 4px;
  }

  .scroll {
    overflow-x: auto;
  }

  table {
    width: 100%;
    border-collapse: separate;
    border-spacing: 2px;
    table-layout: fixed;
    font-variant-numeric: tabular-nums;
  }

  table.wide {
    min-width: calc(3rem + 24 * 2.25rem);
  }

  th {
    font-size: 0.75rem;
    font-weight: 600;
    color: var(--mut);
    padding: 0;
  }

  thead th {
    text-align: left;
    height: 1.5rem;
  }

  tbody th {
    text-align: left;
    padding-right: 4px;
  }

  .corner,
  tbody th {
    width: 3rem;
  }

  td {
    padding: 0;
  }

  button {
    position: relative;
    display: block;
    width: 100%;
    min-height: var(--hit);
    padding: 0;
    font: inherit;
    font-size: 0.6875rem;
    color: var(--mut);
    background: transparent;
    border: 1px solid var(--line);
    border-radius: 4px;
    cursor: pointer;
  }

  .narrow button {
    font-size: 0.875rem;
  }

  button[data-bin] {
    border-color: transparent;
  }

  button[aria-pressed="true"] {
    box-shadow: 0 0 0 2px var(--ink);
  }

  [data-bin="1"] {
    background: var(--heat-1);
    color: var(--heat-on-1);
  }
  [data-bin="2"] {
    background: var(--heat-2);
    color: var(--heat-on-2);
  }
  [data-bin="3"] {
    background: var(--heat-3);
    color: var(--heat-on-3);
  }
  [data-bin="4"] {
    background: var(--heat-4);
    color: var(--heat-on-4);
  }
  [data-bin="5"] {
    background: var(--heat-5);
    color: var(--heat-on-5);
  }

  /* Few readings: a dashed inner border in the text colour (4.5:1 on every
     fill), never a lighter fill. */
  .uncertain::after {
    content: "";
    position: absolute;
    inset: 3px;
    border: 2px dashed currentColor;
    border-radius: 2px;
    pointer-events: none;
  }

  .detail {
    margin: 0;
    min-height: 1.5em;
  }

  .legend-title {
    margin: 0;
    font-size: 0.875rem;
    color: var(--mut);
  }

  .legend {
    display: flex;
    flex-wrap: wrap;
    gap: 6px 14px;
    list-style: none;
    padding: 0;
    margin: 0;
    font-size: 0.875rem;
  }

  .legend li {
    display: flex;
    align-items: center;
    gap: 6px;
  }

  .swatch {
    position: relative;
    display: inline-block;
    width: 1.25rem;
    height: 1.25rem;
    border-radius: 4px;
    border: 1px solid var(--line);
  }

  .swatch[data-bin] {
    border-color: transparent;
  }

  .sample {
    width: auto;
    min-width: 2.75rem;
    height: 1.75rem;
    line-height: 1.75rem;
    text-align: center;
    font-size: 0.75rem;
    color: var(--mut);
  }

  .sample.uncertain {
    color: var(--ink);
  }

  .sr-only {
    position: absolute;
    width: 1px;
    height: 1px;
    overflow: hidden;
    clip-path: inset(50%);
    white-space: nowrap;
  }
</style>
