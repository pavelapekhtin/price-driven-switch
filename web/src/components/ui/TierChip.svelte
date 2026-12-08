<!-- Price tier chip: the tier is always written out; the colours differ in
     lightness as well. -->
<script lang="ts">
  import type { Tier } from "../../domain/tiers";
  import { strings } from "../../strings";

  let { tier }: { tier: Tier } = $props();
</script>

<span class="chip {tier}">{strings.ui.tierChip[tier]}</span>

<style>
  .chip {
    display: inline-flex;
    align-items: center;
    padding: 2px 10px;
    border-radius: var(--radius-pill);
    font-size: 12px;
    font-weight: 600;
    line-height: 18px;
  }

  .cheap {
    background: var(--cheap);
    color: var(--tier-on-cheap);
  }

  .normal {
    background: var(--norm);
    color: var(--tier-on-norm);
  }

  .expensive {
    background: var(--exp);
    color: var(--tier-on-exp);
  }
</style>
