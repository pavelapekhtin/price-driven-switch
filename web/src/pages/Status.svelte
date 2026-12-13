<!-- Status page: connections, power against the budget, appliance states with
     their reasons, and filtered logs. Everything re-reads every 10 seconds
     while the tab is visible. -->
<script lang="ts">
  import { untrack } from "svelte";
  import { api, type ApiClient, type Schemas } from "../api/client";
  import Banner from "../components/ui/Banner.svelte";
  import Pill from "../components/ui/Pill.svelte";
  import Skeleton from "../components/ui/Skeleton.svelte";
  import { pollWhileVisible } from "../domain/poll";
  import {
    applianceState,
    connectionRows,
    formatClock,
    levelTone,
    powerView,
  } from "../domain/status";
  import { href } from "../router";
  import { strings } from "../strings";

  type Level = "DEBUG" | "INFO" | "WARNING" | "ERROR" | "CRITICAL";
  type Category = "ALL" | "SWITCH" | "SYSTEM" | "TIBBER" | "OTHER";

  let { client = api, intervalMs = 10_000 }: { client?: ApiClient; intervalMs?: number } =
    $props();

  const s = strings.status;
  const LINE_CHOICES = [12, 50, 100, 500, 1000, 3000];
  const LEVELS: Level[] = ["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"];
  const CATEGORIES: Category[] = ["ALL", "SWITCH", "SYSTEM", "TIBBER", "OTHER"];
  const GUIDE: Exclude<Category, "ALL">[] = ["SWITCH", "SYSTEM", "TIBBER", "OTHER"];

  let status = $state<Schemas["StatusResponse"] | null>(null);
  let schedule = $state<Schemas["ScheduleResponse"] | null>(null);
  let logs = $state<Schemas["LogsResponse"] | null>(null);
  let failed = $state(false);
  let now = $state(new Date());

  let lines = $state(50);
  let level = $state<Level>("INFO");
  let category = $state<Category>("SWITCH");

  let logRequest = 0;

  async function loadOverview() {
    try {
      const [st, sc] = await Promise.all([
        client.get("/api/ui/status"),
        client.get("/api/ui/schedule", { query: { day: "today" } }),
      ]);
      status = st;
      schedule = sc;
      now = new Date();
      failed = false;
    } catch {
      failed = true;
    }
  }

  async function loadLogs() {
    const query = { lines, level, category };
    const id = ++logRequest;
    try {
      const result = await client.get("/api/ui/logs", { query });
      if (id === logRequest) logs = result;
    } catch {
      if (id === logRequest) failed = true;
    }
  }

  function refresh() {
    void loadOverview();
    void loadLogs();
  }

  function preset(next: { lines: number; level: Level; category: Category }) {
    lines = next.lines;
    level = next.level;
    category = next.category;
  }

  // Logs re-read whenever a filter changes (and once on mount).
  $effect(() => {
    void loadLogs();
  });

  $effect(() => {
    untrack(() => void loadOverview());
    return pollWhileVisible(refresh, intervalMs);
  });

  const rows = $derived(status ? connectionRows(status, now) : []);
  const power = $derived(status ? powerView(status.power) : null);
</script>

