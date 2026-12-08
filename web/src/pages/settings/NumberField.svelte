<!-- Labelled number input (44px). Calls onchange only with a value inside
     [min, max]; anything else is marked invalid with a written hint and not
     passed on, so it is never saved. -->
<script lang="ts">
  import { strings } from "../../strings";
  import { fill } from "./fill";

  let {
    label,
    value,
    min = 0,
    max = 100000,
    step = 0.01,
    unit,
    integer = false,
    disabled = false,
    onchange,
  }: {
    label: string;
    value: number;
    min?: number;
    max?: number;
    step?: number;
    unit?: string;
    integer?: boolean;
    disabled?: boolean;
    onchange: (value: number) => void;
  } = $props();

  const id = `num-${Math.random().toString(36).slice(2)}`;
  let invalid = $state(false);

  function oninput(event: Event & { currentTarget: HTMLInputElement }) {
    const raw = event.currentTarget.value.trim();
    const next = Number(raw);
    invalid =
      raw === "" ||
      !Number.isFinite(next) ||
      next < min ||
      next > max ||
      (integer && !Number.isInteger(next));
    if (!invalid) onchange(next);
  }
</script>

<div class="field">
  <label for={id}>{label}{#if unit}<span class="unit"> ({unit})</span>{/if}</label>
  <input
    {id}
    type="number"
    inputmode={integer ? "numeric" : "decimal"}
    {value}
    {min}
    {max}
    {step}
    {disabled}
    aria-invalid={invalid}
    aria-describedby={invalid ? `${id}-hint` : undefined}
    {oninput}
  />
  {#if invalid}
    <span class="hint" id="{id}-hint">{fill(strings.settings.invalidNumber, { min, max })}</span>
  {/if}
</div>

<style>
  .field {
    display: flex;
    flex-direction: column;
    gap: 4px;
    min-width: 0;
  }

  label {
    font-size: 0.875rem;
    color: var(--ink);
  }

  .unit {
    color: var(--mut);
  }

  input {
    min-height: var(--hit);
    width: 100%;
    padding: 0 12px;
    font: inherit;
    font-variant-numeric: tabular-nums;
    color: var(--ink);
    background: var(--card);
    border: 1px solid var(--offl);
    border-radius: var(--radius-control);
  }

  input:disabled {
    color: var(--mut);
    border-style: dashed;
  }

  input[aria-invalid="true"] {
    border: 2px solid var(--warn);
  }

  .hint {
    font-size: 0.8125rem;
    color: var(--warn);
  }
</style>
