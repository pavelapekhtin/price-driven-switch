<!-- Capacity-step protection (PDS-050, PDS-103), off by default. The tariff in
     force is read-only here; without one the toggle is disabled. -->
<script lang="ts">
  import { untrack } from "svelte";
  import type { ApiClient, Schemas } from "../../api/client";
  import Toggle from "../../components/ui/Toggle.svelte";
  import { marginMax, tariffLine } from "../../domain/capacitySettings";
  import { strings } from "../../strings";
  import { autosave } from "./autosave.svelte";
  import NumberField from "./NumberField.svelte";
  import SettingsCard from "./SettingsCard.svelte";

  let {
    client,
    value = $bindable(),
    saveDelay,
  }: { client: ApiClient; value: Schemas["CapacitySettings"]; saveDelay: number } = $props();

  const t = strings.settings.capacity;
  const save = autosave(
    // Only the two editable fields; the tariff is never written from here.
    () =>
      client.put("/api/ui/settings/capacity", {
        body: { protect: value.protect, margin_kw: value.margin_kw },
      }),
    // The delay is fixed for the section's lifetime.
    untrack(() => saveDelay),
  );
  $effect(() => () => save.dispose());

  const tariff = $derived(tariffLine(value));
</script>

<SettingsCard title={t.title} {save}>
  <Toggle
    label={t.protect}
    checked={value.protect}
    disabled={tariff === null}
    onchange={(checked) => {
      value.protect = checked;
      save.request();
    }}
  />
  <p class="note">{t.note}</p>
  <NumberField
    label={t.margin}
    unit={t.marginUnit}
    value={value.margin_kw}
    min={0}
    max={marginMax(value.margin_limit_kw)}
    step={0.5}
    disabled={tariff === null}
    onchange={(kw) => {
      value.margin_kw = kw;
      save.request();
    }}
  />
  <p class="note">{tariff ?? t.noTariff}</p>
</SettingsCard>

<style>
  .note {
    margin: 0;
    font-size: 0.875rem;
    color: var(--mut);
  }
</style>
