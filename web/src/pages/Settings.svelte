<!-- Settings page: appliances, power limit, price, grid-rent tariff periods,
     capacity-step protection, history recording and the Tibber connection. Every edit saves automatically, per section, with
     the save state written out. One column on phone, two on desktop. -->
<script lang="ts">
  import { onMount } from "svelte";
  import { api as defaultClient, type ApiClient, type Schemas } from "../api/client";
  import Banner from "../components/ui/Banner.svelte";
  import Skeleton from "../components/ui/Skeleton.svelte";
  import { isoDate } from "../domain/tariff";
  import { strings } from "../strings";
  import AppliancesSection from "./settings/AppliancesSection.svelte";
  import { errorText } from "./settings/autosave.svelte";
  import CapacitySection from "./settings/CapacitySection.svelte";
  import GridRentSection from "./settings/GridRentSection.svelte";
  import HistorySection from "./settings/HistorySection.svelte";
  import PowerLimitSection from "./settings/PowerLimitSection.svelte";
  import PriceSection from "./settings/PriceSection.svelte";
  import StaggerSection from "./settings/StaggerSection.svelte";
  import TibberSection from "./settings/TibberSection.svelte";

  let {
    client = defaultClient,
    saveDelay = 600,
    today = isoDate(new Date()),
  }: { client?: ApiClient; saveDelay?: number; today?: string } = $props();

  const t = strings.settings;
  let settings: Schemas["SettingsResponse"] | null = $state(null);
  let loadError = $state("");

  async function load() {
    loadError = "";
    try {
      settings = await client.get("/api/ui/settings");
    } catch (e) {
      loadError = errorText(e);
    }
  }

  onMount(() => {
    void load();
  });
</script>

{#if settings}
  <div class="columns">
    <div class="column">
      <AppliancesSection {client} bind:value={settings.appliances} />
      <PowerLimitSection {client} {saveDelay} bind:value={settings.power_limit} />
      <StaggerSection {client} {saveDelay} bind:value={settings.stagger} />
      <PriceSection {client} {saveDelay} bind:value={settings.price} />
    </div>
    <div class="column">
      <GridRentSection {client} {saveDelay} {today} bind:value={settings.grid_rent} />
      <CapacitySection {client} {saveDelay} bind:value={settings.capacity} />
      <HistorySection {client} {saveDelay} bind:value={settings.history} />
      <TibberSection {client} bind:value={settings.tibber} />
    </div>
  </div>
{:else if loadError}
  <Banner title={t.loadFailed} message={loadError} actionLabel={t.retry} onaction={load} />
{:else}
  <div class="columns" aria-busy="true">
    <div class="column">
      <Skeleton height="160px" radius="var(--radius-card)" label={t.loading} />
      <Skeleton height="120px" radius="var(--radius-card)" />
    </div>
    <div class="column">
      <Skeleton height="280px" radius="var(--radius-card)" />
    </div>
  </div>
{/if}

<footer>{t.version} {__APP_VERSION__}</footer>

<style>
  .columns {
    display: grid;
    grid-template-columns: minmax(0, 1fr);
    gap: 12px;
    margin-top: 12px;
  }

  .column {
    display: flex;
    flex-direction: column;
    gap: 12px;
    min-width: 0;
  }

  @media (min-width: 900px) {
    .columns {
      grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
      align-items: start;
    }
  }

  footer {
    margin-top: 16px;
    font-size: 0.8125rem;
    color: var(--mut);
    text-align: center;
  }
</style>
