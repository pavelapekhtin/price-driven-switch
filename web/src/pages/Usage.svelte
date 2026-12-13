<!-- Usage page (#/usage, docs: PDS-097 "Design (architect, 2026-12-13)").
     Top to bottom: the capacity card (PDS-104), the heatmap card "When do we
     use power?", "Peaks by month" and the history status line (PDS-097,
     pages/usage/HistorySection.svelte). One column on phone, two on desktop:
     the status line beside the capacity card, the history cards full width. -->
<script lang="ts">
  import { api, type ApiClient } from "../api/client";
  import CapacityCard from "./usage/CapacityCard.svelte";
  import HistorySection from "./usage/HistorySection.svelte";

  let { client = api }: { client?: ApiClient } = $props();
</script>

<div class="usage">
  <CapacityCard {client} />

  <HistorySection {client} />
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
