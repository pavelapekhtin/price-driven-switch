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
  }: { client: ApiClient; value: Schemas["PriceSettings"]; saveDelay: number } = $props();

  const t = strings.settings.price;
  // energy_source is chosen on the dashboard; it is sent back unchanged.
  const save = autosave(
    () => client.put("/api/ui/settings/price", { body: { ...value } }),
    // The delay is fixed for the section's lifetime.
    untrack(() => saveDelay),
  );
  $effect(() => () => save.dispose());
</script>

<SettingsCard title={t.title} {save}>
  <Toggle
    label={t.includeGridRent}
    checked={value.include_grid_rent}
    onchange={(checked) => {
      value.include_grid_rent = checked;
      save.request();
    }}
  />
  <NumberField
    label={t.norgespris}
    unit={t.unit}
    value={value.norgespris_rate}
    min={0}
    max={1000}
    step={0.1}
    onchange={(rate) => {
      value.norgespris_rate = rate;
      save.request();
    }}
  />
  <p class="note">{t.sourceNote}</p>
</SettingsCard>

<style>
  .note {
    margin: 0;
    font-size: 0.875rem;
    color: var(--mut);
  }
</style>
