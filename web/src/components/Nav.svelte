<script lang="ts">
  import { href, type TopLevel } from "../router";
  import { strings } from "../strings";
  import type { ThemeChoice } from "../theme";

  let {
    current,
    isHome,
    theme,
    onThemeToggle,
  }: {
    current: TopLevel | null;
    isHome: boolean;
    theme: ThemeChoice;
    onThemeToggle: () => void;
  } = $props();

  const links: { key: TopLevel; label: string }[] = [
    { key: "dashboard", label: strings.nav.dashboard },
    { key: "settings", label: strings.nav.settings },
    { key: "status", label: strings.nav.status },
    { key: "usage", label: strings.nav.usage },
  ];
</script>

<header class:home={isHome}>
  <div class="bar">
    {#if !isHome}
      <a class="back" href={href({ name: "dashboard" })}>{strings.nav.back}</a>
    {/if}
    <span class="brand">{strings.appName}</span>
    <button type="button" class="theme" onclick={onThemeToggle}>
      {strings.theme[theme]}
    </button>
  </div>
  <nav aria-label={strings.nav.label}>
    {#each links as link (link.key)}
      <a
        href={href({ name: link.key })}
        aria-current={current === link.key ? "page" : undefined}>{link.label}</a
      >
    {/each}
  </nav>
</header>

<style>
  header {
    padding: var(--gap-page) 0;
  }

  .bar {
    display: flex;
    align-items: center;
    gap: 12px;
  }

  .brand {
    font-weight: 700;
    flex: 1;
  }

  a,
  button {
    min-height: var(--hit);
    display: inline-flex;
    align-items: center;
  }

  .back {
    text-decoration: none;
    font-weight: 600;
  }

  .back::before {
    content: "‹";
    margin-right: 6px;
  }

  .theme {
    font: inherit;
    font-size: 0.875rem;
    color: var(--ink);
    background: var(--card);
    border: 1px solid var(--line);
    border-radius: var(--radius-pill);
    padding: 0 14px;
    cursor: pointer;
  }

  nav {
    display: flex;
    flex-wrap: wrap;
    gap: 4px;
    margin-top: 8px;
  }

  nav a {
    text-decoration: none;
    padding: 0 14px;
    border-radius: var(--radius-control);
    color: var(--mut);
  }

  nav a[aria-current="page"] {
    color: var(--ink);
    background: var(--card);
    border: 1px solid var(--line);
    font-weight: 600;
  }

  /* Phone: one column; sub-pages get only the back link, the home page the nav. */
  @media (max-width: 719px) {
    /* Four links fit a 360px phone. */
    nav a {
      padding: 0 10px;
    }

    header:not(.home) nav {
      display: none;
    }

    header:not(.home) .brand {
      display: none;
    }

    header:not(.home) .bar {
      justify-content: space-between;
    }
  }

  /* Desktop: top navigation, no back link. */
  @media (min-width: 720px) {
    header {
      display: flex;
      align-items: center;
      gap: 16px;
    }

    .bar {
      display: contents;
    }

    .back {
      display: none;
    }

    .brand {
      flex: 0 0 auto;
    }

    nav {
      margin: 0;
      flex: 1;
      order: 1;
    }

    .theme {
      order: 2;
    }
  }
</style>
