<!-- Dashboard (docs/design/README.md, "Dashboard"): price source, the price
     now, the power budget, the hour chart and the appliances now. Live power is
     polled every 10 s and paused while the tab is hidden; prices are refetched
     when the hour changes and after ~13:30 until tomorrow is published.
     Without a Tibber token the connect screen takes its place (first run). -->
<script lang="ts">
  import { onMount } from "svelte";
  import { api, type ApiClient, type Schemas } from "../api/client";
  import Banner from "../components/ui/Banner.svelte";
  import Connect from "./Connect.svelte";
  import HourChart from "../components/ui/HourChart.svelte";
  import Pill from "../components/ui/Pill.svelte";
  import SegmentedControl from "../components/ui/SegmentedControl.svelte";
  import Skeleton from "../components/ui/Skeleton.svelte";
  import TabSwitch from "../components/ui/TabSwitch.svelte";
  import TierChip from "../components/ui/TierChip.svelte";
  import {
    clockOf,
    gridWindows,
    hhmm,
    kw,
    limitText,
    nextCheapHour,
    powerState,
    pricesDue,
    untilText,
  } from "../domain/dashboard";
  import { currentHourIndex } from "../domain/currentHour";
  import { capacityView, gaugePercent, nearNextStep, stripText } from "../domain/capacity";
  import { pollWhileVisible } from "../domain/poll";
  import { cheaperCount, tiersFor } from "../domain/tiers";
  import { href } from "../router";
  import { strings } from "../strings";

  let { client = api }: { client?: ApiClient } = $props();

  type Day = "today" | "tomorrow";
  type Source = Schemas["PriceSettings"]["energy_source"];

  const t = strings.dashboard;
  const POWER_MS = 10_000;
  const CLOCK_MS = 30_000;
  const CAPACITY_MS = 60_000;

  let prices: Record<Day, Schemas["PricesResponse"] | null> = $state({ today: null, tomorrow: null });
  let schedules: Record<Day, Schemas["ScheduleResponse"] | null> = $state({ today: null, tomorrow: null });
  let status: Schemas["StatusResponse"] | null = $state(null);
  let priceSettings: Schemas["PriceSettings"] | null = $state(null);
  let capacity: Schemas["CapacityResponse"] | null = $state(null);
  let loadError: string | null = $state(null);
  let sourceError = $state(false);
  let pendingSource: Source | null = $state(null);
  let tab: Day = $state("today");
  let clock = $state(new Date());
  let lastPrices = new Date();
  let desktop = $state(false);

  // $derived.by: a closure, so TypeScript does not narrow `status` to null here.
  const noToken = $derived.by(() => status?.tibber_api.state === "no_token");
  const today = $derived(prices.today);
  const nowHour = $derived(today ? currentHourIndex(today.hours, clock) : null);
  const source: Source = $derived(pendingSource ?? today?.price_source ?? "spot");
  const totals = $derived(today?.hours.map((h) => h.total) ?? []);
  const nowPrice = $derived(today && nowHour !== null ? today.hours[nowHour] : null);
  const nowTier = $derived(nowPrice ? tiersFor(totals)[nowPrice.hour] : null);
  const nextCheap = $derived(nowPrice ? nextCheapHour(totals, nowPrice.hour) : null);
  const appliances = $derived(schedules.today?.appliances ?? []);
  const heldOff = $derived(appliances.filter((a) => a.current?.reason === "held_off").length);

  const shown = $derived(prices[tab]);
  const shownSchedule = $derived(schedules[tab]);
  const shownTotals = $derived(shown?.hours.map((h) => h.total) ?? []);
  const chartRows = $derived(
    (shownSchedule?.published ? shownSchedule.appliances : []).map((a) => ({
      name: a.name,
      hours: a.hours,
      forced: a.forced,
      limit: limitText(a),
      href: href({ name: "appliance", params: { name: a.name } }),
    })),
  );

  async function loadPrices() {
    try {
      const [pt, pm, st, sm] = await Promise.all([
        client.get("/api/ui/prices", { query: { day: "today" } }),
        client.get("/api/ui/prices", { query: { day: "tomorrow" } }),
        client.get("/api/ui/schedule", { query: { day: "today" } }),
        client.get("/api/ui/schedule", { query: { day: "tomorrow" } }),
      ]);
      prices = { today: pt, tomorrow: pm };
      schedules = { today: st, tomorrow: sm };
      loadError = null;
    } catch (err) {
      loadError = err instanceof Error ? err.message : String(err);
    } finally {
      lastPrices = new Date();
    }
  }

  async function loadStatus() {
    try {
      status = await client.get("/api/ui/status");
    } catch {
      // Keep the last reading; the strip shows its age.
    }
  }

  async function loadCapacity() {
    try {
      capacity = await client.get("/api/ui/capacity");
    } catch {
      // No strip rather than a stale or broken one; the Usage page shows errors.
      capacity = null;
    }
  }

  async function loadSettings() {
    try {
      priceSettings = (await client.get("/api/ui/settings")).price;
    } catch {
      priceSettings = null;
    }
  }

  async function chooseSource(next: Source) {
    if (next === source) return;
    sourceError = false;
    pendingSource = next;
    try {
      if (!priceSettings) await loadSettings();
      if (!priceSettings) throw new Error("no settings");
      priceSettings = await client.put("/api/ui/settings/price", {
        body: { ...priceSettings, energy_source: next },
      });
      await loadPrices();
    } catch {
      sourceError = true;
    } finally {
      pendingSource = null;
    }
  }

  async function connected() {
    await loadStatus();
    await Promise.all([loadPrices(), loadSettings()]);
  }

  function tick() {
    clock = new Date();
    if (document.hidden) return;
    if (pricesDue(lastPrices, clock, today?.tomorrow_published ?? false)) void loadPrices();
  }

  onMount(() => {
    void loadPrices();
    void loadStatus();
    void loadSettings();
    void loadCapacity();
    const stopCapacity = pollWhileVisible(() => void loadCapacity(), CAPACITY_MS);

    const power = setInterval(() => {
      if (!document.hidden) void loadStatus();
    }, POWER_MS);
    const hourly = setInterval(tick, CLOCK_MS);
    const onVisible = () => {
      if (document.hidden) return;
      void loadStatus();
      tick();
    };
    document.addEventListener("visibilitychange", onVisible);

    const media = window.matchMedia?.("(min-width: 900px)");
    const onMedia = () => (desktop = media?.matches ?? false);
    onMedia();
    media?.addEventListener("change", onMedia);

    return () => {
      stopCapacity();
      clearInterval(power);
      clearInterval(hourly);
      document.removeEventListener("visibilitychange", onVisible);
      media?.removeEventListener("change", onMedia);
    };
  });

  const stateOf = (a: Schemas["ApplianceSchedule"]) =>
    a.current?.reason === "held_off" ? "held" : a.current?.on ? "on" : "off";
