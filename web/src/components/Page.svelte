<script lang="ts">
  import type { Snippet } from "svelte";

  let { title, children }: { title: string; children?: Snippet } = $props();
</script>

<section class="page">
  <h1>{title}</h1>
  {@render children?.()}
</section>

<style>
  .page {
    background: var(--card);
    border: 1px solid var(--line);
    border-radius: var(--radius-card);
    padding: var(--gap-page);
  }

  h1 {
    margin: 0 0 8px;
    font-size: 1.5rem;
  }

  .page :global(p) {
    color: var(--mut);
    margin: 0;
  }
</style>
