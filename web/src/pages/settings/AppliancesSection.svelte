<!-- Appliance list: each row opens the appliance page (where mode, power and
     priority are edited); add by name with defaults; remove with a confirm. -->
<script lang="ts">
  import type { ApiClient, Schemas } from "../../api/client";
  import { href } from "../../router";
  import { strings } from "../../strings";
  import { errorText } from "./autosave.svelte";
  import { fill } from "./fill";
  import SettingsCard from "./SettingsCard.svelte";

  type Appliance = Schemas["ApplianceSettings"];

  let {
    client,
    value = $bindable(),
  }: { client: ApiClient; value: Appliance[] } = $props();

  const t = strings.settings.appliances;
  const inputId = `new-appliance-${Math.random().toString(36).slice(2)}`;

  let newName = $state("");
  let busy = $state(false);
  let confirming: string | null = $state(null);
  let message = $state("");
  let error = $state("");

  function summary(a: Appliance): string {
    return a.mode === "cheapest_hours"
      ? fill(t.cheapestHours, { hours: a.hours_per_day ?? 0 })
      : fill(t.priceLimit, { percent: Math.round(a.setpoint * 100) });
  }

  async function add(event: SubmitEvent) {
    event.preventDefault();
    const name = newName.trim();
    error = "";
    message = "";
    if (!name) {
      error = t.nameRequired;
      return;
    }
    busy = true;
    try {
      const created = await client.post("/api/ui/settings/appliances", {
        body: {
          name,
          mode: "price_limit",
          setpoint: 0.5,
          spread: 0.5,
          day_min_hours: 0,
          night_min_hours: 0,
          power_kw: 1,
          priority: 1,
        },
      });
      value.push(created);
      newName = "";
      message = fill(t.added, { name });
    } catch (e) {
      error = errorText(e);
    } finally {
      busy = false;
    }
  }

  async function remove(name: string) {
    error = "";
    message = "";
    busy = true;
    try {
      await client.delete("/api/ui/settings/appliances/{name}", { path: { name } });
      value = value.filter((a) => a.name !== name);
      message = fill(t.removed, { name });
    } catch (e) {
      error = errorText(e);
    } finally {
      busy = false;
      confirming = null;
    }
  }
</script>

<SettingsCard title={t.title}>
  {#if value.length === 0}
    <p class="mut">{t.empty}</p>
  {:else}
    <ul>
      {#each value as appliance (appliance.name)}
        <li>
          <a href={href({ name: "appliance", params: { name: appliance.name } })}>
            <span class="name">{appliance.name}</span>
            <span class="meta">
              <span>{summary(appliance)}</span>
              <span>{fill(t.power, { kw: appliance.power_kw })}</span>
              <span>{fill(t.priority, { priority: appliance.priority })}</span>
            </span>
          </a>
          {#if confirming === appliance.name}
            <button
              type="button"
              class="danger"
              disabled={busy}
              aria-label={fill(t.confirmRemoveLabel, { name: appliance.name })}
              onclick={() => remove(appliance.name)}>{t.confirmRemove}</button
            >
          {:else}
            <button
              type="button"
              disabled={busy}
              aria-label={fill(t.removeLabel, { name: appliance.name })}
              onclick={() => (confirming = appliance.name)}>{t.remove}</button
            >
          {/if}
        </li>
      {/each}
    </ul>
  {/if}

  <form onsubmit={add}>
    <label for={inputId}>{t.newName}</label>
    <div class="row">
      <input id={inputId} type="text" autocomplete="off" bind:value={newName} />
      <button type="submit" disabled={busy}>{t.add}</button>
    </div>
  </form>

  <div role="status" aria-live="polite" class="feedback">
    {#if error}<span class="err">{error}</span>{:else if message}<span class="ok">{message}</span>{/if}
  </div>
</SettingsCard>

<style>
  ul {
    list-style: none;
    margin: 0;
    padding: 0;
    display: flex;
    flex-direction: column;
    gap: 8px;
  }

  li {
    display: flex;
    align-items: stretch;
    gap: 8px;
  }

  a {
    flex: 1;
    min-width: 0;
    display: flex;
    flex-direction: column;
    justify-content: center;
    gap: 2px;
    min-height: var(--hit);
    padding: 8px 12px;
    text-decoration: none;
    border: 1px solid var(--line);
    border-radius: var(--radius-control);
  }

  a:hover {
    border-color: var(--offl);
  }

  .name {
    font-weight: 600;
  }

  .meta {
    display: flex;
    flex-wrap: wrap;
    gap: 4px 12px;
    font-size: 0.875rem;
    color: var(--mut);
  }

  form {
    display: flex;
    flex-direction: column;
    gap: 4px;
  }

  label {
    font-size: 0.875rem;
  }

  .row {
    display: flex;
    gap: 8px;
  }

  input {
    flex: 1;
    min-width: 0;
    min-height: var(--hit);
    padding: 0 12px;
    font: inherit;
    color: var(--ink);
    background: var(--card);
    border: 1px solid var(--offl);
    border-radius: var(--radius-control);
  }

  button {
    min-height: var(--hit);
    padding: 0 14px;
    font: inherit;
    font-weight: 600;
    color: var(--ink);
    background: var(--card);
    border: 1px solid var(--offl);
    border-radius: var(--radius-control);
    cursor: pointer;
    white-space: nowrap;
  }

  button.danger {
    color: var(--warn);
    border: 2px solid var(--warn);
  }

  button:disabled {
    cursor: default;
    border-style: dashed;
  }

  .mut {
    margin: 0;
    color: var(--mut);
  }

  .feedback {
    min-height: 1.25em;
    font-size: 0.875rem;
  }

  .ok {
    color: var(--on);
  }

  .err {
    color: var(--warn);
  }
</style>
