<!-- Tab switch (e.g. Today / Tomorrow): a tablist; the selected tab is bold
     and underlined. Arrow keys move the selection. -->
<script lang="ts" generics="T extends string">
  let {
    label,
    tabs,
    value,
    onchange,
  }: {
    label: string;
    tabs: readonly { value: T; label: string }[];
    value: T;
    onchange: (value: T) => void;
  } = $props();

  let list: HTMLDivElement;

  function onkeydown(event: KeyboardEvent) {
    const step = event.key === "ArrowRight" ? 1 : event.key === "ArrowLeft" ? -1 : 0;
    if (!step) return;
    event.preventDefault();
    const index = tabs.findIndex((t) => t.value === value);
    const next = (index + step + tabs.length) % tabs.length;
    onchange(tabs[next].value);
    list.querySelectorAll<HTMLButtonElement>("button")[next]?.focus();
  }
</script>

<div class="tabs" role="tablist" aria-label={label} bind:this={list}>
  {#each tabs as tab (tab.value)}
    <button
      type="button"
      role="tab"
      aria-selected={tab.value === value}
      tabindex={tab.value === value ? 0 : -1}
      onclick={() => onchange(tab.value)}
      {onkeydown}>{tab.label}</button
    >
  {/each}
</div>

<style>
  .tabs {
    display: flex;
    gap: 4px;
    border-bottom: 1px solid var(--line);
  }

  button {
    min-height: var(--hit);
    padding: 0 14px;
    font: inherit;
    color: var(--mut);
    background: transparent;
    border: 0;
    border-bottom: 3px solid transparent;
    margin-bottom: -1px;
    cursor: pointer;
  }

  button[aria-selected="true"] {
    color: var(--ink);
    font-weight: 700;
    border-bottom-color: var(--ink);
  }
</style>
