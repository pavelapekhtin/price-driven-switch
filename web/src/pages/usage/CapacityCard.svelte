<!-- Capacity card (PDS-104), the first card on #/usage: the month's capacity
     step with its price, a gauge over the step's range with headroom both ways,
     the peaks the step averages and the protection state. Prices come from the
     tariff in force (GET /api/ui/capacity); nothing here is hard-coded. The
     switch for protection lives only on the Settings page. Re-reads every 60 s
     while the tab is visible. -->
<script lang="ts">
  import { untrack } from "svelte";
  import type { ApiClient, Schemas } from "../../api/client";
  import Banner from "../../components/ui/Banner.svelte";
  import Skeleton from "../../components/ui/Skeleton.svelte";
  import {
    capacityView,
    gaugePercent,
    headroomDownText,
    headroomUpText,
    kw1,
    missingPeaks,
    nearNextStep,
    peakLabel,
    stepChip,
    stepRange,
  } from "../../domain/capacity";
  import { pollWhileVisible } from "../../domain/poll";
  import { href } from "../../router";
  import { strings } from "../../strings";

  let { client, intervalMs = 60_000 }: { client: ApiClient; intervalMs?: number } = $props();

  const u = strings.usage.capacity;

  let data = $state<Schemas["CapacityResponse"] | null>(null);
  let failed = $state(false);

  async function load() {
    try {
      data = await client.get("/api/ui/capacity");
      failed = false;
    } catch {
      failed = true;
    }
  }

  $effect(() => {
    untrack(() => void load());
    return pollWhileVisible(() => void load(), intervalMs);
  });

  const view = $derived(data ? capacityView(data) : null);
  const missing = $derived(data ? missingPeaks(data) : null);
</script>

<section class="card" aria-labelledby="usage-capacity">
  <h2 id="usage-capacity">{u.title}</h2>

  {#if failed}
    <Banner title={u.loadFailed} actionLabel={u.retry} onaction={load} />
  {/if}

  {#if !data}
    {#if !failed}
      <Skeleton height="1.5rem" width="60%" label={u.loading} />
      <Skeleton height="10px" />
      <Skeleton height="4rem" />
    {/if}
  {:else if view === "no-tariff"}
    <p class="empty">{u.noTariff}</p>
  {:else if view === "no-peaks" || !data.step || data.average_kw === null}
    <p class="empty">{u.noPeaks}</p>
  {:else}
    {@const step = data.step}
    {@const avg = data.average_kw}
    {@const near = nearNextStep(data)}
    {@const down = headroomDownText(data)}
    <p class="chip">{stepChip(step)}</p>

    <p class="average"><strong>{u.average(kw1(avg))}</strong></p>
    <p class:warn={near}>
      {#if near}<strong>{strings.dashboard.capacity.near}:</strong>{/if}
      {headroomUpText(data)}
    </p>
    {#if down}<p class="mut">{down}</p>{/if}

    <div class="gauge" role="img" aria-label={u.gaugeLabel(kw1(avg), stepRange(step))}>
      <div class="track" class:near>
        <span class="fill" style="width: {gaugePercent(avg, step)}%"></span>
        {#if data.protect && data.soft_cap_kw !== null}
          <span class="cap" style="left: {gaugePercent(data.soft_cap_kw, step)}%"></span>
        {/if}
        <span class="marker" style="left: {gaugePercent(avg, step)}%"></span>
      </div>
      <div class="ends" aria-hidden="true">
        <span>{kw1(step.lower_kw)}</span>
        {#if data.protect && data.soft_cap_kw !== null}
          <span class="mut">{u.softCap(kw1(data.soft_cap_kw))}</span>
        {/if}
        <span>{step.upper_kw === null ? "" : kw1(step.upper_kw)}</span>
      </div>
    </div>

    <h3 id="usage-peaks">{u.peaksTitle}</h3>
    <ol class="peaks" aria-labelledby="usage-peaks">
      {#each data.peaks as peak (peak.start)}
        <li class:live={peak.live}>
          <span>{peakLabel(peak)}</span>
          {#if peak.live}<span class="tag">{u.live}</span>{/if}
          <strong>{u.peakKw(kw1(peak.kw))}</strong>
        </li>
      {/each}
    </ol>
    {#if missing}<p class="mut">{u.incomplete(missing.have, missing.of)}</p>{/if}
  {/if}

  {#if data && view !== "no-tariff"}
    <p class="protect">
      {#if data.protect}
        {data.soft_cap_kw !== null ? u.protectOn(kw1(data.soft_cap_kw)) : u.protectOnNoCap}
      {:else}
        {u.protectOff}
        <a href={href({ name: "settings" })}>{u.protectLink}</a>
      {/if}
    </p>
  {/if}

  <p class="note">{u.note}</p>
</section>

<style>
  .card {
    display: grid;
    gap: 8px;
    align-content: start;
    background: var(--card);
    border: 1px solid var(--line);
    border-radius: var(--radius-card);
    padding: var(--gap-page);
  }

  h2,
  h3 {
    margin: 0;
    font-size: 0.875rem;
    color: var(--mut);
    font-weight: 600;
  }

  h3 {
    margin-top: 8px;
  }

  p {
    margin: 0;
  }

  .chip {
    justify-self: start;
    padding: 2px 10px;
    font-size: 0.875rem;
    font-weight: 600;
    border: 1px solid var(--line);
    border-radius: var(--radius-pill);
    background: var(--z1);
  }

  .average {
    font-size: 1.5rem;
    font-variant-numeric: tabular-nums;
  }

  .mut,
  .note,
  .empty {
    color: var(--mut);
  }

  .note {
    font-size: 0.875rem;
  }

  .warn {
    color: var(--warn);
  }

  .gauge {
    display: grid;
    gap: 4px;
  }

  .track {
    position: relative;
    height: 10px;
    border-radius: var(--radius-pill);
    background: var(--z2);
  }

  .fill {
    position: absolute;
    inset: 0 auto 0 0;
    border-radius: var(--radius-pill);
    background: var(--on);
  }

  .near .fill {
    background: var(--warn);
  }

  .marker,
  .cap {
    position: absolute;
    top: -4px;
    bottom: -4px;
    width: 0;
    transform: translateX(-1px);
  }

  .marker {
    border-left: 3px solid var(--ink);
  }

  .cap {
    border-left: 2px dashed var(--mut);
  }

  .ends {
    display: flex;
    justify-content: space-between;
    gap: 8px;
    font-size: 0.75rem;
    color: var(--mut);
    font-variant-numeric: tabular-nums;
  }

  .peaks {
    display: grid;
    gap: 6px;
    list-style: none;
    padding: 0;
    margin: 0;
  }

  .peaks li {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 4px 10px;
    min-height: var(--hit);
    padding: 0 12px;
    border: 1px solid var(--line);
    border-radius: var(--radius-control);
  }

  .peaks strong {
    margin-left: auto;
    font-variant-numeric: tabular-nums;
  }

  /* The running hour is a projection: dashed outline plus a written tag. */
  .peaks li.live {
    border-style: dashed;
    border-color: var(--offl);
  }

  .tag {
    font-size: 0.75rem;
    color: var(--mut);
  }

  .protect a {
    margin-left: 6px;
  }
</style>
