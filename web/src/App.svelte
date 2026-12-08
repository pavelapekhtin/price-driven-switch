<script lang="ts">
  import Nav from "./components/Nav.svelte";
  import Page from "./components/Page.svelte";
  import { parseHash, section, type Route } from "./router";
  import { strings } from "./strings";
  import {
    applyTheme,
    loadTheme,
    nextTheme,
    saveTheme,
    type ThemeChoice,
  } from "./theme";

  let route: Route = $state(parseHash(window.location.hash));
  let theme: ThemeChoice = $state(loadTheme(window.localStorage));

  $effect(() => {
    const onHashChange = () => {
      route = parseHash(window.location.hash);
    };
    window.addEventListener("hashchange", onHashChange);
    return () => window.removeEventListener("hashchange", onHashChange);
  });

  $effect(() => {
    applyTheme(document.documentElement, theme);
  });

  function cycleTheme() {
    theme = nextTheme(theme);
    saveTheme(window.localStorage, theme);
  }

  const title = $derived(
    route.name === "appliance"
      ? route.params.name
      : route.name === "not-found"
        ? strings.pages.notFound
        : strings.pages[route.name],
  );
</script>

<div class="shell">
  <Nav current={section(route)} isHome={route.name === "dashboard"} {theme} onThemeToggle={cycleTheme} />
  <main>
    <Page {title}>
      {#if route.name === "not-found"}
        <p>{strings.notFoundBody}</p>
      {:else}
        <p>{strings.placeholder}</p>
      {/if}
    </Page>
  </main>
</div>

<style>
  .shell {
    max-width: 1120px;
    margin: 0 auto;
    padding: 0 var(--gap-page) var(--gap-page);
  }
</style>
