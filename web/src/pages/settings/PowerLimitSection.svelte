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
  }: { client: ApiClient; value: Schemas["PowerLimitSettings"]; saveDelay: number } = $props();

  const t = strings.settings.powerLimit;
  const save = autosave(
    () => client.put("/api/ui/settings/power-limit", { body: { ...value } }),
    // The delay is fixed for the section's lifetime.
    untrack(() => saveDelay),
  );
  $effect(() => () => save.dispose());
</script>

<SettingsCard title={t.title} {save}>
  <Toggle
    label={t.enabled}
    checked={value.enabled}
    onchange={(checked) => {
      value.enabled = checked;
      save.request();
    }}
  />
  <NumberField
    label={t.budget}
    unit={t.unit}
    value={value.budget_kw}
    min={0.1}
    max={1000}
    step={0.1}
    onchange={(kw) => {
      value.budget_kw = kw;
      save.request();
    }}
  />
  <p class="note">{t.note}</p>
</SettingsCard>

<style>
  .note {
    margin: 0;
    font-size: 0.875rem;
    color: var(--mut);
  }
</style>
