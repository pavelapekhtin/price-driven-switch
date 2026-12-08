<!-- Warning banner: a written "Warning" label, a title, a message and an
     optional action. The accent bar is never the only cue. -->
<script lang="ts">
  import { strings } from "../../strings";

  let {
    title,
    message,
    actionLabel,
    onaction,
  }: { title: string; message?: string; actionLabel?: string; onaction?: () => void } = $props();
</script>

<div class="banner" role="status">
  <div class="text">
    <strong><span class="tag">{strings.ui.warning}:</span> {title}</strong>
    {#if message}<p>{message}</p>{/if}
  </div>
  {#if actionLabel && onaction}
    <button type="button" onclick={onaction}>{actionLabel}</button>
  {/if}
</div>

<style>
  .banner {
    display: flex;
    align-items: center;
    gap: 12px;
    padding: 10px 14px;
    background: var(--card);
    border: 1px solid var(--line);
    border-left: 4px solid var(--warn);
    border-radius: var(--radius-control);
  }

  .text {
    flex: 1;
  }

  .tag {
    color: var(--warn);
  }

  p {
    margin: 2px 0 0;
    color: var(--mut);
    font-size: 0.875rem;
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
