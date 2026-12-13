<!-- "Peaks by month" (PDS-097) on #/usage: the average of each month's top
     peaks (GET /api/ui/history/peaks, up to 13 months) as bars filled by the
     same capacity-step bins as the heatmap, reference lines at the step
     bounds, and a table that is the accessible form of the chart. The realtime
     maximum is not shown (instantaneous, not what is billed). -->
<script lang="ts">
  import { untrack } from "svelte";
  import type { ApiClient, Schemas } from "../../api/client";
  import Banner from "../../components/ui/Banner.svelte";
  import Skeleton from "../../components/ui/Skeleton.svelte";
  import { binLabels, localMonth, monthBars, stepOf } from "../../domain/heatmap";
  import { strings } from "../../strings";

  let {
    client,
    bounds,
    steps,
  }: { client: ApiClient; bounds: number[]; steps: Schemas["CapacityStepOut"][] } = $props();

  const p = strings.usage.peaks;

  let data = $state<Schemas["HistoryPeaks"] | null>(null);
  let failed = $state(false);

  async function load() {
    try {
      data = await client.get("/api/ui/history/peaks", { query: { months: 13, top: 3 } });
      failed = false;
    } catch {
      failed = true;
    }
  }

  $effect(() => {
    untrack(() => void load());
  });

  const chart = $derived(data ? monthBars(data.months, bounds, localMonth()) : null);
  const labels = $derived(binLabels(bounds));

  function chip(kw: number, bin: number): string {
    const step = stepOf(steps, kw);
    return step ? p.stepChip(step.index, step.range) : labels[bin - 1];
  }
</script>

<section class="card" aria-labelledby="usage-peaks-month">
  <h2 id="usage-peaks-month">{p.title}</h2>

  {#if failed}
    <Banner title={p.loadFailed} actionLabel={p.retry} onaction={load} />
  {/if}

  {#if !chart}
    {#if !failed}
      <Skeleton height="10rem" label={p.loading} />
    {/if}
  {:else if chart.bars.length === 0}
    <p class="mut">{p.none}</p>
  {:else}
    <div class="chart" role="img" aria-label={p.chartLabel(chart.bars.length)}>
      <div class="plot">
        {#each chart.lines as line (line.kw)}
          <div class="line" style="bottom: {line.pct}%">
            <span>{p.kw(String(line.kw))}</span>
          </div>
        {/each}
        {#each chart.bars as bar (bar.month)}
          <div class="column">
            <span class="value">{bar.text}</span>
            <div class="bar" data-bin={bar.bin} style="height: {bar.pct}%"></div>
          </div>
        {/each}
      </div>
      <div class="months">
        {#each chart.bars as bar, i (bar.month)}
          <span>
            {bar.short}
            {#if i === 0 || bar.short === "Jan"}<small>{bar.year}</small>{/if}
            {#if bar.soFar}<small>{p.soFar}</small>{/if}
          </span>
        {/each}
      </div>
    </div>

    <table>
      <thead>
        <tr>
          <th scope="col">{p.month}</th>
          <th scope="col">{p.average}</th>
          <th scope="col">{p.step}</th>
          <th scope="col" class="top">{p.top}</th>
        </tr>
      </thead>
      <tbody>
        {#each chart.bars as bar (bar.month)}
          <tr>
            <th scope="row">
              {bar.long}
              {#if bar.soFar}<span class="tag">{p.soFar}</span>{/if}
            </th>
            <td class="num">{p.kw(bar.text)}</td>
            <td><span class="chip" data-bin={bar.bin}>{chip(bar.kw, bar.bin)}</span></td>
            <td class="top">{bar.top ?? "–"}</td>
          </tr>
        {/each}
      </tbody>
    </table>
  {/if}
</section>

<style>
  .card {
    display: grid;
    gap: 10px;
    align-content: start;
    background: var(--card);
    border: 1px solid var(--line);
    border-radius: var(--radius-card);
    padding: var(--gap-page);
  }

  h2 {
    margin: 0;
    font-size: 0.875rem;
    color: var(--mut);
    font-weight: 600;
  }

  .mut {
    margin: 0;
    color: var(--mut);
  }

  .chart {
    display: grid;
    gap: 4px;
  }

  .plot {
    position: relative;
    display: flex;
    align-items: flex-end;
    gap: 4px;
    height: 10rem;
    margin-top: 1.25rem;
    border-bottom: 1px solid var(--offl);
  }

  .line {
    position: absolute;
    left: 0;
    right: 0;
    border-top: 1px dashed var(--offl);
    pointer-events: none;
  }

  .line span {
    position: absolute;
    right: 0;
    bottom: 1px;
    font-size: 0.6875rem;
    color: var(--mut);
    background: var(--card);
    padding: 0 2px;
  }

  .column {
    position: relative;
    flex: 1;
    display: flex;
    flex-direction: column;
    justify-content: flex-end;
    align-items: stretch;
    height: 100%;
  }

  .value {
    text-align: center;
    font-size: 0.6875rem;
    font-variant-numeric: tabular-nums;
    color: var(--ink);
  }

  .bar {
    border-radius: 4px 4px 0 0;
    min-height: 2px;
  }

  .months {
    display: flex;
    gap: 4px;
  }

  .months span {
    flex: 1;
    display: grid;
    text-align: center;
    font-size: 0.6875rem;
    color: var(--mut);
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

  table {
    width: 100%;
    border-collapse: collapse;
    font-size: 0.875rem;
  }

  th,
  td {
    text-align: left;
    padding: 6px 4px;
    border-bottom: 1px solid var(--line);
  }

  thead th {
    color: var(--mut);
    font-weight: 600;
  }

  tbody th {
    font-weight: 400;
  }

  .num {
    font-variant-numeric: tabular-nums;
  }

  .tag {
    margin-left: 6px;
    font-size: 0.75rem;
    color: var(--mut);
  }

  .chip {
    display: inline-block;
    padding: 1px 8px;
    border-radius: var(--radius-pill);
    font-size: 0.75rem;
    font-weight: 600;
    white-space: nowrap;
  }

  /* Phone: the table collapses to month, average and step. */
  @media (max-width: 599px) {
    .top {
      display: none;
    }
  }
</style>
