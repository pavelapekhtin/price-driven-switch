<!-- Loading placeholder. Hidden from assistive tech unless given a label, which
     is then read out once instead. The pulse stops under reduced motion
     (base.css). -->
<script lang="ts">
  let {
    width = "100%",
    height = "1em",
    radius = "var(--radius-control)",
    label,
  }: { width?: string; height?: string; radius?: string; label?: string } = $props();
</script>

<div
  class="skeleton"
  style="width: {width}; height: {height}; border-radius: {radius}"
  aria-hidden={label ? undefined : "true"}
  role={label ? "status" : undefined}
>
  {#if label}<span class="sr-only">{label}</span>{/if}
</div>

<style>
  .skeleton {
    background: var(--line);
    animation: pulse 1.4s ease-in-out infinite;
  }

  @keyframes pulse {
    50% {
      opacity: 0.5;
    }
  }

  .sr-only {
    position: absolute;
    width: 1px;
    height: 1px;
    overflow: hidden;
    clip-path: inset(50%);
    white-space: nowrap;
  }
</style>
