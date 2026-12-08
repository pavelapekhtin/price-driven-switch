<!-- Stepper: minus and plus buttons (44px targets) around a value, clamped to
     [min, max]. Buttons are disabled at the bounds. -->
<script lang="ts">
  import { strings } from "../../strings";

  let {
    label,
    value,
    min,
    max,
    step = 1,
    unit,
    onchange,
  }: {
    label: string;
    value: number;
    min: number;
    max: number;
    step?: number;
    unit?: string;
    onchange: (value: number) => void;
  } = $props();

  // Round to the step's decimals so 0.2 + 0.1 reports 0.3.
  const decimals = $derived((String(step).split(".")[1] ?? "").length);
  const clamp = (v: number) => Math.min(max, Math.max(min, Number(v.toFixed(decimals))));
  const id = `stepper-${Math.random().toString(36).slice(2)}`;
</script>

<div class="stepper" role="group" aria-labelledby={id}>
  <span class="label" {id}>{label}</span>
  <div class="controls">
    <button
      type="button"
      aria-label="{strings.ui.stepper.decrease} {label}"
      disabled={value <= min}
      onclick={() => onchange(clamp(value - step))}>−</button
    >
    <output aria-live="polite">{value}{#if unit}&nbsp;{unit}{/if}</output>
    <button
      type="button"
      aria-label="{strings.ui.stepper.increase} {label}"
      disabled={value >= max}
      onclick={() => onchange(clamp(value + step))}>+</button
    >
  </div>
</div>

<style>
  .stepper {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
  }

  .controls {
    display: inline-flex;
    align-items: center;
    gap: 4px;
  }

  button {
    width: var(--hit);
    height: var(--hit);
    font: inherit;
    font-size: 1.25rem;
    color: var(--ink);
    background: var(--card);
    border: 1px solid var(--offl);
    border-radius: var(--radius-control);
    cursor: pointer;
  }

  button:disabled {
    cursor: default;
    color: var(--mut);
    border-style: dashed;
  }

  output {
    min-width: 3ch;
    text-align: center;
    font-weight: 700;
    font-variant-numeric: tabular-nums;
  }
</style>
