<!-- Usage page (#/usage, docs: PDS-097 "Design (architect, 2026-12-13)").
     Top to bottom: the capacity card (PDS-104), then the history cards that
     PDS-097 adds in the slot below. One column on phone, two on desktop. -->
<script lang="ts">
  import { api, type ApiClient } from "../api/client";
  import CapacityCard from "./usage/CapacityCard.svelte";

  let { client = api }: { client?: ApiClient } = $props();
</script>

<div class="usage">
  <CapacityCard {client} />

  <!-- PDS-097 slot: the heatmap card "When do we use power?", the monthly
       peaks card "Peaks by month" and the history status line go here, in
       that order, after the capacity card. -->
</div>

<style>
  .usage {
    display: grid;
    gap: var(--gap-page);
  }

  @media (min-width: 900px) {
    .usage {
      grid-template-columns: repeat(2, minmax(0, 1fr));
      align-items: start;
    }
  }
</style>