</script>

{#if noToken}
  <Connect {client} onconnected={connected} />
{:else}
<div class="dash">
  <h1 class="sr-only">{strings.pages.dashboard}</h1>

  {#if loadError && !today}
    <Banner title={t.error.title} message={loadError} actionLabel={t.error.retry} onaction={loadPrices} />
  {/if}

  {#if today?.stale}
    {@const at = clockOf(today.fetched_at)}
    <Banner
      title={t.stale.title}
      message={at ? t.stale.message(at) : t.stale.unknown}
      actionLabel={t.stale.retry}
      onaction={loadPrices}
    />
  {/if}

  <div class="top">
    <section class="card hero" aria-label={t.hero.label} class:stale={today?.stale}>
      {#if !today}
        {#if !loadError}
          <Skeleton height="3rem" width="60%" label={t.loading} />
          <Skeleton height="1rem" width="80%" />
          <Skeleton height="1rem" width="50%" />
        {/if}
      {:else if nowPrice && nowTier}
        <p class="eyebrow">
          {t.hero.total}
          {#if today.stale}<span class="stale-tag">{t.hero.stale}</span>{/if}
        </p>
        <p class="price">
          <span class="value">{Math.round(nowPrice.total)}</span>
          <span class="unit">{t.hero.unit}</span>
        </p>
        <p class="chips">
          <TierChip tier={nowTier} />
          <span class="rate">{t.hero.gridRate[nowPrice.grid_rate]} · {Math.round(nowPrice.grid_rent)} øre</span>
        </p>
        <p>{t.hero.cheaper(cheaperCount(totals, nowPrice.hour), totals.length)}</p>
        <p>
          {nowTier === "cheap"
            ? t.hero.cheapNow
            : nextCheap !== null
              ? t.hero.nextCheap(hhmm(nextCheap))
              : t.hero.noCheapLeft}
        </p>
        <details>
          <summary>{t.hero.whatsIn}</summary>
          {#if today.include_grid_rent}
            {@const sum = nowPrice.energy + nowPrice.grid_rent || 1}
            <div class="split" aria-hidden="true">
              <span class="energy" style="width: {(Math.max(0, nowPrice.energy) / sum) * 100}%"></span>
              <span class="grid" style="width: {(nowPrice.grid_rent / sum) * 100}%"></span>
            </div>
            <dl>
              <dt>{t.hero.energy}</dt>
              <dd>{Math.round(nowPrice.energy)} øre</dd>
              <dt>{t.hero.grid}</dt>
              <dd>{Math.round(nowPrice.grid_rent)} øre</dd>
            </dl>
          {:else}
            <p>{t.hero.gridExcluded}</p>
          {/if}
          <p class="note">{t.hero.notIncluded}</p>
        </details>
      {/if}
    </section>

    <div class="side">
      <section class="card" aria-label={t.source.label}>
        <SegmentedControl
          label={t.source.label}
          options={[
            { value: "spot", label: t.source.spot },
            { value: "norgespris", label: t.source.norgespris },
          ]}
          value={source}
          onchange={chooseSource}
        />
        <p class="note">
          {source === "norgespris"
            ? t.source.noteNorgespris(priceSettings?.norgespris_rate ?? today?.norgespris_rate ?? 0)
            : t.source.noteSpot}
        </p>
        {#if sourceError}<p class="warn" role="alert">{t.source.saveFailed}</p>{/if}
      </section>

      <section class="card power" aria-label={t.power.label}>
        <h2>{t.power.label}</h2>
        {#if !status}
          <Skeleton height="1rem" />
        {:else}
          {@const state = powerState(status.power, status.subscription.connected, heldOff)}
          {#if state === "paused"}
            {@const since = clockOf(status.subscription.last_reading_at)}
            <p class="warn">{since ? t.power.pausedSince(since) : t.power.paused}</p>
          {:else}
            {@const p = status.power}
            {#if p.power_w !== null}
              <div class="meter" aria-hidden="true">
                <span style="width: {Math.min(100, (p.power_w / (p.budget_kw * 1000 || 1)) * 100)}%"></span>
              </div>
              <p class="draw">
                <strong>{t.power.draw(kw(p.power_w), p.budget_kw.toFixed(1))}</strong>
                {#if p.headroom_w !== null}<span>{t.power.headroom(kw(p.headroom_w))}</span>{/if}
              </p>
            {/if}
            <p class:warn={state === "limiting"}>
              {state === "disabled" ? t.power.disabled : state === "limiting" ? t.power.limiting(heldOff) : t.power.ok}
            </p>
          {/if}
        {/if}
      </section>

      {#if capacity && capacityView(capacity) !== "no-tariff"}
        {@const c = capacity}
        {@const near = nearNextStep(c)}
        <a class="card capacity" class:near href={href({ name: "usage" })}>
          <span class="cap-line">
            {#if near}<strong class="warn">{t.capacity.near}:</strong>{/if}
            {stripText(c)}
          </span>
          {#if c.step && c.average_kw !== null}
            <span class="meter cap-meter" aria-hidden="true">
              <span class="fill" style="width: {gaugePercent(c.average_kw, c.step)}%"></span>
              {#if c.protect && c.soft_cap_kw !== null}
                <span class="cap" style="left: {gaugePercent(c.soft_cap_kw, c.step)}%"></span>
              {/if}
            </span>
          {/if}
        </a>
      {/if}
    </div>
  </div>

  <section class="card chart" aria-label={t.chart.label}>
    <div class="chart-head">
      <TabSwitch
        label={t.chart.tabs}
        tabs={[
          { value: "today", label: t.chart.today },
          { value: "tomorrow", label: t.chart.tomorrow },
        ]}
        value={tab}
        onchange={(v) => (tab = v)}
      />
      {#if shown?.published && shownTotals.length}
        <p class="range">
          <span>{t.chart.low(Math.round(Math.min(...shownTotals)))}</span>
          <span>{t.chart.high(Math.round(Math.max(...shownTotals)))}</span>
        </p>
      {/if}
    </div>
    {#if !shown}
      {#if !loadError}<Skeleton height="200px" />{/if}
    {:else if !shown.published}
      <div class="empty">
        <strong>{t.chart.notPublished}</strong>
        <p>{t.chart.notPublishedBody}</p>
        <button type="button" onclick={loadPrices}>{t.chart.checkNow}</button>
      </div>
    {:else}
      <HourChart
        totals={shownTotals}
        night={shown.hours.map((h) => h.night)}
        appliances={chartRows}
        now={tab === "today" ? nowHour : null}
        layout={desktop ? "desktop" : "phone"}
        windows={gridWindows(shown.hours)}
      />
      <ul class="legend" aria-label={t.chart.legend}>
        <li><span class="sw cheap"></span>{strings.ui.tierChip.cheap}</li>
        <li><span class="sw normal"></span>{strings.ui.tierChip.normal}</li>
        <li><span class="sw expensive"></span>{strings.ui.tierChip.expensive}</li>
        <li><span class="sw on"></span>{t.chart.on}</li>
        <li><span class="sw off"></span>{t.chart.off}</li>
      </ul>
    {/if}
  </section>

  <section class="apps" aria-label={t.appliances.label}>
    <h2>{t.appliances.label}</h2>
    {#if schedules.today && appliances.length === 0}
      <p class="card">
        {t.appliances.none}
        <a href={href({ name: "settings" })}>{t.appliances.add}</a>
      </p>
    {:else}
      <ul>
        {#each appliances as a (a.name)}
          <li>
            <a class="card app" href={href({ name: "appliance", params: { name: a.name } })}>
              <span class="name">{a.name}</span>
              <Pill state={stateOf(a)} />
              {#if a.current}
                <span class="until">{untilText(a.current.on, a.current.next_change, schedules.today?.date ?? "")}</span>
              {/if}
              <span class="limit">{limitText(a)}</span>
            </a>
          </li>
        {/each}
      </ul>
    {/if}
  </section>
</div>
{/if}

<style>
  .dash {
    display: grid;
    gap: var(--gap-page);
  }

  .sr-only {
    position: absolute;
    width: 1px;
    height: 1px;
    overflow: hidden;
    clip-path: inset(50%);
    white-space: nowrap;
  }

  .card {
    background: var(--card);
    border: 1px solid var(--line);
    border-radius: var(--radius-card);
    padding: var(--gap-page);
  }

  .top,
  .side {
    display: grid;
    gap: var(--gap-page);
  }

  /* Phone order: price source, hero, power budget, capacity step. */
  .top {
    grid-template-areas: "source" "hero" "power" "capacity";
  }

  .side {
    display: contents;
  }

  .side > :first-child {
    grid-area: source;
  }

  .hero {
    grid-area: hero;
    display: grid;
    gap: 6px;
  }

  .power {
    grid-area: power;
  }

  .capacity {
    grid-area: capacity;
    display: grid;
    gap: 8px;
    min-height: var(--hit);
    text-decoration: none;
    color: var(--ink);
  }

  .capacity:hover {
    border-color: var(--offl);
  }

  .capacity.near {
    border-color: var(--warn);
  }

  .cap-meter {
    position: relative;
    overflow: visible;
  }

  .cap-meter .fill {
    border-radius: var(--radius-pill);
    background: var(--on);
  }

  .near .cap-meter .fill {
    background: var(--warn);
  }

  .cap-meter .cap {
    position: absolute;
    top: -3px;
    bottom: -3px;
    border-left: 2px dashed var(--mut);
  }

  h2 {
    margin: 0 0 6px;
    font-size: 0.875rem;
    color: var(--mut);
    font-weight: 600;
  }

  p {
    margin: 0;
  }

  .eyebrow,
  .note,
  .rate,
  .range,
  .until,
  .limit {
    color: var(--mut);
    font-size: 0.875rem;
  }

  .note {
    margin-top: 8px;
  }

  .warn {
    color: var(--warn);
  }

  .price {
    display: flex;
    align-items: baseline;
    gap: 8px;
  }

  .value {
    font-size: 3.5rem;
    font-weight: 800;
    line-height: 1;
    font-variant-numeric: tabular-nums;
  }

  /* Stale prices: dimmed value, a written "Stale" label and a dashed
     outline, so the state is not carried by colour alone. */
  .hero.stale {
    border: 1px dashed var(--warn);
  }

  .stale .value {
    opacity: 0.55;
  }

  .stale-tag {
    margin-left: 8px;
    padding: 0 8px;
    font-size: 0.75rem;
    font-weight: 600;
    color: var(--warn);
    border: 1px dashed var(--warn);
    border-radius: var(--radius-pill);
  }

  .unit {
    color: var(--mut);
  }

  .chips {
    display: flex;
    align-items: center;
    gap: 10px;
    flex-wrap: wrap;
  }

  details summary {
    min-height: var(--hit);
    display: flex;
    align-items: center;
    cursor: pointer;
    font-weight: 600;
  }

  .split,
  .meter {
    display: flex;
    height: 10px;
    border-radius: var(--radius-pill);
    overflow: hidden;
    background: var(--z2);
  }

  .split .energy {
    background: var(--ink);
  }

  .split .grid {
    background: var(--offl);
  }

  .meter span {
    background: var(--on);
  }

  dl {
    display: grid;
    grid-template-columns: auto auto;
    justify-content: start;
    gap: 2px 16px;
    margin: 8px 0 0;
  }

  dd {
    margin: 0;
    font-variant-numeric: tabular-nums;
  }

  .draw {
    display: flex;
    justify-content: space-between;
    gap: 8px;
    flex-wrap: wrap;
    margin-top: 8px;
  }

  .chart-head {
    display: flex;
    justify-content: space-between;
    align-items: end;
    flex-wrap: wrap;
    gap: 8px;
    margin-bottom: 12px;
  }

  .range {
    display: flex;
    gap: 12px;
  }

  .empty {
    display: grid;
    gap: 8px;
    justify-items: start;
    padding: 24px 0;
  }

  .empty p {
    color: var(--mut);
  }

  .empty button {
    min-height: var(--hit);
    padding: 0 14px;
    font: inherit;
    font-weight: 600;
    color: var(--ink);
    background: var(--card);
    border: 1px solid var(--offl);
    border-radius: var(--radius-control);
    cursor: pointer;
  }

  .legend {
    display: flex;
    flex-wrap: wrap;
    gap: 6px 14px;
    list-style: none;
    padding: 0;
    margin: 12px 0 0;
    font-size: 0.75rem;
    color: var(--mut);
  }

  .legend li {
    display: flex;
    align-items: center;
    gap: 6px;
  }

  .sw {
    width: 12px;
    height: 12px;
    border-radius: 3px;
  }

  .sw.cheap {
    background: var(--cheap);
  }

  .sw.normal {
    background: var(--norm);
  }

  .sw.expensive {
    background: var(--exp);
  }

  .sw.on {
    background: var(--on);
  }

  .sw.off {
    height: 2px;
    background: var(--offl);
  }

  .apps ul {
    display: grid;
    gap: 8px;
    list-style: none;
    padding: 0;
    margin: 0;
  }

  .app {
    display: grid;
    grid-template-columns: 1fr auto;
    gap: 4px 8px;
    align-items: center;
    min-height: var(--hit);
    text-decoration: none;
  }

  .app:hover {
    border-color: var(--offl);
  }

  .app .name {
    font-weight: 700;
  }

  @media (min-width: 900px) {
    .top {
      grid-template-columns: 3fr 2fr;
      grid-template-areas: "hero side";
      align-items: start;
    }

    .side {
      display: grid;
      grid-area: side;
    }

    .side > :first-child {
      grid-area: auto;
    }

    .power,
    .capacity {
      grid-area: auto;
    }

    .apps ul {
      grid-template-columns: repeat(auto-fill, minmax(240px, 1fr));
    }
  }
</style>
