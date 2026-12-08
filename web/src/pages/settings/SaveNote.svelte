<!-- Save state of one settings section, written out: Saving…, Saved, or
     Not saved with the server's reason and a retry. -->
<script lang="ts">
  import { strings } from "../../strings";
  import type { Autosave } from "./autosave.svelte";

  let { save }: { save: Autosave } = $props();
  const t = strings.settings.save;
</script>

<div class="note" role="status" aria-live="polite">
  {#if save.status === "pending"}
    <span class="mut">{t.pending}</span>
  {:else if save.status === "saving"}
    <span class="mut">{t.saving}</span>
  {:else if save.status === "saved"}
    <span class="ok"><span aria-hidden="true">✓</span> <span>{t.saved}</span></span>
  {:else if save.status === "error"}
    <span class="err"><strong>{t.failed}</strong>{#if save.error}: {save.error}{/if}</span>
    <button type="button" onclick={() => save.flush()}>{t.retry}</button>
  {/if}
</div>

<style>
  .note {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 8px;
    min-height: 1.5em;
    font-size: 0.875rem;
  }

  .mut {
    color: var(--mut);
  }

  .ok {
    color: var(--on);
    font-weight: 600;
  }

  .err {
    flex: 1;
    color: var(--warn);
  }

  button {
    min-height: var(--hit);
    padding: 0 14px;
    font: inherit;
    font-weight: 600;
    color: var(--ink);
    background: var(--card);
    border: 1px solid var(--offl);
    border-radius: var(--radius-control);
    cursor: pointer;
  }
</style>
