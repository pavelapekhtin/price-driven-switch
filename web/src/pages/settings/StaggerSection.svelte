<!-- Joint scheduling of cheapest-hours appliances (PDS-092), off by default. -->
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
  }: { client: ApiClient; value: Schemas["StaggerSettings"]; saveDelay: number } = $props();

  const t = strings.settings.stagger;
  const save = autosave(
    () => client.put("/api/ui/settings/stagger", { body: { ...value } }),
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
    label={t.tolerance}
    unit={t.toleranceUnit}
    value={Math.round(value.tolerance * 100)}
    min={0}
    max={100}
    step={1}
    onchange={(percent) => {
      value.tolerance = percent / 100;
      save.request();
    }}
  />
  <NumberField
    label={t.baseline}
    unit={t.baselineUnit}
    value={value.baseline_kw}
    min={0}
    max={1000}
    step={0.1}
    onchange={(kw) => {
      value.baseline_kw = kw;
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
