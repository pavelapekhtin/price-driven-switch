<!-- Toggle: a switch button with its label and the state written out (On/Off);
     on is a filled track with the knob right, off an outlined track. -->
<script lang="ts">
  import { strings } from "../../strings";

  let {
    label,
    checked,
    disabled = false,
    onchange,
  }: {
    label: string;
    checked: boolean;
    disabled?: boolean;
    onchange: (checked: boolean) => void;
  } = $props();
</script>

<button
  type="button"
  role="switch"
  class="toggle"
  aria-checked={checked}
  {disabled}
  onclick={() => onchange(!checked)}
>
  <span class="label">{label}</span>
  <span class="state" aria-hidden="true">{checked ? strings.ui.toggle.on : strings.ui.toggle.off}</span>
  <span class="track" class:checked aria-hidden="true"><span class="knob"></span></span>
</button>

<style>
  .toggle {
    display: flex;
    align-items: center;
    gap: 10px;
    width: 100%;
    min-height: var(--hit);
    padding: 0;
    font: inherit;
    color: var(--ink);
    background: transparent;
    border: 0;
    text-align: left;
    cursor: pointer;
  }

  .toggle:disabled {
    color: var(--mut);
    cursor: not-allowed;
  }

  .toggle:disabled .track {
    border-style: dashed;
  }

  .label {
    flex: 1;
  }

  .state {
    color: var(--mut);
    font-size: 0.875rem;
  }

  .track {
    position: relative;
    width: 48px;
    height: 28px;
    border: 2px solid var(--offl);
    border-radius: var(--radius-pill);
    flex: none;
  }

  .knob {
    position: absolute;
    top: 2px;
    left: 2px;
    width: 20px;
    height: 20px;
    border-radius: 50%;
    background: var(--offl);
    transition: left 120ms ease;
  }

  .track.checked {
    background: var(--on);
    border-color: var(--on);
  }

  .track.checked .knob {
    left: 22px;
    background: var(--onink);
  }
</style>
