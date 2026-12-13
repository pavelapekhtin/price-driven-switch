<script lang="ts">
  // Appliance settings (#/appliance/<name>): how one appliance decides when to
  // run, with a server-computed preview. Every change saves automatically.
  // Manual hour overrides (PDS-052): tap an hour in the preview, then Auto,
  // Force on or Force off; each choice is stored on the server right away.
  import { api as defaultApi, ApiError, type ApiClient, type Schemas } from "../api/client";
  import Banner from "../components/ui/Banner.svelte";
  import HourChart from "../components/ui/HourChart.svelte";
  import Pill from "../components/ui/Pill.svelte";
  import SegmentedControl from "../components/ui/SegmentedControl.svelte";
  import Skeleton from "../components/ui/Skeleton.svelte";
  import Stepper from "../components/ui/Stepper.svelte";
  import TabSwitch from "../components/ui/TabSwitch.svelte";
  import {
    NO_CAP,
    capToStepper,
    movedLines,
    previewRequest,
    setWindowLimit,
    stateLine,
    summaryText,
    windowLabels,
    withMode,
    type Appliance,
    type Day,
    type Mode,
    type Window,
  } from "../domain/applianceDraft";
  import { currentHourIndex } from "../domain/currentHour";
  import { hourName } from "../domain/hourLabel";
  import { stepHour } from "../domain/roving";
  import {
    canOverride,
    choiceOf,
    forcedRow,
    overrideText,
    type Choice,
    type HourOverride,
  } from "../domain/overrides";
  import { strings } from "../strings";

  let {
    name,
    client = defaultApi,
    delay = 400,
  }: {
    name: string;
    client?: ApiClient;
    /** Debounce for saving and previewing while a control moves, ms. */
    delay?: number;
  } = $props();

  const s = strings.appliance;

  let status: "loading" | "ready" | "missing" | "error" = $state("loading");
  let draft = $state<Appliance | null>(null);
  let count = $state(1);
  let current = $state<Schemas["CurrentState"] | null>(null);
  let day: Day = $state("today");
  let prices: Partial<Record<Day, Schemas["PricesResponse"]>> = $state({});
  let preview = $state<Schemas["PreviewResponse"] | null>(null);
  let previewFailed = $state(false);
  let save: { state: "idle" | "saving" | "saved" } | { state: "failed"; detail: string } = $state({
    state: "idle",
  });
  let overrides: Record<Day, HourOverride[]> = $state({ today: [], tomorrow: [] });
  let selected: number | null = $state(null);
  let overrideError: string | null = $state(null);

  const desktopQuery =
    typeof window !== "undefined" && window.matchMedia ? window.matchMedia("(min-width: 768px)") : null;
  let desktop = $state(desktopQuery?.matches ?? false);
  $effect(() => {
    if (!desktopQuery) return;
    const onChange = () => (desktop = desktopQuery.matches);
    desktopQuery.addEventListener("change", onChange);
    return () => desktopQuery.removeEventListener("change", onChange);
  });

  async function load() {
    status = "loading";
    try {
      const appliances = await client.get("/api/ui/settings/appliances");
      count = appliances.length;
      const found = appliances.find((a) => a.name === name);
      if (!found) {
        status = "missing";
        return;
      }
      draft = found;
      status = "ready";
      client
        .get("/api/ui/overrides/{name}", { path: { name } })
        .then(applyOverrides)
        .catch(() => {});
      const schedule = await client.get("/api/ui/schedule", { query: { day: "today" } });
      current = schedule.appliances.find((a) => a.name === name)?.current ?? null;
    } catch {
      if (status === "loading") status = "error";
    }
  }

  $effect(() => {
    void name;
    load();
  });

  // Prices for the shown day (bars and the Day / Night strip), fetched once per day.
  $effect(() => {
    const shown = day;
    if (status !== "ready" || prices[shown]) return;
    client
      .get("/api/ui/prices", { query: { day: shown } })
      .then((p) => (prices = { ...prices, [shown]: p }))
      .catch(() => {});
  });

  // Preview from the server's scheduler whenever a mode field or the day changes.
  let previewSeq = 0;
  $effect(() => {
    if (!draft) return;
    const body = previewRequest(draft, day, overrides[day]);
    const seq = ++previewSeq;
    const timer = setTimeout(async () => {
      try {
        const result = await client.post("/api/ui/schedule/preview", { body });
        if (seq === previewSeq) {
          preview = result;
          previewFailed = false;
        }
      } catch {
        if (seq === previewSeq) previewFailed = true;
      }
    }, delay);
    return () => clearTimeout(timer);
  });

  let saveTimer: ReturnType<typeof setTimeout> | undefined;
  let saveSeq = 0;
  // Saves run one after another so the last change is the one stored.
  let saving: Promise<void> = Promise.resolve();

  function update(next: Appliance) {
    draft = next;
    clearTimeout(saveTimer);
    saveTimer = setTimeout(() => {
      saving = saving.then(() => persist(next));
    }, delay);
  }

  async function persist(body: Appliance) {
    const seq = ++saveSeq;
    save = { state: "saving" };
    try {
      await client.put("/api/ui/settings/appliances/{name}", { path: { name }, body });
      if (seq === saveSeq) save = { state: "saved" };
    } catch (error) {
      if (seq !== saveSeq) return;
      const detail = error instanceof ApiError ? error.message : String(error);
      save = { state: "failed", detail };
    }
  }

  function applyOverrides(result: Schemas["ApplianceOverrides"]) {
    overrides = { today: result.today.hours, tomorrow: result.tomorrow.hours };
  }

  async function changeOverride(shown: Day, hour: number, state: Choice) {
    overrideError = null;
    try {
      applyOverrides(
        await client.put("/api/ui/overrides/{name}/{day}/{hour}", {
          path: { name, day: shown, hour },
          body: { state },
        }),
      );
    } catch (error) {
      overrideError = s.manual.failed(error instanceof ApiError ? error.message : String(error));
    }
  }

  async function clearOverrides(shown: Day) {
    overrideError = null;
    try {
      applyOverrides(await client.delete("/api/ui/overrides/{name}/{day}", { path: { name, day: shown } }));
    } catch (error) {
      overrideError = s.manual.failed(error instanceof ApiError ? error.message : String(error));
    }
  }

  const manualOptions: { value: Choice; label: string }[] = [
    { value: "auto", label: s.manual.auto },
    { value: "on", label: s.manual.forceOn },
    { value: "off", label: s.manual.forceOff },
  ];

  const modeOptions: { value: Mode; label: string }[] = [
    { value: "price_limit", label: s.decide.priceLimit },
    { value: "cheapest_hours", label: s.decide.cheapestHours },
  ];
  const dayTabs: { value: Day; label: string }[] = [
    { value: "today", label: s.preview.today },
    { value: "tomorrow", label: s.preview.tomorrow },
  ];
  const windows: { key: Window; label: string }[] = [
    { key: "day", label: s.windows.day },
    { key: "night", label: s.windows.night },
  ];

  const header = $derived(current ? stateLine(current) : null);
  const shownPrices = $derived(prices[day]);
  const chartReady = $derived(
    !!preview &&
      preview.day === day &&
      preview.published &&
      !!shownPrices &&
      shownPrices.hours.length === preview.hours.length,
  );
  const percent = $derived(draft ? Math.round(draft.setpoint * 100) : 0);
  const cutoff = $derived(
    preview && preview.day === day && preview.cutoff != null ? Math.round(preview.cutoff) : null,
  );
  const nowHour = $derived(
    day === "today" && shownPrices ? currentHourIndex(shownPrices.hours, new Date()) : null,
  );
