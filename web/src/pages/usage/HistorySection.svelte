<!-- Consumption history on #/usage (PDS-097): the heatmap card, the monthly
     peaks card and the history status line, after the capacity card. Reads
     GET /api/ui/history/status first: recording off or no data shows one
     sentence and a link to Settings; during the first backfill (no sync yet)
     it re-reads the status every 10 s while visible until a sync is recorded.
     The colour bins come from the tariff's steps in GET /api/ui/capacity
     (2/5/10/15 kW when that fails or there is no tariff). The wrapper uses
     display: contents so the cards sit in the Usage page's grid. -->
<script lang="ts">
  import { untrack } from "svelte";
  import type { ApiClient, Schemas } from "../../api/client";
  import Banner from "../../components/ui/Banner.svelte";
  import Skeleton from "../../components/ui/Skeleton.svelte";
  import {
    coverageText,
    coveredDays,
    heatBounds,
    historyView,
    localDate,
    localTime,
    type Layout,
  } from "../../domain/heatmap";
  import { pollWhileVisible } from "../../domain/poll";
  import { href } from "../../router";
  import { strings } from "../../strings";
  import HeatmapCard from "./HeatmapCard.svelte";
  import PeaksCard from "./PeaksCard.svelte";

  let {
    client,
    layout,
    statusIntervalMs = 10_000,
  }: { client: ApiClient; layout?: Layout; statusIntervalMs?: number } = $props();

  const hs = strings.usage.history;
  const h = strings.usage.heatmap;

  let status = $state<Schemas["HistoryStatus"] | null>(null);
  let failed = $state(false);
  let steps = $state<Schemas["CapacityStepOut"][] | null>(null);

  async function loadStatus() {
    try {
      status = await client.get("/api/ui/history/status");
      failed = false;
    } catch {
      failed = true;
    }
  }

  async function loadSteps() {
    try {
      steps = (await client.get("/api/ui/capacity")).steps ?? [];
    } catch {
      steps = [];
    }
  }

  $effect(() => {
    untrack(() => {
      void loadStatus();
      void loadSteps();
    });
  });

  const view = $derived(status ? historyView(status) : null);

  $effect(() => {
    if (view !== "backfill") return;
    return pollWhileVisible(() => void loadStatus(), statusIntervalMs);
  });

  // Below 1000px (phones, tablets, narrow windows) the grid is transposed so
  // 24 hour columns never need side-scrolling; a layout prop (tests) wins.
  let wide = $state(true);
  $effect(() => {
    if (layout) return;
    const media = window.matchMedia?.("(min-width: 1000px)");
    const onMedia = () => (wide = media?.matches ?? true);
    onMedia();
    media?.addEventListener("change", onMedia);
    return () => media?.removeEventListener("change", onMedia);
  });
  const shape = $derived<Layout>(layout ?? (wide ? "wide" : "narrow"));

  const bounds = $derived(heatBounds(steps));
  const fewDays = $derived(status && coveredDays(status) < 7 ? coveredDays(status) : null);
</script>

<div class="history">
  <section class="card heatmap" aria-labelledby="usage-heatmap">
    <h2 id="usage-heatmap">{h.title}</h2>

    {#if failed}
      <Banner title={hs.statusFailed} actionLabel={hs.retry} onaction={loadStatus} />
    {/if}

    {#if view === "off" || view === "empty"}
      <p class="mut">
        {view === "off" ? hs.off : hs.empty}
        <a href={href({ name: "settings" })}>{hs.settingsLink}</a>
      </p>
    {:else if view === "backfill"}
      <p class="mut">{hs.backfill}</p>
      <div class="skeletons">
        {#each Array.from({ length: 4 }) as _, i (i)}
          <Skeleton height="44px" />
        {/each}
      </div>
    {:else if view === "ok" && steps !== null}
      <HeatmapCard {client} {bounds} layout={shape} {fewDays} />
    {:else if !failed}
      <div class="skeletons">
        <Skeleton height="44px" label={h.loading} />
        {#each Array.from({ length: 4 }) as _, i (i)}
          <Skeleton height="44px" />
        {/each}
      </div>
    {/if}
  </section>

  {#if view === "ok" && steps !== null}
    <PeaksCard {client} {bounds} {steps} />
  {/if}

  {#if view === "ok" && status}
    <p class="status-line">
      {hs.recordingOn} · {coverageText(status)}, {status.last_sync_at
        ? hs.synced(localTime(status.last_sync_at))
        : hs.notSynced}{#if status.first_hour}{" · "}{hs.firstHour(
          localDate(status.first_hour),
        )}{/if}
    </p>
  {/if}
</div>

<style>
  .history {
    display: contents;
  }

  .card {
    display: grid;
    gap: 10px;
    align-content: start;
    min-width: 0;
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

  .mut a {
    margin-left: 6px;
  }

  .skeletons {
    display: grid;
    gap: 4px;
  }

  .status-line {
    margin: 0;
    font-size: 0.875rem;
    color: var(--mut);
  }

  /* Desktop: the heatmap and peaks span both columns; the status line sits
     beside the capacity card. */
  @media (min-width: 900px) {
    .heatmap,
    .history > :global(section:not(.heatmap)) {
      grid-column: 1 / -1;
    }

    .status-line {
      grid-column: 2;
      grid-row: 1;
      align-self: start;
      padding: var(--gap-page);
      background: var(--card);
      border: 1px solid var(--line);
      border-radius: var(--radius-card);
    }
  }
</style>
