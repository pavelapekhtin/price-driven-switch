<!-- One titled settings section (a labelled region) with its save state. -->
<script lang="ts">
  import type { Snippet } from "svelte";
  import type { Autosave } from "./autosave.svelte";
  import SaveNote from "./SaveNote.svelte";

  let {
    title,
    save,
    children,
  }: { title: string; save?: Autosave; children: Snippet } = $props();

  const id = `card-${Math.random().toString(36).slice(2)}`;
</script>

<section class="card" aria-labelledby={id}>
  <header>
    <h2 {id}>{title}</h2>
  </header>
  {@render children()}
  {#if save}<SaveNote {save} />{/if}
</section>

<style>
  .card {
    display: flex;
    flex-direction: column;
    gap: 12px;
    padding: 16px;
    background: var(--card);
    border: 1px solid var(--line);
    border-radius: var(--radius-card);
  }

  h2 {
    margin: 0;
    font-size: 1.125rem;
  }
</style>
