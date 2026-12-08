<!-- Appliance state pill: on is filled, off is outlined, held off is a dashed
     warning outline. The text always names the state. -->
<script lang="ts">
  import { strings } from "../../strings";

  let { state, label }: { state: "on" | "off" | "held"; label?: string } = $props();
</script>

<span class="pill {state}">{label ?? strings.ui.pill[state]}</span>

<style>
  .pill {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    padding: 2px 10px;
    border-radius: var(--radius-pill);
    font-size: 12px;
    font-weight: 600;
    line-height: 18px;
    white-space: nowrap;
    border: 2px solid transparent;
  }

  .on {
    background: var(--on);
    border-color: var(--on);
    color: var(--onink);
  }

  .off {
    border-color: var(--offl);
    color: var(--ink);
  }

  .held {
    border-style: dashed;
    border-color: var(--warn);
    color: var(--warn);
  }
</style>