</script>

{#if status === "loading"}
  <Skeleton height="2rem" label={strings.ui.loading} />
{:else if status === "missing"}
  <p>{s.notFound(name)}</p>
  <p><a href="#/settings">{s.toSettings}</a></p>
{:else if status === "error"}
  <Banner title={s.loadError} actionLabel={s.retry} onaction={load} />
{:else if draft}
  {@const a = draft}
  <div class="appliance">
    {#if header}
      <div class="state">
        <Pill state={header.pill} />
        <span>{header.text}</span>
      </div>
    {/if}

    <p class="save" aria-live="polite">
      {#if save.state === "saving"}{s.save.saving}{:else if save.state === "saved"}{s.save.saved}{:else if save.state === "failed"}<span class="failed">{s.save.failed(save.detail)}</span>{/if}
    </p>

    <section aria-labelledby="decide-heading">
      <h2 id="decide-heading">{s.decide.heading}</h2>
      <SegmentedControl
        label={s.decide.label}
        options={modeOptions}
        value={a.mode}
        onchange={(mode) => update(withMode(a, mode))}
      />

      {#if a.mode === "price_limit"}
        <div class="slider">
          <label for="setpoint">{s.setpoint.label}</label>
          <input
            id="setpoint"
            type="range"
            min="0"
            max="100"
            step="1"
            value={percent}
            aria-valuetext={s.setpoint.value(percent)}
            oninput={(e) => update({ ...a, setpoint: Number(e.currentTarget.value) / 100 })}
          />
          <p class="value">{s.setpoint.value(percent)}</p>
          {#if cutoff !== null}<p class="value strong">{s.setpoint.cutoff(cutoff)}</p>{/if}
          <p class="help">{s.setpoint.help}</p>
        </div>
      {:else}
        <Stepper
          label={s.hoursPerDay}
          value={a.hours_per_day ?? 1}
          min={1}
          max={24}
          onchange={(v) => update({ ...a, hours_per_day: v })}
        />
        <div class="slider">
          <label for="spread">{s.spread.label}</label>
          <input
            id="spread"
            type="range"
            min="0"
            max="100"
            step="1"
            value={Math.round(a.spread * 100)}
            aria-valuetext={`${Math.round(a.spread * 100)}%`}
            oninput={(e) => update({ ...a, spread: Number(e.currentTarget.value) / 100 })}
          />
          <div class="ends" aria-hidden="true">
            <span>{s.spread.cheapest}</span><span>{s.spread.even}</span>
          </div>
          <p class="help">{s.spread.help}</p>
        </div>
      {/if}
    </section>

    <section aria-labelledby="windows-heading">
      <h2 id="windows-heading">{s.windows.heading}</h2>
      <p class="help">{s.windows.help}</p>
      <div class="windows">
        {#each windows as w (w.key)}
          <div class="window">
            <Stepper
              label={s.windows.atLeast(w.label)}
              value={a[`${w.key}_min_hours`]}
              min={0}
              max={NO_CAP}
              onchange={(v) => update(setWindowLimit(a, w.key, "min", v))}
            />
            <Stepper
              label={s.windows.atMost(w.label)}
              value={capToStepper(a[`${w.key}_max_hours`])}
              min={0}
              max={NO_CAP}
              onchange={(v) => update(setWindowLimit(a, w.key, "max", v))}
            />
          </div>
        {/each}
      </div>
    </section>

    <section aria-labelledby="preview-heading">
      <div class="preview-head">
        <h2 id="preview-heading">{day === "today" ? s.preview.heading : s.preview.headingTomorrow}</h2>
        <TabSwitch
          label={s.preview.day}
          tabs={dayTabs}
          value={day}
          onchange={(d) => {
            day = d;
            selected = null;
          }}
        />
      </div>
      {#if previewFailed}
        <Banner title={s.preview.error} />
      {:else if preview && preview.day === day && !preview.published}
        <Banner title={s.preview.notPublished} message={s.preview.notPublishedBody} />
      {:else if chartReady && preview && shownPrices}
        {#each preview.warnings as warning (warning)}
          <Banner title={s.warnings[warning]} />
        {/each}
        <p class="summary">{summaryText(preview.summary)}</p>
        {#each movedLines(preview.moved) as line (line)}
          <p class="help">{line}</p>
        {/each}
        <HourChart
          totals={shownPrices.hours.map((h) => h.total)}
          night={shownPrices.hours.map((h) => h.night)}
          appliances={[{ name: a.name, hours: preview.hours, forced: forcedRow(overrides[day], preview.hours.length) }]}
          now={nowHour}
          {selected}
          onselect={(h) => (selected = selected === h ? null : h)}
          hint={s.manual.hint}
          layout={desktop ? "desktop" : "phone"}
          windows={windowLabels(shownPrices.hours)}
        />
        {#if selected !== null}
          {@const hour = selected}
          <div class="manual">
            <!-- 44px steps to the neighbouring hours: a phone hour column is ~14px wide (PDS-088). -->
            <div class="hour-step">
              <button
                type="button"
                class="step"
                aria-label={s.manual.previous}
                disabled={stepHour(hour, -1, shownPrices.hours.length) === null}
                onclick={() => (selected = stepHour(hour, -1, shownPrices.hours.length) ?? hour)}
                >{s.manual.previousMark}</button
              >
              <h3>{s.manual.heading(hourName(hour))}</h3>
              <button
                type="button"
                class="step"
                aria-label={s.manual.next}
                disabled={stepHour(hour, 1, shownPrices.hours.length) === null}
                onclick={() => (selected = stepHour(hour, 1, shownPrices.hours.length) ?? hour)}
                >{s.manual.nextMark}</button
              >
            </div>
            {#if canOverride(day, hour, nowHour)}
              <SegmentedControl
                label={s.manual.label}
                options={manualOptions}
                value={choiceOf(overrides[day], hour)}
                onchange={(state) => changeOverride(day, hour, state)}
              />
              <p class="help">{s.manual.powerNote}</p>
            {:else}
              <p class="help">{s.manual.past}</p>
            {/if}
          </div>
        {/if}
        {#if overrideError}<p class="failed" role="alert">{overrideError}</p>{/if}
        {#if overrides[day].length}
          <div class="manual">
            <h3>{s.manual.listHeading}</h3>
            <ul class="forced">
              {#each overrides[day] as o (o.hour)}
                <li>
                  <span class="key" class:forced-on={o.state === "on"} class:forced-off={o.state === "off"} aria-hidden="true"></span>
                  <span>{overrideText(o)}</span>
                  {#if canOverride(day, o.hour, nowHour)}
                    <button
                      type="button"
                      class="link"
                      aria-label={s.manual.clearHour(hourName(o.hour))}
                      onclick={() => changeOverride(day, o.hour, "auto")}>{s.manual.clear}</button
                    >
                  {/if}
                </li>
              {/each}
            </ul>
            <button type="button" class="link" onclick={() => clearOverrides(day)}>{s.manual.clearAll}</button>
          </div>
        {/if}
      {:else}
        <Skeleton height="200px" label={strings.ui.loading} />
      {/if}
    </section>

    <section aria-labelledby="power-heading">
      <h2 id="power-heading">{s.power.heading}</h2>
      <Stepper
        label={s.power.draw}
        value={a.power_kw}
        min={0}
        max={50}
        step={0.1}
        unit={s.power.kw}
        onchange={(v) => update({ ...a, power_kw: v })}
      />
      <Stepper
        label={s.power.priority}
        value={a.priority}
        min={1}
        max={Math.max(count, a.priority)}
        onchange={(v) => update({ ...a, priority: v })}
      />
      <p class="help">{s.power.priorityHelp}</p>
    </section>
  </div>
{/if}

<style>
  .appliance {
    display: grid;
    gap: 20px;
  }

  .state {
    display: flex;
    align-items: center;
    gap: 10px;
    flex-wrap: wrap;
  }

  .save {
    min-height: 1.4em;
    font-size: 0.875rem;
  }

  .failed {
    color: var(--ink);
    border-left: 3px solid var(--warn);
    padding-left: 6px;
  }

  section {
    display: grid;
    gap: 12px;
    padding-top: 16px;
    border-top: 1px solid var(--line);
  }

  h2 {
    margin: 0;
    font-size: 1.125rem;
  }

  .slider {
    display: grid;
    gap: 4px;
  }

  .slider label {
    font-weight: 600;
  }

  input[type="range"] {
    width: 100%;
    min-height: var(--hit);
    margin: 0;
    accent-color: var(--ink);
  }

  .ends {
    display: flex;
    justify-content: space-between;
    font-size: 0.875rem;
    color: var(--mut);
  }

  .value {
    font-variant-numeric: tabular-nums;
  }

  .appliance :global(p.strong) {
    color: var(--ink);
    font-weight: 700;
  }

  .help {
    font-size: 0.875rem;
  }

  .windows {
    display: grid;
    gap: 12px;
  }

  .window {
    display: grid;
    gap: 8px;
  }

  .preview-head {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    flex-wrap: wrap;
  }

  .appliance :global(p.summary) {
    color: var(--ink);
    font-variant-numeric: tabular-nums;
  }

  .manual {
    display: grid;
    gap: 8px;
  }

  h3 {
    margin: 0;
    font-size: 1rem;
  }

  .hour-step {
    display: flex;
    align-items: center;
    gap: 8px;
  }

  .hour-step h3 {
    flex: 1;
    text-align: center;
  }

  .step {
    width: var(--hit);
    height: var(--hit);
    flex: none;
    font: inherit;
    font-size: 1.25rem;
    color: var(--ink);
    background: var(--card);
    border: 1px solid var(--offl);
    border-radius: var(--radius-control);
    cursor: pointer;
  }

  .step:disabled {
    cursor: default;
    color: var(--mut);
    border-style: dashed;
  }

  .forced {
    list-style: none;
    margin: 0;
    padding: 0;
    display: grid;
    gap: 4px;
  }

  .forced li {
    display: flex;
    align-items: center;
    gap: 10px;
    min-height: var(--hit);
    font-variant-numeric: tabular-nums;
  }

  /* The same marks as the chart: forced on is a ring, forced off a dashed box. */
  .key {
    width: 22px;
    height: 14px;
    flex: none;
  }

  .key.forced-on {
    border: 2px solid var(--ink);
    border-radius: 4px;
    background: var(--on);
  }

  .key.forced-off {
    border: 2px dashed var(--ink);
    border-radius: 2px;
  }

  .link {
    min-height: var(--hit);
    padding: 0 8px;
    border: 0;
    background: none;
    color: var(--ink);
    font: inherit;
    text-decoration: underline;
    cursor: pointer;
    justify-self: start;
  }

  @media (min-width: 768px) {
    .windows {
      grid-template-columns: 1fr 1fr;
      column-gap: 32px;
    }
  }
</style>
