<!-- Segmented control: a radio group of buttons. The checked option is filled
     and bold, the others outlined. Arrow keys move the choice. -->
<script lang="ts" generics="T extends string">
  let {
    label,
    options,
    value,
    onchange,
  }: {
    label: string;
    options: readonly { value: T; label: string }[];
    value: T;
    onchange: (value: T) => void;
  } = $props();

  let group: HTMLDivElement;

  function onkeydown(event: KeyboardEvent) {
    const step = event.key === "ArrowRight" || event.key === "ArrowDown" ? 1
      : event.key === "ArrowLeft" || event.key === "ArrowUp" ? -1 : 0;
    if (!step) return;
    event.preventDefault();
    const index = options.findIndex((o) => o.value === value);
    const next = (index + step + options.length) % options.length;
    onchange(options[next].value);
    group.querySelectorAll<HTMLButtonElement>("button")[next]?.focus();
  }
</script>

<div class="segmented" role="radiogroup" aria-label={label} bind:this={group}>
  {#each options as option (option.value)}
    <button
      type="button"
      role="radio"
      aria-checked={option.value === value}
      tabindex={option.value === value ? 0 : -1}
      onclick={() => onchange(option.value)}
      {onkeydown}>{option.label}</button
    >
  {/each}
</div>

<style>
  .segmented {
    display: flex;
    gap: 4px;
    padding: 4px;
    border: 1px solid var(--line);
    border-radius: var(--radius-control);
    background: var(--card);
  }

  button {
    flex: 1;
    min-height: var(--hit);
    padding: 0 12px;
    font: inherit;
    font-size: 0.875rem;
    color: var(--ink);
    background: transparent;
    border: 1px solid transparent;
    border-radius: calc(var(--radius-control) - 4px);
    cursor: pointer;
  }

  button[aria-checked="true"] {
    background: var(--ink);
    color: var(--card);
    font-weight: 700;
  }
</style>
