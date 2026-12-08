<!-- Grid-rent tariff as dated periods (PDS-036). The base tariff (the flat
     settings.toml layout) shows as the earliest period. Periods that a later
     one has replaced are locked so past dates keep their rates; a period in
     force keeps its start date; upcoming periods can be removed. -->
<script lang="ts">
  import { untrack } from "svelte";
  import type { ApiClient, Schemas } from "../../api/client";
  import {
    BASE,
    addPeriod,
    duplicateDates,
    periodState,
    removePeriod,
  } from "../../domain/tariff";
  import { strings } from "../../strings";
  import { autosave } from "./autosave.svelte";
  import { fill } from "./fill";
  import NumberField from "./NumberField.svelte";
  import SettingsCard from "./SettingsCard.svelte";

  type Grid = Schemas["GridRentSettings"];
  type Rates = Schemas["GridRates"];

  let {
    client,
    value = $bindable(),
    today,
    saveDelay,
  }: { client: ApiClient; value: Grid; today: string; saveDelay: number } = $props();

  const t = strings.settings.gridRent;
  const save = autosave(
    () => client.put("/api/ui/settings/grid-rent", { body: $state.snapshot(value) }),
    // The delay is fixed for the section's lifetime.
    untrack(() => saveDelay),
  );
  $effect(() => () => save.dispose());

  const baseState = $derived(periodState(value, BASE, today));
  const duplicates = $derived(duplicateDates(value));
  const firstStart = $derived(
    value.periods.length
      ? value.periods.map((p) => p.valid_from).reduce((a, b) => (a < b ? a : b))
      : null,
  );

  function edited() {
    if (duplicateDates(value).length === 0) save.request();
  }

  function onDate(index: number, event: Event & { currentTarget: HTMLInputElement }) {
    const date = event.currentTarget.value;
    if (!date) return;
    value.periods[index].valid_from = date;
    edited();
  }
</script>

{#snippet seasons(rates: { jan_mar: Rates; apr_dec: Rates }, locked: boolean)}
  {#each [["jan_mar", t.janMar], ["apr_dec", t.aprDec]] as const as [key, label] (key)}
    <div class="season">
      <span class="season-title">{label}</span>
      <div class="pair">
        <NumberField
          label={t.day}
          value={rates[key].day}
          disabled={locked}
          onchange={(n) => {
            rates[key].day = n;
            edited();
          }}
        />
        <NumberField
          label={t.night}
          value={rates[key].night}
          disabled={locked}
          onchange={(n) => {
            rates[key].night = n;
            edited();
          }}
        />
      </div>
    </div>
  {/each}
{/snippet}

<SettingsCard title={t.title} {save}>
  <p class="mut">{t.intro} {t.weekends}</p>

  <fieldset class:locked={baseState === "past"}>
    <legend>
      <span>{t.base}</span>
      {#if firstStart}<span class="sub">{fill(t.baseBefore, { date: firstStart })}</span>{/if}
      <span class="tag">{t.state[baseState]}</span>
    </legend>
    <p class="mut">{t.baseNight}</p>
    {#if baseState === "past"}<p class="mut">{t.pastNote}</p>{/if}
    {@render seasons(value.base, baseState === "past")}
  </fieldset>

  {#each value.periods as period, index}
    {@const state = periodState(value, index, today)}
    <fieldset class:locked={state === "past"}>
      <legend>
        <span>{fill(t.period, { date: period.valid_from })}</span>
        <span class="tag">{t.state[state]}</span>
      </legend>
      {#if state === "past"}<p class="mut">{t.pastNote}</p>{/if}
      <div class="pair">
        <div class="field">
          <label for="valid-from-{index}">{t.validFrom}</label>
          <input
            id="valid-from-{index}"
            type="date"
            value={period.valid_from}
            disabled={state !== "future"}
            oninput={(e) => onDate(index, e)}
          />
        </div>
      </div>
      <div class="pair">
        <NumberField
          label={t.nightStart}
          value={period.night_start}
          min={0}
          max={23}
          step={1}
          integer
          disabled={state === "past"}
          onchange={(n) => {
            period.night_start = n;
            edited();
          }}
        />
        <NumberField
          label={t.nightEnd}
          value={period.night_end}
          min={0}
          max={23}
          step={1}
          integer
          disabled={state === "past"}
          onchange={(n) => {
            period.night_end = n;
            edited();
          }}
        />
      </div>
      {@render seasons(period, state === "past")}
      {#if state === "future"}
        <button
          type="button"
          aria-label={fill(t.removeLabel, { date: period.valid_from })}
          onclick={() => {
            value = removePeriod(value, index);
            edited();
          }}>{t.remove}</button
        >
      {/if}
    </fieldset>
  {/each}

  {#each duplicates as date (date)}
    <p class="err" role="alert">{fill(t.duplicate, { date })}</p>
  {/each}

  <button
    type="button"
    onclick={() => {
      value = addPeriod($state.snapshot(value), today);
      edited();
    }}>{t.add}</button
  >
</SettingsCard>

<style>
  fieldset {
    display: flex;
    flex-direction: column;
    gap: 10px;
    margin: 0;
    padding: 12px;
    border: 1px solid var(--line);
    border-radius: var(--radius-control);
    min-width: 0;
  }

  fieldset.locked {
    border-style: dashed;
  }

  legend {
    display: flex;
    flex-wrap: wrap;
    align-items: baseline;
    gap: 4px 10px;
    padding: 0 4px;
    font-weight: 600;
  }

  .sub {
    font-weight: 400;
    color: var(--mut);
  }

  .tag {
    font-size: 0.75rem;
    font-weight: 600;
    padding: 0 8px;
    border: 1px solid var(--offl);
    border-radius: var(--radius-pill);
  }

  .season {
    display: flex;
    flex-direction: column;
    gap: 4px;
  }

  .season-title {
    font-size: 0.875rem;
    font-weight: 600;
    color: var(--mut);
  }

  .pair {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 8px;
  }

  .field {
    display: flex;
    flex-direction: column;
    gap: 4px;
    min-width: 0;
  }

  label {
    font-size: 0.875rem;
  }

  input {
    min-height: var(--hit);
    width: 100%;
    padding: 0 12px;
    font: inherit;
    color: var(--ink);
    background: var(--card);
    border: 1px solid var(--offl);
    border-radius: var(--radius-control);
  }

  input:disabled {
    color: var(--mut);
    border-style: dashed;
  }

  p {
    margin: 0;
    font-size: 0.875rem;
  }

  .mut {
    color: var(--mut);
  }

  .err {
    color: var(--warn);
    font-weight: 600;
  }

  button {
    align-self: flex-start;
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
</style>