{#if failed}
  <div class="banner">
    <Banner
      title={s.loadFailed}
      message={s.loadFailedBody}
      actionLabel={s.retry}
      onaction={refresh}
    />
  </div>
{/if}

<div class="columns">
  <div class="column">
    <section aria-labelledby="status-connections">
      <h2 id="status-connections">{s.connections.title}</h2>
      {#if status}
        <dl class="rows">
          {#each rows as row (row.label)}
            <div class="row">
              <dt>{row.label}</dt>
              <dd>
                <span class="value" class:problem={!row.ok}>
                  {#if !row.ok}<span class="tag">{s.problem}</span>{/if}
                  {row.value}
                </span>
                {#if row.detail}<span class="detail">{row.detail}</span>{/if}
              </dd>
            </div>
          {/each}
        </dl>
      {:else if !failed}
        <Skeleton height="9rem" label={s.loading} />
      {/if}
    </section>

    <section aria-labelledby="status-power">
      <h2 id="status-power">{s.power.title}</h2>
      {#if power}
        {#if power.enabled}
          <dl class="rows">
            <div class="row">
              <dt>{s.power.draw}</dt>
              <dd><span class="value">{power.draw}</span></dd>
            </div>
            <div class="row">
              <dt>{s.power.budget}</dt>
              <dd><span class="value">{power.budget}</span></dd>
            </div>
            <div class="row">
              <dt>{s.power.headroom}</dt>
              <dd>
                <span class="value" class:problem={power.overBudget}>
                  {#if power.overBudget}<span class="tag">{s.problem}</span>{/if}
                  {power.headroom}
                </span>
              </dd>
            </div>
            <div class="row">
              <dt>{s.power.lastEvent}</dt>
              <dd><span class="detail">{power.event}</span></dd>
            </div>
          </dl>
        {:else}
          <p class="note">{s.power.disabled}</p>
        {/if}
      {:else if !failed}
        <Skeleton height="6rem" />
      {/if}
    </section>

    <section aria-labelledby="status-appliances">
      <h2 id="status-appliances">{s.appliances.title}</h2>
      {#if schedule}
        {#if schedule.appliances.length === 0}
          <p class="note">{s.appliances.empty}</p>
        {:else}
          <ul class="appliances">
            {#each schedule.appliances as appliance (appliance.name)}
              {@const view = applianceState(appliance.current)}
              <li>
                <a href={href({ name: "appliance", params: { name: appliance.name } })}
                  >{appliance.name}</a
                >
                {#if view}
                  <Pill state={view.state} />
                  <span class="detail reason">{view.reason}</span>
                {:else}
                  <span class="detail reason">{s.appliances.unknown}</span>
                {/if}
              </li>
            {/each}
          </ul>
        {/if}
      {:else if !failed}
        <Skeleton height="6rem" />
      {/if}
    </section>
  </div>

  <div class="column">
    <section aria-labelledby="status-logs">
      <h2 id="status-logs">{s.logs.title}</h2>
      <div class="filters">
        <label>
          <span>{s.logs.lines}</span>
          <select bind:value={lines}>
            {#each LINE_CHOICES as n (n)}<option value={n}>{n}</option>{/each}
          </select>
        </label>
        <label>
          <span>{s.logs.level}</span>
          <select bind:value={level}>
            {#each LEVELS as l (l)}<option value={l}>{l}</option>{/each}
          </select>
        </label>
        <label>
          <span>{s.logs.category}</span>
          <select bind:value={category}>
            {#each CATEGORIES as c (c)}
              <option value={c}>{s.logs.categories[c]}</option>
            {/each}
          </select>
        </label>
      </div>
      <div class="actions">
        <button type="button" onclick={refresh}>{s.logs.refresh}</button>
        <button
          type="button"
          onclick={() => preset({ lines: 100, level: "DEBUG", category: "ALL" })}
          >{s.logs.showAll}</button
        >
        <button
          type="button"
          onclick={() => preset({ lines: 50, level: "INFO", category: "SWITCH" })}
          >{s.logs.switchOnly}</button
        >
      </div>
      <p class="note">{s.logs.autoRefresh}</p>

      {#if logs}
        {#if !logs.file_found}
          <p class="note">{s.logs.noFile}</p>
        {:else if logs.lines.length === 0}
          <p class="note">{s.logs.empty}</p>
        {:else}
          <p class="note">{s.logs.shown(logs.lines.length)}</p>
          <ol class="log" aria-label={s.logs.title}>
            {#each logs.lines as line, i (i)}
              <li class={levelTone(line.level)}>
                <span class="meta">
                  {#if line.time}<time datetime={line.time}>{formatClock(line.time)}</time>{/if}
                  <span class="level">{line.level}</span>
                  <span class="category">{s.logs.categories[line.category]}</span>
                </span>
                <span class="message">{line.message}</span>
              </li>
            {/each}
          </ol>
        {/if}
      {:else if !failed}
        <Skeleton height="12rem" />
      {/if}

      <details class="guide">
        <summary>{s.guide.title}</summary>
        <ul>
          {#each GUIDE as c (c)}<li>{s.guide.categories[c]}</li>{/each}
        </ul>
        <h3>{s.guide.patternsTitle}</h3>
        <ul>
          {#each s.guide.patterns as p (p)}<li>{p}</li>{/each}
        </ul>
      </details>
    </section>

    {#if status}<p class="note">{s.runningVersion} {status.version}</p>{/if}
  </div>
</div>

<style>
  .banner {
    margin: 8px 0 12px;
  }

  .columns {
    display: grid;
    gap: 0 24px;
  }

  @media (min-width: 900px) {
    .columns {
      grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
    }
  }

  section {
    padding: 12px 0;
    border-top: 1px solid var(--line);
  }

  .column:first-child section:first-child {
    border-top: none;
  }

  @media (min-width: 900px) {
    .column section:first-child {
      border-top: none;
    }
  }

  h2 {
    margin: 0 0 8px;
    font-size: 1.125rem;
  }

  h3 {
    margin: 8px 0 4px;
    font-size: 0.9375rem;
  }

  .rows {
    margin: 0;
  }

  .row {
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    gap: 2px 12px;
    padding: 6px 0;
  }

  .row + .row {
    border-top: 1px solid var(--line);
  }

  dt {
    color: var(--mut);
  }

  dd {
    margin: 0;
    display: flex;
    flex-direction: column;
    align-items: flex-end;
    text-align: right;
  }

  .value {
    font-weight: 600;
  }

  .problem {
    color: var(--warn);
  }

  .tag {
    display: inline-block;
    margin-right: 4px;
    padding: 0 6px;
    border: 1px dashed var(--warn);
    border-radius: var(--radius-pill);
    font-size: 12px;
    font-weight: 700;
  }

  .detail {
    color: var(--mut);
    font-size: 0.875rem;
  }

  .note {
    color: var(--mut);
    font-size: 0.875rem;
    margin: 4px 0;
  }

  .appliances {
    list-style: none;
    margin: 0;
    padding: 0;
  }

  .appliances li {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 4px 10px;
    min-height: var(--hit);
    padding: 6px 0;
  }

  .appliances li + li {
    border-top: 1px solid var(--line);
  }

  .appliances a {
    display: inline-flex;
    align-items: center;
    min-height: var(--hit);
    font-weight: 600;
    min-width: 7rem;
  }

  .reason {
    flex-basis: 100%;
  }

  @media (min-width: 600px) {
    .reason {
      flex-basis: auto;
    }
  }

  .filters {
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 8px;
  }

  label {
    display: flex;
    flex-direction: column;
    gap: 2px;
    font-size: 0.875rem;
    color: var(--mut);
  }

  select,
  button {
    min-height: var(--hit);
    padding: 0 10px;
    font: inherit;
    color: var(--ink);
    background: var(--card);
    border: 1px solid var(--offl);
    border-radius: var(--radius-control);
  }

  button {
    font-weight: 600;
    font-size: 0.875rem;
    cursor: pointer;
  }

  .actions {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
    margin-top: 8px;
  }

  .log {
    list-style: none;
    margin: 8px 0 0;
    padding: 0;
    max-height: 32rem;
    overflow-y: auto;
    border: 1px solid var(--line);
    border-radius: var(--radius-control);
  }

  .log li {
    display: flex;
    flex-direction: column;
    gap: 2px;
    padding: 6px 10px;
    font-size: 0.8125rem;
  }

  .log li + li {
    border-top: 1px solid var(--line);
  }

  .meta {
    display: flex;
    gap: 8px;
    align-items: center;
    color: var(--mut);
    font-family: var(--font-mono);
    font-size: 12px;
  }

  .level {
    padding: 0 6px;
    border: 1px solid var(--line);
    border-radius: var(--radius-pill);
    color: var(--ink);
  }

  .warn .level {
    color: var(--warn);
    border: 1px dashed var(--warn);
    font-weight: 700;
  }

  .error .level {
    color: var(--exp);
    border: 2px solid var(--exp);
    font-weight: 700;
  }

  .message {
    font-family: var(--font-mono);
    overflow-wrap: anywhere;
  }

  .guide {
    margin-top: 12px;
    font-size: 0.875rem;
  }

  .guide summary {
    min-height: var(--hit);
    display: flex;
    align-items: center;
    font-weight: 600;
    cursor: pointer;
  }

  .guide ul {
    margin: 4px 0;
    padding-left: 1.2rem;
    color: var(--mut);
  }
</style>
