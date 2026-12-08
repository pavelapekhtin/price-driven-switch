<!--
  Dev-only gallery of the shared UI components (web/src/components/ui/), at
  #/dev/components while running `npm run dev`. Without a theme it shows two
  frames side by side, light and dark; each frame is this page with a theme
  (#/dev/components/light|dark), since the tokens switch on <html>.
  App only imports this file when import.meta.env.DEV, so builds leave it out.
  Sample data only; nothing here calls the API.
-->
<script lang="ts">
  import Banner from "../components/ui/Banner.svelte";
  import HourChart from "../components/ui/HourChart.svelte";
  import Pill from "../components/ui/Pill.svelte";
  import SegmentedControl from "../components/ui/SegmentedControl.svelte";
  import Skeleton from "../components/ui/Skeleton.svelte";
  import Stepper from "../components/ui/Stepper.svelte";
  import TabSwitch from "../components/ui/TabSwitch.svelte";
  import TierChip from "../components/ui/TierChip.svelte";
  import Toggle from "../components/ui/Toggle.svelte";
  import type { Forced } from "../domain/hourLabel";
  import { strings } from "../strings";

  let { theme }: { theme: "light" | "dark" | null } = $props();

  // A placeholder day: cheap night, morning and evening peaks.
  const totals = [
    62, 58, 55, 54, 56, 63, 88, 121, 134, 118, 102, 96, 92, 90, 95, 108, 129, 146, 139,
    117, 84, 76, 70, 66,
  ];
  const night = totals.map((_, h) => h < 8 || h >= 20);
  const appliances = [
    {
      name: "Water heater",
      hours: totals.map((t) => t < 90),
      forced: totals.map((_, h): Forced => (h === 12 ? "on" : h === 22 ? "off" : null)),
      limit: "≤ 90 øre",
      href: "#/appliance/Water%20heater",
    },
    { name: "Floor heat", hours: totals.map((t) => t < 110), limit: "≤ 110 øre", href: "#/appliance/Floor%20heat" },
  ];
  const windows = { day: "Day · 45 øre", night: "Night · 30 øre" };
  const flat = totals.map(() => 80);

  let selected: number | null = $state(14);
  let source = $state("spot");
  let day = $state("today");
  let atLeast = $state(2);
  let power = $state(1.5);
  let limit = $state(true);
</script>

{#if theme === null}
  <div class="frames">
    {#each ["light", "dark"] as const as t (t)}
      <iframe title="{strings.dev.gallery}: {strings.dev[t]}" src="#/dev/components/{t}"></iframe>
    {/each}
  </div>
{:else}
  <div class="gallery">
    <h1>{strings.dev.gallery} · {strings.dev[theme]}</h1>

    <section>
      <h2>HourChart · phone</h2>
      <HourChart {totals} {night} {appliances} {windows} now={14} {selected} onselect={(h) => (selected = h)} hint="Tap to change." />
    </section>

    <section>
      <h2>HourChart · desktop</h2>
      <HourChart {totals} {night} {appliances} {windows} now={14} layout="desktop" />
    </section>

    <section>
      <h2>HourChart · flat day</h2>
      <HourChart totals={flat} {night} appliances={appliances.slice(0, 1)} {windows} />
    </section>

    <section>
      <h2>Pill · TierChip</h2>
      <div class="row">
        <Pill state="on" /><Pill state="off" /><Pill state="held" />
        <TierChip tier="cheap" /><TierChip tier="normal" /><TierChip tier="expensive" />
      </div>
    </section>

    <section>
      <h2>SegmentedControl</h2>
      <SegmentedControl
        label="Energy price"
        options={[
          { value: "spot", label: "Spot" },
          { value: "norgespris", label: "Norgespris" },
          { value: "stromstotte", label: "Strømstøtte" },
        ]}
        value={source}
        onchange={(v) => (source = v)}
      />
    </section>

    <section>
      <h2>TabSwitch</h2>
      <TabSwitch
        label="Day"
        tabs={[
          { value: "today", label: "Today" },
          { value: "tomorrow", label: "Tomorrow" },
        ]}
        value={day}
        onchange={(v) => (day = v)}
      />
    </section>

    <section>
      <h2>Stepper · Toggle</h2>
      <Stepper label="At least" value={atLeast} min={0} max={12} onchange={(v) => (atLeast = v)} />
      <Stepper label="Power" value={power} min={0} max={10} step={0.1} unit="kW" onchange={(v) => (power = v)} />
      <Toggle label="Power limit" checked={limit} onchange={(v) => (limit = v)} />
    </section>

    <section>
      <h2>Banner</h2>
      <Banner title="Prices may be out of date" message="Showing prices from 12:00." actionLabel="Retry" onaction={() => {}} />
    </section>

    <section>
      <h2>Skeleton</h2>
      <Skeleton height="28px" width="40%" />
      <Skeleton height="120px" label={strings.ui.loading} />
    </section>
  </div>
{/if}

<style>
  .frames {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(380px, 1fr));
    gap: var(--gap-page);
  }

  iframe {
    width: 100%;
    height: 1600px;
    border: 1px solid var(--line);
    border-radius: var(--radius-card);
  }

  .gallery {
    padding: var(--gap-page);
  }

  section {
    display: grid;
    gap: 10px;
    margin-bottom: 20px;
    padding: var(--gap-page);
    background: var(--card);
    border-radius: var(--radius-card);
  }

  h2 {
    margin: 0;
    font-size: 0.875rem;
    color: var(--mut);
  }

  .row {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
  }
</style>
