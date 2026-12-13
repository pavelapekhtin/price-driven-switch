<!-- Consumption history recording (PDS-039, PDS-103) and how long it is kept. -->
<script lang="ts">
  import { untrack } from "svelte";
  import type { ApiClient, Schemas } from "../../api/client";
  import Toggle from "../../components/ui/Toggle.svelte";
  import { strings } from "../../strings";
  import { autosave } from "./autosave.svelte";
  import NumberField from "./NumberField.svelte";
  import SettingsCard from "./SettingsCard.svelte";

  let {
    client,
    value = $bindable(),
    saveDelay,
  }: { client: ApiClient; value: Schemas["HistorySettings"]; saveDelay: number } = $props();

  const t = strings.settings.history;
  const save = autosave(
    () => client.put("/api/ui/settings/history", { body: { ...value } }),
    // The delay is fixed for the section's lifetime.
    untrack(() => saveDelay),
  );
  $effect(() => () => save.dispose());
</script>

<SettingsCard title={t.title} {save}>
  <Toggle
    label={t.recording}
    checked={value.recording}
    onchange={(checked) => {
      value.recording = checked;
      save.request();
    }}
  />
  <p class="note">{t.note}</p>
  <NumberField
    label={t.retention}
    unit={t.retentionUnit}
    value={value.retention_months}
    min={1}
    max={36}
    step={1}
    integer
    onchange={(months) => {
      value.retention_months = months;
      save.request();
    }}
  />
  <a href="#/usage">{t.usageLink}</a>
</SettingsCard>

<style>
  .note {
    margin: 0;
    font-size: 0.875rem;
    color: var(--mut);
  }

  a {
    display: inline-flex;
    align-items: center;
    min-height: var(--hit);
    color: var(--ink);
  }
</style>
